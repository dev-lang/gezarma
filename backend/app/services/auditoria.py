"""
auditoria.py — El registro: quién cambió qué y quién se llevó datos (Administración → Registro).

Se anota a mano en cada lugar que importa, sin hacer commit: la fila se guarda junto con el cambio, o
ninguno de los dos. La excepción es `exporto`, donde no hay otro cambio: guarda antes de entregar el archivo.

No es otra copia de los datos que hay que cuidar. De un cliente queda el número; de un nombre, un mail o un
teléfono, que cambió; de lo que se escribe en un filtro, que se usó; de una clave o un token, nada.

Una acción nueva va en TEMA_DE y con su frase en frontend/js/auditoria.js.
"""
import contextvars
import json
import re
from datetime import datetime, time, timedelta

from sqlalchemy.orm import Session, joinedload

from .. import ajustes, models
from ..timeutils import iso_utc, now_local, to_utc_naive, utcnow
from . import ingresos

DIAS_GUARDADOS = 730        # dos años: provisorio, hasta consultarlo con un abogado
POR_PAGINA = 100
MAX_TEXTO = 500             # de un ajuste con un texto largo
CLIENTE = models.UserRole.CLIENTE.value

TEMA_DE = {
    "usuario_alta": "usuarios", "usuario_rol": "usuarios", "usuario_activo": "usuarios", "usuario_datos": "usuarios",
    "usuario_clave": "usuarios", "usuario_borrado": "usuarios", "clave_recuperada": "usuarios", "intentos_borrados": "usuarios",
    "ajustes": "ajustes",
    "exporto": "salidas",
    "copia_descargada": "copias", "copia_borrada": "copias", "bi_token_creado": "copias", "bi_token_revocado": "copias",
    "repuesto_precio": "catalogo", "importo": "catalogo", "stock_nota": "catalogo", "repuesto_borrado": "catalogo", "producto_borrado": "catalogo",
}
TEMAS = tuple(dict.fromkeys(TEMA_DE.values()))
ANTES_SE_LLAMABA = {"RECUPERAR_ACCESO": "clave_recuperada"}         # con una frase en lugar de JSON
ESCRITO_A_MANO = {"q", "cliente", "producto", "destino"}            # suele ser el nombre, el mail o el teléfono de alguien

# Desde dónde llega el pedido en curso: la pone un middleware en main.py, como ajustes.request_base_url
ip_del_pedido: contextvars.ContextVar = contextvars.ContextVar("ip_del_pedido", default="")


# ── Anotar ───────────────────────────────────────────────────────────────────
def registrar(db: Session, quien, accion: str, **detalle) -> None:
    """Suma la fila. `quien` es None si se hizo en la PC del servidor, sin iniciar sesión."""
    if accion not in TEMA_DE:
        raise KeyError(accion)
    db.add(models.Auditoria(usuario_id=quien.id if quien else None, accion=accion, ip_address=ip_del_pedido.get(),
                            detalle=json.dumps(detalle, ensure_ascii=False, default=str)))


def _corto(v):
    return v[:MAX_TEXTO] if isinstance(v, str) else v


def _persona(u: models.Usuario, rol_anterior: str = None) -> dict:
    """A alguien del taller se lo nombra; a un cliente, no."""
    if u.rol == CLIENTE and rol_anterior in (None, CLIENTE):
        return {"tipo": "cliente", "id": u.id}
    return {"tipo": "usuario", "id": u.id, "nombre": u.username}


def cuenta(db: Session, quien, accion: str, u: models.Usuario, rol_anterior: str = None, **detalle) -> None:
    """Algo que se le hizo a la cuenta de `u`."""
    registrar(db, quien, accion, **_persona(u, rol_anterior), **detalle)


def cambios_de_cuenta(db: Session, quien, u: models.Usuario, antes: dict) -> None:
    """Lo que cambió de `u`: `antes` trae los valores viejos. Los datos de uno mismo no se anotan."""
    cambio = {k for k, v in antes.items() if getattr(u, k) != v}
    for campo in ("rol", "activo"):
        if campo in cambio:
            cuenta(db, quien, f"usuario_{campo}", u, antes.get("rol"), antes=antes[campo], despues=getattr(u, campo))
    campos = [c for c in ("nombre", "email", "telefono") if c in cambio]
    if campos and quien.id != u.id:
        cuenta(db, quien, "usuario_datos", u, antes.get("rol"), campos=campos)


def foto_de_ajustes(db: Session) -> dict:
    """Los ajustes como están, para comparar después de guardar."""
    db.flush()                      # la sesión no lo hace sola: un ajuste nuevo todavía no estaría en la base
    ajustes.invalidar_cache()
    return {c: ajustes.get(db, c) for c, d in ajustes.DEFS.items() if not d.get("oculto")}


def cambios_de_ajustes(db: Session, quien, antes: dict, despues: dict) -> None:
    """Una fila por guardado, con todo lo que cambió. De un secreto, solo que cambió."""
    cambios = []
    for clave, valor in despues.items():
        if valor == antes[clave]:
            continue
        if _definicion(clave).get("tipo") == "secret":
            cambios.append({"clave": clave})
        else:
            cambios.append({"clave": clave, "antes": _corto(antes[clave]), "despues": _corto(valor)})
    if cambios:
        registrar(db, quien, "ajustes", cambios=cambios)


def exporto(db: Session, quien, que: str, formato: str, filas: int, filtros: dict = None) -> None:
    """Alguien se lleva una lista: queda guardado antes de que la tenga."""
    usados = {k: True if k in ESCRITO_A_MANO else v for k, v in (filtros or {}).items() if v not in (None, "", [])}
    registrar(db, quien, "exporto", que=que, formato=formato, filas=filas, **({"filtros": usados} if usados else {}))
    db.commit()


def repuesto(db: Session, quien, accion: str, r: models.Repuesto, **detalle) -> None:
    registrar(db, quien, accion, tipo="repuesto", id=r.id, nombre=r.codigo, **detalle)


def precio(db: Session, quien, r: models.Repuesto, antes: float, **detalle) -> None:
    """El precio de compra del catálogo, si cambió."""
    if r.precio != antes:
        repuesto(db, quien, "repuesto_precio", r, antes=antes, despues=r.precio, **detalle)


def nota_de_stock(db: Session, quien, mov: models.StockMovimiento, nueva: str) -> None:
    if nueva != (mov.nota or ""):
        repuesto(db, quien, "stock_nota", mov.repuesto, antes=_corto(mov.nota or ""), despues=_corto(nueva))


def intentos_borrados(db: Session, quien, cuantos: int, conexion: str = None, clave: str = None) -> None:
    """Los ingresos fallidos son el rastro de quien quiso entrar. Si la cuenta no existe, no queda
    ni lo que se escribió ni el código que lo reemplaza."""
    u = db.query(models.Usuario).filter_by(username=clave).first() if clave else None
    de_quien = _persona(u) if u else {"tipo": "nadie"} if clave else {}
    registrar(db, quien, "intentos_borrados", **de_quien, cuantos=cuantos, **({"conexion": conexion} if conexion else {}))


# ── Mostrar ──────────────────────────────────────────────────────────────────
def _definicion(clave: str) -> dict:
    return ajustes.DEFS.get(clave) or ingresos.LIMITES.get(clave) or {}


def _acciones(tema: str = None) -> list:
    """Las que se muestran, con sus nombres de antes. Las demás (el viejo CREATE_TICKET) no."""
    actuales = [a for a, t in TEMA_DE.items() if tema in (None, t)]
    return actuales + [viejo for viejo, a in ANTES_SE_LLAMABA.items() if a in actuales]


def _ajuste_para_ver(cambio: dict) -> dict:
    d = _definicion(cambio["clave"])
    opciones = d.get("opciones", {})
    return {**cambio, "etiqueta": d.get("en_registro") or d.get("label", cambio["clave"]), "moneda": d.get("moneda", False), "opcion": bool(opciones),
            **{k: opciones.get(cambio[k], cambio[k]) for k in ("antes", "despues") if k in cambio}}


def _leer(fila: models.Auditoria) -> dict:
    try:
        return json.loads(fila.detalle)
    except ValueError:
        return {"tipo": "usuario", "nombre": "".join(re.findall("«(.+)»", fila.detalle))}


def _nombrar_clientes(db: Session, filas: list, detalles: list) -> None:
    """El nombre no está en la fila: sale de la ficha, mientras exista."""
    U = models.Usuario
    suyas = [(f, d) for f, d in zip(filas, detalles) if d.get("tipo") == "cliente"]
    fichas = {u.id: u for u in db.query(U.id, U.nombre, U.fecha_creacion).filter(U.id.in_({d["id"] for _, d in suyas}))}
    for f, d in suyas:
        u = fichas.get(d["id"])
        # SQLite vuelve a usar el número del último borrado: si la cuenta es posterior a la fila, es de otro
        if u and (u.fecha_creacion is None or u.fecha_creacion <= f.fecha):
            d["nombre"] = u.nombre


def listar(db: Session, usuario_id: int = None, tema: str = None, dias: int = 30, antes_de: int = None) -> dict:
    """De lo más nuevo a lo más viejo, de a páginas (`antes_de`: el id de la última que ya se ve).
    `dias`: enteros y contando hoy; 0 es todo."""
    A, U = models.Auditoria, models.Usuario
    q = db.query(A).options(joinedload(A.usuario)).filter(A.accion.in_(_acciones(tema)))
    if usuario_id:
        q = q.filter(A.usuario_id == usuario_id)
    if dias:
        q = q.filter(A.fecha >= to_utc_naive(datetime.combine(now_local().date() - timedelta(days=dias - 1), time.min)))
    if antes_de:
        q = q.filter(A.id < antes_de)
    filas = q.order_by(A.id.desc()).limit(POR_PAGINA + 1).all()
    hay_mas, filas = len(filas) > POR_PAGINA, filas[:POR_PAGINA]
    detalles = [_leer(f) for f in filas]
    _nombrar_clientes(db, filas, detalles)
    for d in detalles:
        if "cambios" in d:
            d["cambios"] = [_ajuste_para_ver(c) for c in d["cambios"]]
    quienes = db.query(U.id, U.username).filter(U.id.in_(db.query(A.usuario_id).filter(A.accion.in_(_acciones())))).all()
    return {"filas": [{"id": f.id, "fecha": iso_utc(f.fecha), "usuario": f.usuario.username if f.usuario else None,
                       "ip": f.ip_address or "", "accion": (accion := ANTES_SE_LLAMABA.get(f.accion, f.accion)),
                       "tema": TEMA_DE[accion], "detalle": d} for f, d in zip(filas, detalles)],
            "hay_mas": hay_mas,
            "usuarios": sorted(({"id": u.id, "nombre": u.username} for u in quienes), key=lambda u: u["nombre"].lower())}


# ── Limpieza diaria ──────────────────────────────────────────────────────────
def limpiar(db: Session) -> int:
    A = models.Auditoria
    n = db.query(A).filter(A.fecha < utcnow() - timedelta(days=DIAS_GUARDADOS)).delete(synchronize_session=False)
    db.commit()
    return n
