"""
bi.py — Feed OData v4 de solo lectura para Power BI y Tableau (/bi/v1).

Lo mínimo de OData que usan los dos conectores, hecho a mano:
- documento de servicio y $metadata (CSDL en XML, con el tipo de cada columna);
- cada tabla en JSON con paginación por el servidor (@odata.nextLink);
- $top, $skip, $select, $orderby, $count y un $filter simple: comparaciones
  (eq, ne, gt, ge, lt, le) unidas con "and", que es lo que arma Power BI para la
  actualización incremental (RangeStart / RangeEnd).

Las tablas son planas (nombres en vez de IDs sueltos), con fechas en UTC y
montos tal como se cargan (con o sin IVA según Ajustes) y además en dólares con
la cotización de su fecha. Los datos personales de los clientes solo salen si el
token lo permite.

El contrato (tests/bi_contrato.json, docs/powerbi.md → «Cambios del feed»): hay
informes armados sobre estos nombres y tipos.
- Una columna no se renombra, no se saca ni cambia de tipo. Un significado nuevo va
  en una columna nueva.
- Si los cobros entran al feed, van en una tabla «cobros»: como columnas de
  presupuesto_items se sumarían repetidos.
- Una columna que se puede calcular con las que hay no se agrega.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session, aliased

from .. import models
from ..timeutils import iso_utc, utc_to_local
from .cotizaciones import Conversor

NS = "GEZARMA"
PAGINA = 5000
EDM = {"int": "Edm.Int64", "str": "Edm.String", "dec": "Edm.Decimal", "dt": "Edm.DateTimeOffset",
       "date": "Edm.Date", "bool": "Edm.Boolean"}


class ErrorOData(Exception):
    def __init__(self, mensaje: str, status: int = 400):
        super().__init__(mensaje)
        self.status = status


@dataclass
class Contexto:
    db: Session
    incluir_clientes: bool
    _conv: Optional[Conversor] = None

    @property
    def conv(self) -> Conversor:
        if self._conv is None:
            self._conv = Conversor(self.db)
        return self._conv

    def usd(self, pesos, cuando):
        if pesos is None or cuando is None:
            return None
        # El día del negocio, igual que Finanzas: a las 22 en Argentina, en UTC ya es mañana
        d = utc_to_local(cuando).date() if isinstance(cuando, datetime) else cuando
        v = self.conv.valor(d)
        return round(pesos / v, 4) if v else None


@dataclass
class Calc:
    nombre: str
    tipo: str
    fn: Callable          # (fila: dict, ctx: Contexto) -> valor


@dataclass
class Tabla:
    nombre: str
    grupo: str
    descripcion: str
    clave: str
    tipos: dict                         # columna (de la consulta) → tipo
    consulta: Optional[Callable] = None   # (ctx) -> Select con columnas etiquetadas
    calculadas: list = field(default_factory=list)
    filas_py: Optional[Callable] = None   # (ctx) -> lista de dicts (tablas armadas en Python)
    solo_con_clientes: tuple = ()        # columnas que solo salen si el token lo permite

    def columnas(self, ctx: Contexto) -> list:
        cols = [(n, t) for n, t in self.tipos.items() if ctx.incluir_clientes or n not in self.solo_con_clientes]
        return cols + [(c.nombre, c.tipo) for c in self.calculadas]


# ── Columnas calculadas comunes ──────────────────────────────────────────────
def _minutos(f, _):
    if not f.get("inicio") or not f.get("fin"):
        return None
    return round((f["fin"] - f["inicio"]).total_seconds() / 60, 1)


def _horas(f, _):
    if not f.get("desde") or not f.get("hasta"):
        return None
    return round((f["hasta"] - f["desde"]).total_seconds() / 3600, 2)


def _demora_dias(f, _):
    if not f.get("fecha_envio") or not f.get("fecha_recepcion"):
        return None
    return round((f["fecha_recepcion"] - f["fecha_envio"]).total_seconds() / 86400, 1)


# ── Las tablas ───────────────────────────────────────────────────────────────
def _q_proveedores(ctx):
    P = models.Proveedor
    return select(P.id.label("id"), P.nombre.label("nombre"), P.razon_social.label("razon_social"),
                  P.cuit.label("cuit"), P.condicion_pago.label("condicion_pago"), P.demora_dias.label("demora_pactada_dias"),
                  P.activo.label("activo"), P.fecha_creacion.label("fecha_creacion"))


def _q_repuestos(ctx):
    R = models.Repuesto
    return select(R.id.label("id"), R.codigo.label("codigo"), R.nombre.label("nombre"), R.categoria.label("categoria"),
                  R.proveedor_id.label("proveedor_id"), R.proveedor.label("proveedor"), R.precio.label("precio"),
                  R.stock.label("stock"), R.stock_minimo.label("stock_minimo"))


def _q_pedidos(ctx):
    P = models.PedidoProveedor
    return select(P.id.label("id"), P.proveedor_id.label("proveedor_id"), P.proveedor.label("proveedor"),
                  P.estado.label("estado"), P.fecha_creacion.label("fecha_creacion"), P.fecha_envio.label("fecha_envio"),
                  P.fecha_recepcion.label("fecha_recepcion"), P.factura_numero.label("factura_numero"),
                  P.factura_fecha.label("factura_fecha"))


def _q_pedido_items(ctx):
    I, P, R = models.PedidoItem, models.PedidoProveedor, models.Repuesto
    # Lo que costó cada entrega: la suma de sus movimientos. Los anteriores a la migración 0013 no
    # dicen de qué ítem son: esas unidades (o todo, si no cierra) van con el último precio
    M = models.StockMovimiento
    precio = func.coalesce(I.precio_real, I.precio)
    entradas = (select(M.pedido_item_id.label("item"), func.sum(M.cantidad).label("unidades"),
                       func.sum(M.cantidad * M.costo_unitario).label("importe"))
                .where(M.pedido_item_id.isnot(None), M.tipo == "reposicion", M.anulado.is_(False), M.costo_unitario.isnot(None))
                .group_by(M.pedido_item_id).subquery())
    importe = case((entradas.c.unidades == I.recibido, entradas.c.importe),
                   (entradas.c.unidades < I.recibido,
                    entradas.c.importe + (I.recibido - entradas.c.unidades) * func.coalesce(precio, 0)),
                   else_=I.recibido * precio)
    return (select(I.id.label("id"), I.pedido_id.label("pedido_id"), P.proveedor_id.label("proveedor_id"),
                   P.proveedor.label("proveedor"), I.repuesto_id.label("repuesto_id"), R.nombre.label("repuesto"),
                   P.estado.label("estado_pedido"), I.cantidad.label("cantidad"), I.recibido.label("recibido"),
                   I.precio.label("precio_pedido"), I.precio_real.label("precio_real"),
                   importe.label("importe_recibido"),
                   P.fecha_creacion.label("fecha_pedido"), P.fecha_envio.label("fecha_envio"),
                   P.fecha_recepcion.label("fecha_recepcion"))
            .select_from(I).join(P, P.id == I.pedido_id).outerjoin(R, R.id == I.repuesto_id)
            .outerjoin(entradas, entradas.c.item == I.id))


def _q_movimientos(ctx):
    M, R, I = models.StockMovimiento, models.Repuesto, models.PedidoItem
    return (select(M.id.label("id"), M.fecha.label("fecha"), M.repuesto_id.label("repuesto_id"), R.nombre.label("repuesto"),
                   M.tipo.label("tipo"), M.cantidad.label("cantidad"), M.costo_unitario.label("costo_unitario"),
                   (M.cantidad * M.costo_unitario).label("importe"), M.ticket_id.label("ticket_id"),
                   I.pedido_id.label("pedido_id"), M.anulado.label("anulado"))
            .select_from(M).outerjoin(R, R.id == M.repuesto_id).outerjoin(I, I.id == M.pedido_item_id))


def _q_stock_diario(ctx):
    S, R = models.StockDiario, models.Repuesto
    return (select(S.id.label("id"), S.fecha.label("fecha"), S.repuesto_id.label("repuesto_id"), R.nombre.label("repuesto"),
                   R.proveedor_id.label("proveedor_id"), S.stock.label("stock"), S.costo_unitario.label("costo_unitario"),
                   (S.stock * S.costo_unitario).label("valor"))
            .select_from(S).outerjoin(R, R.id == S.repuesto_id))


def _q_presupuesto_items(ctx):
    I, P, T, Pr = models.PresupuestoItem, models.Presupuesto, models.Ticket, models.Producto
    cerrado = P.estado.in_((models.PresupuestoEstado.APROBADO.value, models.PresupuestoEstado.RECHAZADO.value))
    return (select(I.id.label("id"), P.ticket_id.label("ticket_id"), T.numero_rma.label("rma"),
                   P.estado.label("estado_presupuesto"), P.fecha_creacion.label("fecha_presupuesto"),
                   case((cerrado, P.fecha_actualizacion), else_=None).label("fecha_respuesta"),
                   I.descripcion.label("descripcion"), I.repuesto_id.label("repuesto_id"), I.cantidad.label("cantidad"),
                   I.costo_interno.label("costo_unitario"), I.precio_cliente.label("precio_unitario"),
                   (I.cantidad * I.costo_interno).label("costo"), (I.cantidad * I.precio_cliente).label("precio"),
                   (I.cantidad * (I.precio_cliente - I.costo_interno)).label("margen"),
                   T.producto_id.label("producto_id"), Pr.categoria.label("categoria"), T.en_garantia.label("en_garantia"),
                   I.cantidad.label("cantidad_decimal"))
            .select_from(I).join(P, P.id == I.presupuesto_id).join(T, T.id == P.ticket_id)
            .outerjoin(Pr, Pr.id == T.producto_id))


def _q_mano_obra(ctx):
    W, U = models.TiempoTrabajo, models.Usuario
    return (select(W.id.label("id"), W.ticket_id.label("ticket_id"), W.usuario_id.label("tecnico_id"),
                   U.nombre.label("tecnico"), W.categoria.label("categoria"), W.inicio.label("inicio"), W.fin.label("fin"),
                   W.tarifa_hora.label("tarifa_hora"), W.manual.label("manual"))
            .select_from(W).outerjoin(U, U.id == W.usuario_id))


def _q_tickets(ctx):
    T, Pr = models.Ticket, models.Producto
    Tec, Cli = aliased(models.Usuario), aliased(models.Usuario)
    return (select(T.id.label("id"), T.numero_rma.label("rma"), T.estado.label("estado"), T.prioridad.label("prioridad"),
                   T.producto_id.label("producto_id"), T.producto.label("producto"), Pr.marca.label("marca"),
                   Pr.modelo.label("modelo"), Pr.categoria.label("categoria"), T.en_garantia.label("en_garantia"),
                   T.tecnico_asignado.label("tecnico_id"), Tec.nombre.label("tecnico"),
                   T.usuario_id.label("cliente_id"), Cli.tipo_cliente.label("tipo_cliente"),
                   Cli.nombre.label("cliente"), Cli.email.label("cliente_email"), Cli.telefono.label("cliente_telefono"),
                   T.fecha_creacion.label("fecha_ingreso"), T.fecha_listo.label("fecha_listo"),
                   T.fecha_cierre.label("fecha_cierre"), T.deadline_sla.label("vence_sla"),
                   T.reingreso_de.label("reingreso_de"), T.reingreso_garantia.label("reingreso_en_garantia"))
            .select_from(T).outerjoin(Pr, Pr.id == T.producto_id)
            .outerjoin(Tec, Tec.id == T.tecnico_asignado).outerjoin(Cli, Cli.id == T.usuario_id))


def _q_estados(ctx):
    E = models.TicketStatusConfig
    return select(E.id.label("id"), E.valor.label("valor"), E.etiqueta.label("etiqueta"), E.orden.label("orden"),
                  E.es_final.label("es_final"), E.activo.label("activo"))


def _q_historial(ctx):
    H, T = models.HistorialEstado, models.Ticket
    hasta = func.lead(H.fecha, type_=H.fecha.type).over(partition_by=H.ticket_id, order_by=(H.fecha, H.id))
    return (select(H.id.label("id"), H.ticket_id.label("ticket_id"), T.numero_rma.label("rma"),
                   H.estado_anterior.label("estado_anterior"), H.estado_nuevo.label("estado"),
                   H.fecha.label("desde"), hasta.label("hasta"), H.usuario_id.label("usuario_id"))
            .select_from(H).join(T, T.id == H.ticket_id)
            .where(H.tipo_evento == models.EventoHistorial.CAMBIO_ESTADO.value))


def _cotizaciones_diarias(ctx):
    """Una fila por día desde la primera cotización hasta hoy (fines de semana y
    feriados con la del día hábil anterior), para cruzar con cualquier fecha."""
    from .horas import hoy
    c = ctx.conv
    if not c.fechas:
        return []
    filas, d, fin = [], c.fechas[0], hoy()
    reales = set(c.fechas)
    while d <= fin:
        filas.append({"fecha": d, "valor": c.valor(d), "dia_habil_con_dato": d in reales})
        d += timedelta(days=1)
    return filas


TABLAS = [
    Tabla("proveedores", "Compras y stock", "Proveedores: condición de pago y demora pactada", "id",
          {"id": "int", "nombre": "str", "razon_social": "str", "cuit": "str", "condicion_pago": "str",
           "demora_pactada_dias": "int", "activo": "bool", "fecha_creacion": "dt"}, _q_proveedores),
    Tabla("repuestos", "Compras y stock", "Repuestos con precio y stock actual", "id",
          {"id": "int", "codigo": "str", "nombre": "str", "categoria": "str", "proveedor_id": "int", "proveedor": "str",
           "precio": "dec", "stock": "int", "stock_minimo": "int"}, _q_repuestos),
    Tabla("pedidos", "Compras y stock", "Pedidos a proveedor: estado, fechas y factura", "id",
          {"id": "int", "proveedor_id": "int", "proveedor": "str", "estado": "str", "fecha_creacion": "dt",
           "fecha_envio": "dt", "fecha_recepcion": "dt", "factura_numero": "str", "factura_fecha": "dt"}, _q_pedidos,
          [Calc("demora_real_dias", "dec", _demora_dias)]),
    Tabla("pedido_items", "Compras y stock", "Ítems de pedidos: cantidad pedida y recibida, precio pedido y real", "id",
          {"id": "int", "pedido_id": "int", "proveedor_id": "int", "proveedor": "str", "repuesto_id": "int", "repuesto": "str",
           "estado_pedido": "str", "cantidad": "int", "recibido": "int", "precio_pedido": "dec", "precio_real": "dec",
           "importe_recibido": "dec", "fecha_pedido": "dt", "fecha_envio": "dt", "fecha_recepcion": "dt"}, _q_pedido_items,
          [Calc("importe_recibido_usd", "dec", lambda f, c: c.usd(f["importe_recibido"], f["fecha_recepcion"] or f["fecha_envio"]))]),
    Tabla("movimientos_stock", "Compras y stock", "Movimientos de stock con su costo unitario de ese momento", "id",
          {"id": "int", "fecha": "dt", "repuesto_id": "int", "repuesto": "str", "tipo": "str", "cantidad": "int",
           "costo_unitario": "dec", "importe": "dec", "ticket_id": "int", "pedido_id": "int", "anulado": "bool"},
          _q_movimientos, [Calc("importe_usd", "dec", lambda f, c: c.usd(f["importe"], f["fecha"]))]),
    Tabla("stock_diario", "Compras y stock", "Foto diaria del stock y su valor", "id",
          {"id": "int", "fecha": "date", "repuesto_id": "int", "repuesto": "str", "proveedor_id": "int", "stock": "int",
           "costo_unitario": "dec", "valor": "dec"}, _q_stock_diario,
          [Calc("valor_usd", "dec", lambda f, c: c.usd(f["valor"], f["fecha"]))]),
    Tabla("presupuesto_items", "Finanzas y taller", "Ítems de presupuestos: costo, precio y margen", "id",
          {"id": "int", "ticket_id": "int", "rma": "str", "estado_presupuesto": "str", "fecha_presupuesto": "dt",
           "fecha_respuesta": "dt", "descripcion": "str", "repuesto_id": "int", "cantidad": "int", "costo_unitario": "dec",
           "precio_unitario": "dec", "costo": "dec", "precio": "dec", "margen": "dec", "producto_id": "int",
           "categoria": "str", "en_garantia": "bool", "cantidad_decimal": "dec"}, _q_presupuesto_items,
          [Calc("precio_usd", "dec", lambda f, c: c.usd(f["precio"], f["fecha_respuesta"] or f["fecha_presupuesto"])),
           Calc("costo_usd", "dec", lambda f, c: c.usd(f["costo"], f["fecha_respuesta"] or f["fecha_presupuesto"])),
           Calc("margen_usd", "dec", lambda f, c: c.usd(f["margen"], f["fecha_respuesta"] or f["fecha_presupuesto"]))]),
    Tabla("mano_obra", "Finanzas y taller", "Tramos de trabajo: minutos × tarifa de ese momento", "id",
          {"id": "int", "ticket_id": "int", "tecnico_id": "int", "tecnico": "str", "categoria": "str", "inicio": "dt",
           "fin": "dt", "tarifa_hora": "dec", "manual": "bool"}, _q_mano_obra,
          [Calc("minutos", "dec", _minutos),
           Calc("costo", "dec", lambda f, c: round(_minutos(f, c) / 60 * f["tarifa_hora"], 2)
                if _minutos(f, c) is not None and f["tarifa_hora"] else None),
           Calc("costo_usd", "dec", lambda f, c: c.usd(_minutos(f, c) / 60 * f["tarifa_hora"], f["inicio"])
                if _minutos(f, c) is not None and f["tarifa_hora"] else None)]),
    Tabla("tickets", "Finanzas y taller", "Tickets: producto, garantía, técnico y fechas", "id",
          {"id": "int", "rma": "str", "estado": "str", "prioridad": "str", "producto_id": "int", "producto": "str",
           "marca": "str", "modelo": "str", "categoria": "str", "en_garantia": "bool", "tecnico_id": "int", "tecnico": "str",
           "cliente_id": "int", "tipo_cliente": "str", "cliente": "str", "cliente_email": "str", "cliente_telefono": "str",
           "fecha_ingreso": "dt", "fecha_listo": "dt", "fecha_cierre": "dt", "vence_sla": "dt", "reingreso_de": "int",
           "reingreso_en_garantia": "bool"}, _q_tickets,
          solo_con_clientes=("cliente", "cliente_email", "cliente_telefono")),
    Tabla("historial_estados", "Finanzas y taller", "Cada estado por el que pasó un ticket y cuánto duró", "id",
          {"id": "int", "ticket_id": "int", "rma": "str", "estado_anterior": "str", "estado": "str", "desde": "dt",
           "hasta": "dt", "usuario_id": "int"}, _q_historial, [Calc("horas", "dec", _horas)]),
    Tabla("estados", "Finanzas y taller", "Los estados de los tickets y cuáles son finales", "id",
          {"id": "int", "valor": "str", "etiqueta": "str", "orden": "int", "es_final": "bool", "activo": "bool"}, _q_estados),
    Tabla("cotizaciones", "Finanzas y taller", "Dólar por día (BCRA o carga manual; días sin dato con el hábil anterior)",
          "fecha", {"fecha": "date", "valor": "dec", "dia_habil_con_dato": "bool"}, filas_py=_cotizaciones_diarias),
]
POR_NOMBRE = {t.nombre: t for t in TABLAS}


# ── $metadata y documento de servicio ────────────────────────────────────────
def metadata(ctx: Contexto) -> str:
    tipos, sets = [], []
    for t in TABLAS:
        props = []
        for n, ti in t.columnas(ctx):
            extra = ' Scale="variable"' if ti == "dec" else ""
            nulo = ' Nullable="false"' if n == t.clave else ""
            props.append(f'<Property Name="{n}" Type="{EDM[ti]}"{nulo}{extra}/>')
        tipos.append(f'<EntityType Name="{t.nombre}"><Key><PropertyRef Name="{t.clave}"/></Key>{"".join(props)}</EntityType>')
        sets.append(f'<EntitySet Name="{t.nombre}" EntityType="{NS}.{t.nombre}"/>')
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<edmx:Edmx Version="4.0" xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx">'
            '<edmx:DataServices><Schema Namespace="' + NS + '" xmlns="http://docs.oasis-open.org/odata/ns/edm">'
            + "".join(tipos) + '<EntityContainer Name="Contenedor">' + "".join(sets) +
            '</EntityContainer></Schema></edmx:DataServices></edmx:Edmx>')


def servicio(base: str) -> dict:
    return {"@odata.context": base + "$metadata",
            "value": [{"name": t.nombre, "kind": "EntitySet", "url": t.nombre} for t in TABLAS]}


# ── $filter / $orderby ───────────────────────────────────────────────────────
_COND = re.compile(r"^\(*\s*([A-Za-z_][A-Za-z0-9_]*)\s+(eq|ne|gt|ge|lt|le)\s+(.+?)\s*\)*$", re.I)
_DT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$")
_D = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _literal(texto: str, tipo: str):
    t = texto.strip()
    if t.lower() == "null":
        return None
    if t.startswith("'") and t.endswith("'"):
        valor = t[1:-1].replace("''", "'")
    elif _DT.match(t) and tipo == "date":
        valor = date.fromisoformat(t[:10])      # RangeStart / RangeEnd: el día que dice, sin pasarlo a UTC
    elif _DT.match(t):
        dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
        valor = (dt.astimezone(timezone.utc) if dt.tzinfo else dt).replace(tzinfo=None)
    elif _D.match(t):
        valor = date.fromisoformat(t)
    elif t.lower() in ("true", "false"):
        valor = t.lower() == "true"
    else:
        try:
            valor = float(t) if any(ch in t for ch in ".eE") else int(t)
        except ValueError:
            raise ErrorOData(f"No se entiende el valor «{t}» del filtro")
    if tipo == "dt" and isinstance(valor, date) and not isinstance(valor, datetime):
        valor = datetime.combine(valor, datetime.min.time())
    return valor


def parsear_filtro(texto: str, tipos: dict) -> list:
    """'fecha ge 2026-01-01T00:00:00Z and fecha lt 2026-02-01T00:00:00Z' →
    [(columna, op, valor)]. Solo comparaciones unidas con and."""
    if not texto or not texto.strip():
        return []
    partes = re.split(r"\s+and\s+", texto.strip(), flags=re.I)
    conds = []
    for p in partes:
        m = _COND.match(p.strip())
        if not m or re.search(r"\s(or|not)\s|\(", m.group(3)):
            raise ErrorOData("Filtro no soportado: solo comparaciones (eq, ne, gt, ge, lt, le) unidas con «and»", 501)
        col, op, lit = m.group(1), m.group(2).lower(), m.group(3)
        if col not in tipos:
            raise ErrorOData(f"La columna «{col}» no existe o no se puede filtrar")
        conds.append((col, op, _literal(lit, tipos[col])))
    return conds


_OPS = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "gt": lambda a, b: a > b,
        "ge": lambda a, b: a >= b, "lt": lambda a, b: a < b, "le": lambda a, b: a <= b}


def _orden(texto: str, permitidas) -> list:
    out = []
    for parte in (texto or "").split(","):
        parte = parte.strip()
        if not parte:
            continue
        nombre, _, dirc = parte.partition(" ")
        if nombre not in permitidas:
            raise ErrorOData(f"No se puede ordenar por «{nombre}»")
        out.append((nombre, dirc.strip().lower() == "desc"))
    return out


# ── Lectura de una tabla ─────────────────────────────────────────────────────
def _valor(v, tipo):
    if v is None:
        return None
    if tipo == "dt":   # sin fracción de segundo: la columna se declara con precisión 0
        return iso_utc(v.replace(microsecond=0)) if isinstance(v, datetime) else v
    if tipo == "date":
        return v.isoformat() if isinstance(v, (date, datetime)) else v
    if tipo == "dec":
        return round(float(v), 4)
    if tipo == "int":
        return int(v)
    if tipo == "bool":
        return bool(v)
    return str(v) if not isinstance(v, str) else v


def leer(ctx: Contexto, nombre: str, params: dict, base: str) -> dict:
    t = POR_NOMBRE.get(nombre)
    if t is None:
        raise ErrorOData(f"No existe la tabla «{nombre}»", 404)
    cols = t.columnas(ctx)
    tipos_todas = dict(cols)
    tipos_sql = {n: ti for n, ti in t.tipos.items() if n in tipos_todas}
    try:
        top = int(params["$top"]) if params.get("$top") not in (None, "") else None
        skip = int(params.get("$skiptoken") or params.get("$skip") or 0)
    except ValueError:
        raise ErrorOData("$top y $skip tienen que ser números")
    if (top is not None and top < 0) or skip < 0:
        raise ErrorOData("$top y $skip no pueden ser negativos")
    elegidas = [c.strip() for c in (params.get("$select") or "").split(",") if c.strip()]
    for c in elegidas:
        if c not in tipos_todas:
            raise ErrorOData(f"La columna «{c}» no existe")
    conds = parsear_filtro(params.get("$filter", ""), tipos_sql if t.consulta else tipos_todas)
    orden = _orden(params.get("$orderby", ""), tipos_sql if t.consulta else tipos_todas)
    cuantas = min(top, PAGINA) if top is not None else PAGINA
    contar = str(params.get("$count", "")).lower() == "true"
    total = None

    if t.consulta is not None:
        sq = t.consulta(ctx).subquery("t")
        where = []
        for col, op, val in conds:
            c = sq.c[col]
            where.append(c.is_(None) if val is None and op == "eq" else
                         c.isnot(None) if val is None and op == "ne" else _OPS[op](c, val))
        q = select(*[sq.c[n] for n in tipos_sql]).where(and_(*where)) if where else select(*[sq.c[n] for n in tipos_sql])
        if contar:
            total = ctx.db.execute(select(func.count()).select_from(q.subquery())).scalar()
        q = q.order_by(*[(sq.c[n].desc() if d else sq.c[n].asc()) for n, d in orden], sq.c[t.clave].asc())
        filas = [dict(r._mapping) for r in ctx.db.execute(q.offset(skip).limit(cuantas + 1))]
    else:
        filas = t.filas_py(ctx)
        for col, op, val in conds:
            filas = [f for f in filas if f.get(col) is not None and _OPS[op](f[col], val)] if val is not None else \
                [f for f in filas if (f.get(col) is None) == (op == "eq")]
        for n, d in reversed(orden or []):
            filas.sort(key=lambda f: (f.get(n) is None, f.get(n)), reverse=d)
        total = len(filas) if contar else None
        filas = filas[skip:skip + cuantas + 1]

    hay_mas = len(filas) > cuantas
    filas = filas[:cuantas]
    salida = []
    for f in filas:
        for c in t.calculadas:
            try:
                f[c.nombre] = c.fn(f, ctx)
            except (TypeError, ZeroDivisionError):
                f[c.nombre] = None
        salida.append({n: _valor(f.get(n), ti) for n, ti in cols if not elegidas or n in elegidas})
    out = {"@odata.context": f"{base}$metadata#{nombre}" + (f"({','.join(elegidas)})" if elegidas else "")}
    if total is not None:
        out["@odata.count"] = total
    out["value"] = salida
    restan = None if top is None else top - len(salida)
    if hay_mas and (restan is None or restan > 0):
        from urllib.parse import urlencode
        siguiente = {k: v for k, v in params.items() if k in ("$filter", "$select", "$orderby", "$count") and v}
        siguiente["$skip"] = skip + len(salida)
        if restan is not None:
            siguiente["$top"] = restan
        out["@odata.nextLink"] = f"{base}{nombre}?{urlencode(siguiente)}"
    return out


def contar(db: Session) -> dict:
    ctx = Contexto(db, False)
    out = {}
    for t in TABLAS:
        if t.consulta is not None:
            out[t.nombre] = db.execute(select(func.count()).select_from(t.consulta(ctx).subquery())).scalar()
        else:
            out[t.nombre] = len(t.filas_py(ctx))
    return out
