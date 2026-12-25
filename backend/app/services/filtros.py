"""
filtros.py — Filtros de la lista de tickets, en un solo lugar.

La lista, el tablero, la exportación y los contadores aplican exactamente los
mismos filtros: se arman desde los parámetros de la URL (`desde_query`) y se
aplican a una consulta de tickets (`aplicar`).

Parámetros (todos opcionales; los de lista aceptan repetirse o ir separados por coma):
  estado        uno o varios estados (también `status`, el nombre viejo)
  tecnico       ids de técnico, `yo` o `ninguno` (también `tecnico_id`)
  prioridad     Urgente, Alta, Normal, Baja…
  cliente       texto: nombre, email o teléfono del cliente
  cliente_id    id del cliente (también `usuario_id`)
  categoria     categoría del producto
  producto      texto en el producto (marca / modelo)
  garantia      si | no
  etiqueta      ids de etiquetas (cualquiera de ellas)
  ubicacion     id de ubicación (incluye las que tiene adentro)
  ingreso       hoy | 7d | 30d | mes   (o `desde` / `hasta` en AAAA-MM-DD, hora local)
  dias_min      más de N días en el taller
  q             texto libre: RMA, serie, producto, descripción y comentarios
  rapido        ids de filtros rápidos (datos/filtros_rapidos.json); se suman todos

Los filtros rápidos son condiciones con nombre (abajo, CONDICIONES) y sus
parámetros (horas, días) vienen del JSON.
"""
import json
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, Request
from sqlalchemy import and_, case, exists, func, not_, or_, select
from sqlalchemy.orm import Session

from .. import ajustes, models
from ..timeutils import now_local, to_utc_naive, utcnow
from . import estados, telefonos

ARCHIVO_RAPIDOS = Path(__file__).resolve().parent.parent / "datos" / "filtros_rapidos.json"
INGRESOS = ("hoy", "7d", "30d", "mes")
MAX_VALORES = 50


@lru_cache(maxsize=None)
def rapidos_definidos() -> tuple:
    with open(ARCHIVO_RAPIDOS, encoding="utf-8") as f:
        return tuple(json.load(f)["filtros"])


def rapido(id_: str) -> Optional[dict]:
    return next((r for r in rapidos_definidos() if r["id"] == id_), None)


@dataclass
class Filtros:
    estado: list = field(default_factory=list)
    tecnico: list = field(default_factory=list)          # ints, "yo", "ninguno"
    prioridad: list = field(default_factory=list)
    cliente: str = ""
    cliente_id: Optional[int] = None
    categoria: list = field(default_factory=list)
    producto: str = ""
    garantia: Optional[bool] = None
    etiqueta: list = field(default_factory=list)
    ubicacion: Optional[int] = None
    ingreso: str = ""
    desde: Optional[date] = None
    hasta: Optional[date] = None
    dias_min: Optional[int] = None
    q: str = ""
    rapido: list = field(default_factory=list)

    def sin(self, *campos) -> "Filtros":
        """Copia sin esos filtros (para contar las opciones de un filtro con los demás aplicados)."""
        vacio = Filtros()
        return replace(self, **{c: getattr(vacio, c) for c in campos})

    def activos(self) -> int:
        vacio = Filtros()
        return sum(1 for k in self.__dataclass_fields__ if getattr(self, k) != getattr(vacio, k))


# ── Lectura de la URL ────────────────────────────────────────────────────────
def _lista(params, *nombres) -> list:
    out = []
    for n in nombres:
        for v in params.getlist(n):
            out += [p.strip() for p in v.split(",") if p.strip()]
    if len(out) > MAX_VALORES:
        raise HTTPException(400, "Demasiados valores en un filtro.")
    return list(dict.fromkeys(out))


def _texto(params, nombre) -> str:
    v = (params.get(nombre) or "").strip()
    if len(v) > 200:
        raise HTTPException(400, f"El filtro «{nombre}» es demasiado largo.")
    return v


def _entero(valor, nombre) -> int:
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise HTTPException(400, f"Valor inválido en «{nombre}»: {valor}")


def _fecha(params, nombre) -> Optional[date]:
    v = params.get(nombre)
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, f"Fecha inválida en «{nombre}» (AAAA-MM-DD).")


def desde_query(request: Request) -> Filtros:
    """Dependencia de FastAPI: los filtros que vienen en la URL."""
    return desde_params(request.query_params)


CAMPOS_URL = ("estado", "tecnico", "prioridad", "cliente", "cliente_id", "categoria", "producto", "garantia",
              "etiqueta", "ubicacion", "ingreso", "desde", "hasta", "dias_min", "q", "rapido")


def normalizar(d: dict) -> dict:
    """Filtros guardados (vistas): solo los campos conocidos, como texto, y validados igual que en la URL."""
    from starlette.datastructures import QueryParams
    if not isinstance(d, dict):
        raise HTTPException(400, "Los filtros tienen que ser un objeto.")
    out = {}
    for k, v in d.items():
        if k not in CAMPOS_URL or v in (None, "", []):
            continue
        v = ",".join(str(x) for x in v) if isinstance(v, list) else str(v)
        if len(v) > 500:
            raise HTTPException(400, f"El filtro «{k}» es demasiado largo.")
        out[k] = v
    desde_params(QueryParams(out))          # valida (400 si algo no corresponde)
    return out


def desde_params(p) -> Filtros:
    tecnico = []
    for v in _lista(p, "tecnico", "tecnico_id"):
        tecnico.append(v if v in ("yo", "ninguno") else _entero(v, "tecnico"))
    garantia = (p.get("garantia") or "").lower()
    if garantia not in ("", "si", "no"):
        raise HTTPException(400, "«garantia» es si o no.")
    ingreso = (p.get("ingreso") or "").lower()
    if ingreso and ingreso not in INGRESOS:
        raise HTTPException(400, f"«ingreso» es uno de {', '.join(INGRESOS)}.")
    rap = _lista(p, "rapido")
    for r in rap:
        if not rapido(r):
            raise HTTPException(400, f"Filtro rápido desconocido: {r}")
    cid = p.get("cliente_id") or p.get("usuario_id")
    ubic = p.get("ubicacion")
    dmin = p.get("dias_min")
    return Filtros(
        estado=_lista(p, "estado", "status"), tecnico=tecnico, prioridad=_lista(p, "prioridad"),
        cliente=_texto(p, "cliente"), cliente_id=_entero(cid, "cliente_id") if cid else None,
        categoria=_lista(p, "categoria"), producto=_texto(p, "producto"),
        garantia={"si": True, "no": False}.get(garantia),
        etiqueta=[_entero(v, "etiqueta") for v in _lista(p, "etiqueta")],
        ubicacion=_entero(ubic, "ubicacion") if ubic else None,
        ingreso=ingreso, desde=_fecha(p, "desde"), hasta=_fecha(p, "hasta"),
        dias_min=_entero(dmin, "dias_min") if dmin else None,
        q=_texto(p, "q"), rapido=rap)


# ── Condiciones ──────────────────────────────────────────────────────────────
def parecido(columna, texto: str):
    """Contiene el texto sin distinguir mayúsculas (igual en SQLite y en PostgreSQL),
    con % y _ como texto y no como comodines."""
    t = texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return columna.ilike(f"%{t}%", escape="\\")


def _inicio_local(d: date) -> datetime:
    """Medianoche local de ese día, en UTC (como se guarda en la base)."""
    return to_utc_naive(datetime.combine(d, time.min))


class _Contexto:
    """Lo que necesitan las condiciones: usuario, hora y estados finales (se calcula una vez)."""
    def __init__(self, db: Session, usuario: models.Usuario):
        self.db, self.usuario, self.ahora = db, usuario, utcnow()
        self._finales = None

    @property
    def abierto(self):
        if self._finales is None:
            self._finales = estados.finales(self.db)
        return models.Ticket.estado.notin_(self._finales)


def _c_tecnico_yo(cx, d):
    return models.Ticket.tecnico_asignado == cx.usuario.id


def _c_sin_asignar(cx, d):
    return and_(models.Ticket.tecnico_asignado.is_(None), cx.abierto)


def _c_sla_vencido(cx, d):
    T = models.Ticket
    return and_(T.deadline_sla.isnot(None), T.deadline_sla < cx.ahora, cx.abierto)


def _c_sla_por_vencer(cx, d):
    T = models.Ticket
    limite = cx.ahora + timedelta(hours=ajustes.get(cx.db, "sla_aviso_horas"))
    return and_(T.deadline_sla.isnot(None), T.deadline_sla >= cx.ahora, T.deadline_sla <= limite, cx.abierto)


def _c_presupuesto_sin_respuesta(cx, d):
    P = models.Presupuesto
    antes = cx.ahora - timedelta(hours=d.get("horas", 48))
    return and_(exists().where(P.ticket_id == models.Ticket.id, P.estado == models.PresupuestoEstado.ENVIADO.value,
                               P.fecha_actualizacion <= antes), cx.abierto)


def _c_listo_sin_retirar(cx, d):
    """Siguen en el estado de retiro: fecha_listo no se borra al volver a repararlo o despacharlo."""
    T = models.Ticket
    antes = cx.ahora - timedelta(days=d.get("dias", 7))
    return and_(_listo(cx), T.fecha_listo <= antes)


def _listo(cx):
    return and_(models.Ticket.estado == ajustes.get(cx.db, "retiro_estado"), models.Ticket.fecha_listo.isnot(None))


def en_el_estado_desde():
    """Desde cuándo está en el estado de hoy: el último cambio del historial o, si no hay, el ingreso."""
    T, H = models.Ticket, models.HistorialEstado
    ultimo = (select(func.max(H.fecha)).where(H.ticket_id == T.id, or_(H.tipo_evento == models.EventoHistorial.CAMBIO_ESTADO.value,
                                                                           H.tipo_evento.is_(None)))   # los muy viejos no tienen tipo
              .correlate(T).scalar_subquery())
    return func.coalesce(ultimo, T.fecha_creacion)


def _c_trabado(cx, d):
    """Abiertos que no cambian de estado hace `dias`. Los listos para retirar tienen su filtro.
    Primero lo barato: los contadores evalúan esto sobre todos los tickets."""
    antes = cx.ahora - timedelta(days=d.get("dias", 7))
    return and_(cx.abierto, models.Ticket.estado != models.TicketStatus.ENVIADO.value,
                not_(_listo(cx)), en_el_estado_desde() <= antes)


def _c_reingreso(cx, d):
    return models.Ticket.reingreso_de.isnot(None)


def _c_ingresado_hoy(cx, d):
    return models.Ticket.fecha_creacion >= _inicio_local(now_local().date())


def _c_en_proceso(cx, d):
    """Abiertos que ya no están en Nuevo (la tarjeta «En proceso» del panel)."""
    return and_(cx.abierto, models.Ticket.estado != models.TicketStatus.NUEVO.value)


def _c_cerrado(cx, d):
    """Terminados, sin los cancelados (la tarjeta «Cerrados» del panel)."""
    if cx._finales is None:
        cx._finales = estados.finales(cx.db)
    return models.Ticket.estado.in_(cx._finales - {models.TicketStatus.CANCELADO.value})


def _c_fuera_del_taller(cx, d):
    E = models.EnvioExterno
    return exists().where(E.ticket_id == models.Ticket.id, E.estado == "enviado")


CONDICIONES = {
    "tecnico_yo": _c_tecnico_yo, "sin_asignar": _c_sin_asignar, "sla_vencido": _c_sla_vencido,
    "sla_por_vencer": _c_sla_por_vencer, "presupuesto_sin_respuesta": _c_presupuesto_sin_respuesta,
    "listo_sin_retirar": _c_listo_sin_retirar, "reingreso": _c_reingreso, "ingresado_hoy": _c_ingresado_hoy,
    "fuera_del_taller": _c_fuera_del_taller, "en_proceso": _c_en_proceso, "cerrado": _c_cerrado,
    "trabado": _c_trabado,
}


def condicion_rapido(cx: _Contexto, id_: str):
    d = rapido(id_)
    return CONDICIONES[d["condicion"]](cx, d)


# ── Aplicar ──────────────────────────────────────────────────────────────────
def condiciones(db: Session, f: Filtros, usuario: models.Usuario, cx: _Contexto = None) -> list:
    """Las condiciones SQL de los filtros (se combinan con AND)."""
    T = models.Ticket
    cx = cx or _Contexto(db, usuario)
    c = []
    if usuario.rol == models.UserRole.CLIENTE:
        c.append(T.usuario_id == usuario.id)
        # Datos internos: si filtraran, por el resultado se sabría lo que no se le muestra
        f = f.sin("etiqueta", "ubicacion", "rapido")
    if f.estado:
        c.append(T.estado.in_(f.estado))
    if f.tecnico:
        ids = [cx.usuario.id if t == "yo" else t for t in f.tecnico if t != "ninguno"]
        partes = [T.tecnico_asignado.in_(ids)] if ids else []
        if "ninguno" in f.tecnico:
            partes.append(T.tecnico_asignado.is_(None))
        c.append(or_(*partes))
    if f.prioridad:
        c.append(T.prioridad.in_(f.prioridad))
    if f.cliente_id:
        c.append(T.usuario_id == f.cliente_id)
    if f.cliente:
        U = models.Usuario
        por_telefono = telefonos.contiene(U.telefono, f.cliente)
        c.append(T.usuario_id.in_(select(U.id).where(or_(
            parecido(U.nombre, f.cliente), parecido(U.email, f.cliente), parecido(U.telefono, f.cliente),
            *([] if por_telefono is None else [por_telefono])))))
    if f.categoria:
        P = models.Producto
        c.append(T.producto_id.in_(select(P.id).where(P.categoria.in_(f.categoria))))
    if f.producto:
        c.append(parecido(T.producto, f.producto))
    if f.garantia is not None:
        c.append(T.en_garantia.is_(f.garantia))
    if f.etiqueta:
        tt = models.ticket_tags
        c.append(exists().where(tt.c.ticket_id == T.id, tt.c.tag_id.in_(f.etiqueta)))
    if f.ubicacion:
        from . import ubicaciones
        c.append(T.ubicacion_id.in_({f.ubicacion} | ubicaciones.descendientes(db, f.ubicacion)))
    if f.ingreso:
        hoy = now_local().date()
        desde = {"hoy": hoy, "7d": hoy - timedelta(days=6), "30d": hoy - timedelta(days=29),
                 "mes": hoy.replace(day=1)}[f.ingreso]
        c.append(T.fecha_creacion >= _inicio_local(desde))
    if f.desde:
        c.append(T.fecha_creacion >= _inicio_local(f.desde))
    if f.hasta:
        c.append(T.fecha_creacion < _inicio_local(f.hasta + timedelta(days=1)))
    if f.dias_min is not None:
        c.append(T.fecha_creacion <= cx.ahora - timedelta(days=f.dias_min))
    if f.q:
        C = models.Comentario
        union = T.id == C.ticket_id
        if usuario.rol == models.UserRole.CLIENTE:          # el cliente no busca en notas internas
            union = union & (C.is_internal == False)  # noqa: E712
        c.append(T.id.in_(select(T.id).outerjoin(C, union).where(
            parecido(T.numero_rma, f.q) | parecido(T.numero_serie, f.q) | parecido(T.producto, f.q)
            | parecido(T.descripcion, f.q) | parecido(C.comentario, f.q))))
    for r in f.rapido:
        c.append(condicion_rapido(cx, r))
    return c


def aplicar(query, db: Session, f: Filtros, usuario: models.Usuario):
    """La consulta de tickets con los filtros aplicados."""
    for cond in condiciones(db, f, usuario):
        query = query.filter(cond)
    return query


def contar_rapidos(db: Session, f: Filtros, usuario: models.Usuario) -> list:
    """Cuántos tickets daría cada filtro rápido sumado a los demás filtros (sin los rápidos
    ya elegidos, así el contador de un rápido activo es el de prenderlo solo)."""
    T = models.Ticket
    cx = _Contexto(db, usuario)
    base = f.sin("rapido")
    defs = rapidos_definidos()
    cols = [func.coalesce(func.sum(case((condicion_rapido(cx, d["id"]), 1), else_=0)), 0) for d in defs]
    q = db.query(*cols).select_from(T)
    for cond in condiciones(db, base, usuario, cx):
        q = q.filter(cond)
    fila = q.one()
    return [{"id": d["id"], "nombre": d["nombre"], "color": d["color"], "activo": d.get("activo", True),
             "n": int(n or 0)} for d, n in zip(defs, fila)]


def opciones(db: Session) -> dict:
    """Lo que ofrece el panel de filtros: técnicos (y administradores con tickets), categorías
    de producto, etiquetas y ubicaciones activas."""
    from . import ubicaciones
    from ..schemas import PRIORIDADES
    U, P, T = models.Usuario, models.Producto, models.Ticket
    con_tickets = select(T.tecnico_asignado).where(T.tecnico_asignado.isnot(None))
    tecnicos = (db.query(U.id, U.nombre)
                .filter(or_(and_(U.rol == models.UserRole.TECNICO, U.activo == True), U.id.in_(con_tickets)))  # noqa: E712
                .order_by(func.lower(U.nombre)).all())
    categorias = [c for (c,) in db.query(P.categoria).filter(P.categoria.isnot(None), P.categoria != "")
                  .distinct().order_by(P.categoria).all()]
    etiquetas = db.query(models.Tag.id, models.Tag.nombre, models.Tag.color).order_by(func.lower(models.Tag.nombre)).all()
    ubics = [{"id": u["id"], "ruta": u["ruta"]} for u in ubicaciones.lista(db) if u["activa"]]
    return {"tecnicos": [{"id": i, "nombre": n} for i, n in tecnicos], "prioridades": list(reversed(PRIORIDADES)),
            "categorias": categorias, "etiquetas": [{"id": i, "nombre": n, "color": c} for i, n, c in etiquetas],
            "ubicaciones": ubics, "ingresos": list(INGRESOS)}
