"""
encuestas.py — Encuesta de satisfacción al cerrar el ticket.

El cliente califica de 1 a 5 (con comentario opcional) una sola vez por
ticket, desde su cuenta o desde el seguimiento público (RMA + N° de serie,
así también pueden responder los clientes de mostrador sin clave).
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import ajustes, models
from ..timeutils import utcnow
from . import avisos


PUNTAJE_BAJO = 2      # de acá para abajo se avisa


def _cerrado(db: Session, t: models.Ticket) -> bool:
    return bool(ajustes.get(db, "encuesta_activa")) and t.estado == models.TicketStatus.CERRADO.value


def _no_se_reparo(t: models.Ticket) -> bool:
    """Rechazó el presupuesto: preguntarle «¿cómo te fue con la reparación?» no tiene sentido."""
    return bool(t.presupuesto and t.presupuesto.estado == models.PresupuestoEstado.RECHAZADO.value)


def pendiente(db: Session, t: models.Ticket) -> bool:
    """Hay que ofrecérsela: cerrado, reparado y sin responder."""
    return _cerrado(db, t) and t.encuesta is None and not _no_se_reparo(t)


def visible(db: Session, t: models.Ticket) -> bool:
    """Para responderla o para ver la que ya respondió."""
    return pendiente(db, t) or (_cerrado(db, t) and t.encuesta is not None)


def responder(db: Session, t: models.Ticket, puntaje: int, comentario: str, origen: str) -> models.Encuesta:
    if not _cerrado(db, t):
        raise HTTPException(status_code=400, detail="La encuesta está disponible cuando se cierra el ticket.")
    if t.encuesta is not None:
        raise HTTPException(status_code=409, detail="Esta reparación ya fue calificada. ¡Gracias!")
    if _no_se_reparo(t):
        raise HTTPException(status_code=400, detail="En este ticket no se hizo la reparación: no hay encuesta.")
    if not isinstance(puntaje, int) or not 1 <= puntaje <= 5:
        raise HTTPException(status_code=400, detail="El puntaje va de 1 a 5.")
    e = models.Encuesta(ticket_id=t.id, puntaje=puntaje, comentario=(comentario or "").strip()[:1000] or None,
                        origen=origen)
    db.add(e)
    t.encuesta = e
    if puntaje <= PUNTAJE_BAJO:
        _avisar(db, t, e)
    return e


def _avisar(db: Session, t: models.Ticket, e: models.Encuesta) -> None:
    """A los administradores y al técnico, para llamarlo a tiempo. Solo dentro del sistema."""
    quienes = avisos.admins(db)
    if t.tecnico and t.tecnico.activo and t.tecnico not in quienes:
        quienes.append(t.tecnico)
    texto = f"{t.cliente.nombre if t.cliente else 'El cliente'} calificó la reparación con {e.puntaje} de 5."
    avisos.notificar(db, quienes, models.TipoNotificacion.COMENTARIO, f"Un cliente quedó mal: {t.numero_rma}",
                     texto + (f" «{e.comentario}»" if e.comentario else ""), ticket_id=t.id)


def resumen(db: Session, dias: int = 90) -> dict:
    desde = utcnow() - timedelta(days=dias)
    encuestas = (db.query(models.Encuesta).filter(models.Encuesta.fecha >= desde)
                 .order_by(models.Encuesta.fecha.desc()).all())
    cerrados = (db.query(models.Ticket).filter(models.Ticket.estado == models.TicketStatus.CERRADO.value,
                                               models.Ticket.fecha_cierre >= desde).count())
    n = len(encuestas)
    return {
        "dias": dias, "cantidad": n, "cerrados": cerrados,
        "tasa_respuesta": round(n / cerrados, 3) if cerrados else None,
        "promedio": round(sum(e.puntaje for e in encuestas) / n, 2) if n else None,
        "distribucion": {str(p): sum(1 for e in encuestas if e.puntaje == p) for p in range(1, 6)},
        # Los que quedaron mal van primero, aunque no hayan escrito nada
        "comentarios": [{"ticket_id": e.ticket_id, "numero_rma": e.ticket.numero_rma, "puntaje": e.puntaje,
                         "comentario": e.comentario, "fecha": e.fecha,
                         "cliente": e.ticket.cliente.nombre if e.ticket.cliente else None,
                         "telefono": e.ticket.cliente.telefono if e.ticket.cliente else None,
                         "tecnico": e.ticket.tecnico.nombre if e.ticket.tecnico else None}
                        for e in sorted((e for e in encuestas if e.comentario or e.puntaje <= PUNTAJE_BAJO),
                                        key=lambda e: e.puntaje > PUNTAJE_BAJO)[:10]],
    }
