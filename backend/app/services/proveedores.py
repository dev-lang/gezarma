"""
proveedores.py — Proveedores de repuestos.

Repuestos y pedidos siguen guardando el nombre del proveedor en texto (lo usan
la importación, los PDF de pedidos y la API vieja), pero además quedan enlazados
a un `Proveedor`. El enlace lo mantiene un evento `before_flush`:

- si se elige un proveedor (proveedor_id), el texto pasa a ser su nombre;
- si se escribe un nombre, se busca el proveedor por su nombre normalizado o por
  sus alias ("Import GZ", "importgz" e "ImportGZ" son el mismo) y, si no existe,
  se crea.

Así cualquier lugar que cargue repuestos (pantalla, importación, datos de
ejemplo) queda enlazado sin tocarlo.
"""
import re
import unicodedata
from datetime import timedelta
from difflib import SequenceMatcher

from fastapi import HTTPException
from sqlalchemy import event, func, inspect
from sqlalchemy.orm import Session

from .. import models
from ..timeutils import utcnow

SUFIJOS = ("srl", "sa", "sas", "sh", "sau", "saic", "sci", "ltda", "inc", "llc", "cia")
VENTANA_DIAS = 90


def clave(texto: str | None) -> str:
    """Nombre normalizado: sin acentos, mayúsculas, espacios ni signos."""
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _raiz(texto: str) -> str:
    """Para comparar parecidos: sin sufijos societarios (SRL, S.A.…)."""
    palabras = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", texto or "").lower())
    while len(palabras) > 1 and palabras[-1] in SUFIJOS:
        palabras.pop()
    return "".join(palabras)


def buscar(db: Session, texto: str) -> models.Proveedor | None:
    k = clave(texto)
    if not k:
        return None
    with db.no_autoflush:
        p = db.query(models.Proveedor).filter_by(clave=k).first()
        if p is None:
            a = db.query(models.ProveedorAlias).filter_by(clave=k).first()
            p = a.proveedor if a else None
    return p


def resolver(db: Session, texto: str | None, demo: bool = False, _nuevos: dict | None = None) -> models.Proveedor | None:
    """El proveedor de ese nombre; si no existe, lo crea. None si el nombre está vacío."""
    nombre = " ".join((texto or "").split())
    k = clave(nombre)
    if not k:
        return None
    if _nuevos is not None and k in _nuevos:
        return _nuevos[k]
    p = buscar(db, nombre)
    if p is None:
        p = models.Proveedor(nombre=nombre, clave=k, demo=demo)
        db.add(p)
    if _nuevos is not None:
        _nuevos[k] = p
    return p


def _cambio(obj, attr: str) -> bool:
    return inspect(obj).attrs[attr].history.has_changes()


@event.listens_for(Session, "before_flush")
def _enlazar(db: Session, _contexto, _instancias) -> None:
    objs = [o for o in list(db.new) + list(db.dirty)
            if isinstance(o, (models.Repuesto, models.PedidoProveedor))]
    if not objs:
        return
    nuevos = {}
    with db.no_autoflush:
        for o in objs:
            es_nuevo = o in db.new
            if (es_nuevo or _cambio(o, "proveedor_id")) and o.proveedor_id:
                p = db.get(models.Proveedor, o.proveedor_id)
                if p is not None:
                    o.proveedor = p.nombre
                    continue
            if es_nuevo or _cambio(o, "proveedor"):
                p = resolver(db, o.proveedor, demo=bool(getattr(o, "demo", False)), _nuevos=nuevos)
                o.proveedor_obj = p
                if p is not None:
                    o.proveedor = p.nombre


# ── Parecidos y unificación ──────────────────────────────────────────────────
def parecidos(db: Session) -> list:
    """Pares de proveedores con nombres parecidos que nadie marcó como distintos."""
    provs = db.query(models.Proveedor).order_by(models.Proveedor.nombre).all()
    distintos = {(d.a_id, d.b_id) for d in db.query(models.ProveedoresDistintos).all()}
    pares = []
    for i, a in enumerate(provs):
        ra = _raiz(a.nombre)
        for b in provs[i + 1:]:
            if (min(a.id, b.id), max(a.id, b.id)) in distintos:
                continue
            rb = _raiz(b.nombre)
            if not ra or not rb:
                continue
            if ra == rb or (min(len(ra), len(rb)) >= 5 and SequenceMatcher(None, ra, rb).ratio() >= 0.85):
                pares.append((a, b))
    return pares


def marcar_distintos(db: Session, a_id: int, b_id: int) -> None:
    a, b = sorted((a_id, b_id))
    if not db.get(models.ProveedoresDistintos, (a, b)):
        db.add(models.ProveedoresDistintos(a_id=a, b_id=b))


def _agregar_alias(db: Session, p: models.Proveedor, texto: str) -> None:
    k = clave(texto)
    if not k or k == p.clave:
        return
    existente = db.query(models.ProveedorAlias).filter_by(clave=k).first()
    if existente:
        existente.proveedor = p
    else:
        p.alias.append(models.ProveedorAlias(texto=" ".join(texto.split()), clave=k))


def renombrar(db: Session, p: models.Proveedor, nombre: str) -> None:
    nombre = " ".join((nombre or "").split())
    k = clave(nombre)
    if not k:
        raise HTTPException(status_code=400, detail="Falta el nombre del proveedor")
    if k == p.clave:
        p.nombre = nombre
    else:
        otro = buscar(db, nombre)
        if otro is not None and otro.id != p.id:
            raise HTTPException(status_code=400, detail=f"Ya existe el proveedor «{otro.nombre}»: unificalos")
        db.query(models.ProveedorAlias).filter_by(clave=k).delete()
        anterior = p.nombre
        p.nombre, p.clave = nombre, k
        db.flush()
        _agregar_alias(db, p, anterior)
    _propagar_nombre(db, p)


def _propagar_nombre(db: Session, p: models.Proveedor) -> None:
    """El nombre nuevo en los repuestos y en los pedidos sin enviar (los enviados
    conservan el nombre con el que salieron)."""
    db.query(models.Repuesto).filter_by(proveedor_id=p.id).update({"proveedor": p.nombre}, synchronize_session=False)
    db.query(models.PedidoProveedor).filter_by(proveedor_id=p.id, estado="borrador").update(
        {"proveedor": p.nombre}, synchronize_session=False)


def unificar(db: Session, queda: models.Proveedor, se_va: models.Proveedor) -> None:
    """Los repuestos y pedidos de `se_va` pasan a `queda`, que también se queda con
    sus nombres (como alias) y con los datos que a él le falten."""
    if queda.id == se_va.id:
        raise HTTPException(status_code=400, detail="Elegí dos proveedores distintos")
    for campo in ("razon_social", "cuit", "email", "telefono", "condicion_pago", "demora_dias", "notas"):
        if getattr(queda, campo) in (None, "") and getattr(se_va, campo) not in (None, ""):
            setattr(queda, campo, getattr(se_va, campo))
    db.query(models.Repuesto).filter_by(proveedor_id=se_va.id).update(
        {"proveedor_id": queda.id}, synchronize_session=False)
    db.query(models.PedidoProveedor).filter_by(proveedor_id=se_va.id).update(
        {"proveedor_id": queda.id}, synchronize_session=False)
    textos = [se_va.nombre] + [a.texto for a in se_va.alias]
    db.query(models.ProveedoresDistintos).filter(
        (models.ProveedoresDistintos.a_id == se_va.id) | (models.ProveedoresDistintos.b_id == se_va.id)).delete()
    db.delete(se_va)
    db.flush()
    for t in textos:
        _agregar_alias(db, queda, t)
    queda.demo = queda.demo and se_va.demo
    _propagar_nombre(db, queda)


# ── Cómo viene cumpliendo ────────────────────────────────────────────────────
def metricas(db: Session, ids: list | None = None) -> dict:
    """proveedor_id → números de los últimos 90 días: demora real (días promedio de
    envío a recepción completa), % de unidades que llegaron, compras ($ recibido a
    costo real), variación de precio, repuestos y pedidos abiertos."""
    desde = utcnow() - timedelta(days=VENTANA_DIAS)
    P, I, M = models.PedidoProveedor, models.PedidoItem, models.StockMovimiento
    out = {}

    def de(pid):
        return out.setdefault(pid, {"demora_real": None, "completo_pct": None, "compras": 0.0,
                                    "variacion_precio_pct": None, "repuestos": 0, "abiertos": {}})

    q = db.query(models.Repuesto.proveedor_id, func.count(models.Repuesto.id)).filter(
        models.Repuesto.proveedor_id.isnot(None)).group_by(models.Repuesto.proveedor_id)
    for pid, n in q:
        de(pid)["repuestos"] = n
    for pid, estado, n in (db.query(P.proveedor_id, P.estado, func.count(P.id))
                           .filter(P.proveedor_id.isnot(None), P.estado.in_(("borrador", "enviado", "parcial")))
                           .group_by(P.proveedor_id, P.estado)):
        de(pid)["abiertos"][estado] = n

    demoras = {}
    for p in db.query(P).filter(P.proveedor_id.isnot(None), P.estado == "recibido",
                                P.fecha_envio.isnot(None), P.fecha_recepcion >= desde):
        demoras.setdefault(p.proveedor_id, []).append((p.fecha_recepcion - p.fecha_envio).total_seconds() / 86400)
    for pid, ds in demoras.items():
        de(pid)["demora_real"] = round(sum(ds) / len(ds), 1)

    cumpl = {}
    for pid, cant, rec in (db.query(P.proveedor_id, func.sum(I.cantidad), func.sum(I.recibido)).join(I)
                           .filter(P.proveedor_id.isnot(None), P.estado.in_(("parcial", "recibido", "cancelado")),
                                   P.fecha_envio >= desde)
                           .group_by(P.proveedor_id)):
        if cant:
            cumpl[pid] = round(100 * (rec or 0) / cant)
    for pid, pct in cumpl.items():
        de(pid)["completo_pct"] = pct

    movs = (db.query(P.proveedor_id, M.repuesto_id, M.cantidad, M.costo_unitario, M.fecha)
            .join(I, I.id == M.pedido_item_id).join(P, P.id == I.pedido_id)
            .filter(P.proveedor_id.isnot(None), M.tipo == "reposicion", M.anulado.is_(False))
            .order_by(M.fecha).all())
    antes, ahora = {}, {}
    for pid, rep, cant, costo, fecha in movs:
        if costo is None:
            continue
        if fecha >= desde:
            de(pid)["compras"] += cant * costo
            ahora.setdefault(pid, {})[rep] = (costo, ahora.get(pid, {}).get(rep, (0, 0))[1] + cant * costo)
        else:
            antes.setdefault(pid, {})[rep] = costo
    for pid, reps in ahora.items():
        peso = total = 0.0
        for rep, (ultimo, gasto) in reps.items():
            previo = antes.get(pid, {}).get(rep)
            if previo:
                total += gasto * (ultimo / previo - 1)
                peso += gasto
        if peso:
            de(pid)["variacion_precio_pct"] = round(100 * total / peso, 1)
    for d in out.values():
        d["compras"] = round(d["compras"], 2)
    if ids is not None:
        return {i: out.get(i) or de(i) for i in ids}
    return out


def borrar_sin_uso(db: Session, solo_demo: bool = True) -> int:
    """Borra proveedores sin repuestos ni pedidos (por defecto, solo los de ejemplo)."""
    usados = {r for (r,) in db.query(models.Repuesto.proveedor_id).filter(models.Repuesto.proveedor_id.isnot(None))}
    usados |= {r for (r,) in db.query(models.PedidoProveedor.proveedor_id)
               .filter(models.PedidoProveedor.proveedor_id.isnot(None))}
    q = db.query(models.Proveedor)
    if solo_demo:
        q = q.filter(models.Proveedor.demo.is_(True))
    n = 0
    for p in q.all():
        if p.id in usados:
            p.demo = False
        else:
            db.delete(p)
            n += 1
    return n
