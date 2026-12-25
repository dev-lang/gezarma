"""
presupuestos.py — Lógica de presupuestos, reutilizable fuera del router.

Versiones, ítems vinculados a repuestos, descuento de stock al aprobar y
estadísticas financieras. Lo usa routers/budget.py. Ninguna función hace commit:
lo decide quien llama.
"""
import re
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..timeutils import iso_utc, now_local, utc_to_local
from . import importes, stock_service
from .cotizaciones import Conversor
from .ticket_service import log_event


def _snapshot_items(items) -> list:
    return [
        {
            "descripcion":    i.descripcion,
            "cantidad":       i.cantidad,
            "costo_interno":  i.costo_interno,
            "precio_cliente": i.precio_cliente,
            "costo_total":    i.cantidad * i.costo_interno,
            "precio_total":   i.cantidad * i.precio_cliente,
            "repuesto_id":    i.repuesto_id,
        }
        for i in items
    ]


def guardar_version(db: Session, presupuesto: models.Presupuesto, usuario_id: int):
    """Snapshot the current state of a presupuesto before modifying it."""
    version = models.PresupuestoVersion(
        presupuesto_id=presupuesto.id,
        version=presupuesto.version,
        estado=presupuesto.estado,
        notas=presupuesto.notas,
        items_snapshot=_snapshot_items(presupuesto.items),
        usuario_id=usuario_id,
    )
    db.add(version)


# ── Historial ────────────────────────────────────────────────────────────────

CANALES = {"telefono": " por teléfono", "whatsapp": " por WhatsApp", "en_persona": " en persona", "mail": " por mail",
           None: ", sin indicar cómo respondió"}


def anotar_estado(db: Session, presupuesto: models.Presupuesto, usuario_id: int, anterior: str, nuevo: str,
                  version_vista: int, del_taller: bool = False, canal: str | None = None, nota: str | None = None) -> None:
    """El único lugar que escribe el evento «presupuesto_estado»: es la prueba de qué se aprobó.

    Los estados van en valor_anterior / valor_nuevo, nunca en estado_nuevo: el seguimiento
    público muestra todo evento que lo tenga, y «aprobado» no es un estado del equipo.
    Si la respuesta del cliente la carga el taller, dice cómo contestó. La nota va en un evento
    aparte, que es interno: el cliente lee este."""
    from .documentos import _pesos
    total = importes.del_presupuesto(db, presupuesto).final
    anterior, nuevo = (models.PresupuestoEstado(e).value for e in (anterior, nuevo))
    respuesta = del_taller and nuevo in ("aprobado", "rechazado")
    que = f"Presupuesto {nuevo}{CANALES[canal]}" if respuesta else f"Presupuesto: {anterior} → {nuevo}"
    log_event(db, presupuesto.ticket_id, usuario_id, models.EventoHistorial.PRESUPUESTO_ESTADO,
              f"{que} · versión {version_vista} · total {_pesos(total)}",
              campo="presupuesto", val_ant=anterior, val_nuevo=nuevo)
    if respuesta and (nota or "").strip():
        log_event(db, presupuesto.ticket_id, usuario_id, models.EventoHistorial.PRESUPUESTO_NOTA,
                  f"Respuesta del presupuesto: {nota.strip()}")


def leer_evento(evento: models.HistorialEstado) -> tuple | None:
    """(estado anterior, estado nuevo) de un evento «presupuesto_estado». Los anteriores a
    diciembre de 2026 no tienen los campos: se leen de la frase."""
    if evento.campo == "presupuesto" and evento.valor_nuevo:
        return evento.valor_anterior, evento.valor_nuevo
    m = re.match(r"Presupuesto: (\w+) → (\w+)", evento.detalle or "")
    return m.groups() if m else None


def respuesta(presupuesto: models.Presupuesto | None) -> dict | None:
    """Qué contestó el cliente y cuándo. La fecha sale de la última versión guardada como «enviado»,
    que se guarda justo al responder: la del presupuesto cambia con cualquier edición."""
    E = models.PresupuestoEstado
    if not presupuesto or presupuesto.estado not in (E.APROBADO, E.RECHAZADO):
        return None
    fecha = max((v.fecha for v in presupuesto.versiones if v.estado == E.ENVIADO), default=None)
    return {"estado": E(presupuesto.estado).value, "fecha": iso_utc(fecha) if fecha else None}


def se_envio(presupuesto: models.Presupuesto) -> bool:
    """¿El cliente lo recibió alguna vez? Cada cambio guarda antes la versión con su estado."""
    borrador = models.PresupuestoEstado.BORRADOR
    return presupuesto.estado != borrador or any(v.estado != borrador for v in presupuesto.versiones)


# ── Ítems vinculados a repuestos ─────────────────────────────────────────────

def crear_items(db: Session, presupuesto: models.Presupuesto, items) -> None:
    for item in items:
        data = item.model_dump()
        if data.get("repuesto_id"):
            rep = db.query(models.Repuesto).filter_by(id=data["repuesto_id"]).first()
            if not rep:
                raise HTTPException(400, f"Repuesto inexistente (id {data['repuesto_id']})")
            if data["cantidad"] < 1 or float(data["cantidad"]) != int(data["cantidad"]):
                raise HTTPException(400, f"La cantidad de «{rep.nombre}» debe ser un número entero mayor a 0")
            data["descripcion"] = data["descripcion"] or rep.nombre
        elif not (data.get("descripcion") or "").strip():
            raise HTTPException(400, "Cada ítem necesita una descripción")
        db.add(models.PresupuestoItem(presupuesto_id=presupuesto.id, **data))


def descontar_repuestos(db: Session, ticket: models.Ticket, presupuesto: models.Presupuesto,
                        usuario_id: int) -> None:
    """Al aprobarse: los ítems vinculados a repuestos se agregan al ticket y se
    descuentan del stock. Si no alcanza, el stock queda negativo y se avisa
    (no se le rechaza la aprobación al cliente).

    Si el técnico ya había cargado ese repuesto en el ticket, se descuenta solo
    lo que falta: el presupuesto dice cuántos lleva la reparación en total, no
    cuántos más (antes se descontaba dos veces)."""
    pedidos = {}
    for item in presupuesto.items:
        if item.repuesto_id and item.repuesto:
            r = pedidos.setdefault(item.repuesto_id, [item.repuesto, 0])
            r[1] += int(item.cantidad)
    for repuesto_id, (repuesto, cantidad) in pedidos.items():
        assoc = db.query(models.TicketRepuesto).filter_by(ticket_id=ticket.id, repuesto_id=repuesto_id).first()
        ya = assoc.cantidad if assoc else 0
        falta = cantidad - ya
        if falta > 0:
            stock_service.agregar_al_ticket(
                db, ticket, repuesto, falta, usuario_id, permitir_negativo=True,
                nota=f"Presupuesto aprobado ({ticket.numero_rma})" + (f"; ya había {ya} en el ticket" if ya else ""))
        else:
            log_event(db, ticket.id, usuario_id, models.EventoHistorial.REPUESTO_AGREGADO,
                      detalle=f"Presupuesto aprobado: {repuesto.nombre} × {cantidad} ya estaba cargado en el ticket")


# ── Estadísticas financieras ──────────────────────────────────────────────────

PERIODOS = ("mes", "mes_pasado", "todo")


def _tramos(periodo: str, hoy: date) -> tuple | None:
    """((desde, hasta), (desde, hasta) del anterior). «mes» se compara con los mismos días del mes
    anterior, o con todo ese mes si es más corto; «mes_pasado», con el anterior entero."""
    if periodo == "todo":
        return None
    uno = hoy.replace(day=1)
    fin_ant = uno - timedelta(days=1)
    ant = fin_ant.replace(day=1)
    if periodo == "mes":
        return (uno, hoy), (ant, fin_ant.replace(day=min(hoy.day, fin_ant.day)))
    fin_trasant = ant - timedelta(days=1)
    return (ant, fin_ant), (fin_trasant.replace(day=1), fin_trasant)


def _sumar(filas, tramo=None) -> dict:
    """Totales de las filas (día, costo, ingreso, cancelado) de ese tramo. Las que no tienen
    cotización llegan con los importes en None."""
    t = {"ingreso": 0.0, "costo": 0.0, "cantidad": 0, "sin_cotizacion": 0}
    cancelados = {"cantidad": 0, "ingreso": 0.0, "costo": 0.0}
    for dia, costo, ingreso, cancelado in filas:
        if tramo and not tramo[0] <= dia <= tramo[1]:
            continue
        if costo is None and not cancelado:
            t["sin_cotizacion"] += 1
            continue
        d = cancelados if cancelado else t
        d["cantidad"] += 1
        d["ingreso"] += ingreso or 0.0
        d["costo"] += costo or 0.0
    return {**t, "cancelados": cancelados}


def estadisticas_financieras(db: Session, moneda: str = "ARS", periodo: str = "todo", hoy: date | None = None) -> dict:
    """Totales del período y evolución mensual de los presupuestos aprobados (los campos de
    schemas.FinancialStats). Aprobado no es cobrado: los de un ticket cancelado no suman y
    van aparte, en `cancelados` (otros finales sí suman). En USD, cada uno se convierte con
    la cotización de su fecha; los que no tienen cotización no suman y se cuentan en
    `sin_cotizacion`. Los `*_por_mes` traen siempre todos los meses."""
    # Totales por presupuesto aprobado sumados en la base (una consulta, sin cargar
    # cada presupuesto con sus ítems). El agrupado por día queda en Python porque
    # el día es el de la hora local del negocio.
    P, I = models.Presupuesto, models.PresupuestoItem
    aprobados = (db.query(models.Ticket.estado, P.fecha_actualizacion,
                          func.coalesce(func.sum(I.cantidad * I.costo_interno), 0.0),
                          func.coalesce(func.sum(I.cantidad * I.precio_cliente), 0.0))
                 .join(models.Ticket, P.ticket_id == models.Ticket.id)
                 .outerjoin(I, I.presupuesto_id == P.id)
                 .filter(P.estado == models.PresupuestoEstado.APROBADO)
                 .group_by(P.id, P.fecha_actualizacion, models.Ticket.estado).all())
    conv = Conversor(db) if moneda == "USD" else None
    filas = []
    for estado, fecha, costo, ingreso in aprobados:
        dia = utc_to_local(fecha).date()
        if conv is not None:
            costo, ingreso = conv.a_dolares(costo, dia), conv.a_dolares(ingreso, dia)
        filas.append((dia, costo, ingreso, estado == models.TicketStatus.CANCELADO.value))

    por_mes: dict = {}
    for dia, costo, ingreso, cancelado in filas:
        if not cancelado and costo is not None:
            m = por_mes.setdefault(dia.strftime("%Y-%m"), [0.0, 0.0])
            m[0] += costo
            m[1] += ingreso

    tramos = _tramos(periodo, hoy or now_local().date())
    actual, anterior = tramos or (None, None)
    t = _sumar(filas, actual)
    ganancia, n = t["ingreso"] - t["costo"], t["cantidad"] or 1
    antes = _sumar(filas, anterior) if anterior else None
    return dict(
        periodo=periodo,
        desde=actual[0].isoformat() if actual else None,
        hasta=actual[1].isoformat() if actual else None,
        anterior=antes and dict(
            desde=anterior[0].isoformat(), hasta=anterior[1].isoformat(), cantidad=antes["cantidad"],
            ingreso=round(antes["ingreso"], 2), costo=round(antes["costo"], 2),
            ganancia=round(antes["ingreso"] - antes["costo"], 2)),
        ganancia_total=round(ganancia, 2),
        costo_total=round(t["costo"], 2),
        ingreso_total=round(t["ingreso"], 2),
        margen_promedio=round(ganancia / t["ingreso"] * 100, 2) if t["ingreso"] else 0.0,
        ganancia_promedio_ticket=round(ganancia / n, 2),
        costo_promedio_ticket=round(t["costo"] / n, 2),
        tickets_con_presupuesto=t["cantidad"],
        moneda=moneda,
        sin_cotizacion=t["sin_cotizacion"],
        cancelados={k: round(v, 2) for k, v in t["cancelados"].items()},
        con_iva=importes.criterio(db)["precios"] == "con",
        ganancias_por_mes={k: round(i - c, 2) for k, (c, i) in sorted(por_mes.items())},
        ingresos_por_mes={k: round(i, 2) for k, (c, i) in sorted(por_mes.items())},
        costos_por_mes={k: round(c, 2) for k, (c, i) in sorted(por_mes.items())},
    )
