"""
presupuesto_recordatorio.py — Presupuestos enviados que el cliente no respondió.

- La tarea periódica (la misma de los SLA) le recuerda al cliente cada N días
  (Ajustes → Retiro; 0 = apagado, como viene de fábrica).
- Con el último recordatorio avisa una vez al técnico asignado y a los
  administradores, y no insiste más.
- Si el presupuesto se vuelve a enviar, la cuenta empieza de nuevo.
- Los tickets ya cerrados o cancelados no reciben nada.
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, joinedload

from .. import ajustes, models
from ..timeutils import utcnow
from . import avisos

P = models.Presupuesto


def _sin_respuesta(db: Session, antes: datetime) -> list:
    """Enviados hasta `antes`, de tickets que siguen abiertos."""
    finales = {e.valor for e in db.query(models.TicketStatusConfig).filter_by(es_final=True).all()}
    finales |= {models.TicketStatus.CERRADO.value, models.TicketStatus.CANCELADO.value}
    return (db.query(P).join(P.ticket)
            .options(joinedload(P.ticket).joinedload(models.Ticket.cliente),
                     joinedload(P.ticket).joinedload(models.Ticket.tecnico))
            .filter(P.estado == models.PresupuestoEstado.ENVIADO.value, P.fecha_actualizacion <= antes,
                    models.Ticket.estado.notin_(finales))
            .order_by(P.fecha_actualizacion.asc()).all())


def _hace(dias: int) -> str:
    return "desde hace 1 día" if dias == 1 else f"desde hace {dias} días"


def _avisar_taller(db: Session, t: models.Ticket, dias: int) -> None:
    destinatarios = [t.tecnico] if t.tecnico and t.tecnico.activo else []
    destinatarios += [a for a in avisos.admins(db) if a not in destinatarios]
    avisos.notificar(db, destinatarios, models.TipoNotificacion.PRESUPUESTO,
                     f"Presupuesto sin respuesta: {t.numero_rma}",
                     f"{t.cliente.nombre if t.cliente else 'El cliente'} no responde el presupuesto de {t.producto} "
                     f"{_hace(dias)}. Ya no se le mandan más recordatorios.",
                     ticket_id=t.id)


def revisar(db: Session, ahora: datetime = None) -> int:
    """Recordatorios al cliente y aviso al taller con el último. Devuelve cuántos recordatorios mandó."""
    cada = ajustes.get(db, "presupuesto_recordatorio_dias")
    if not cada:
        return 0
    ahora = ahora or utcnow()
    maximo = ajustes.get(db, "presupuesto_recordatorio_max")
    antes = ahora - timedelta(days=cada)
    from . import email
    n = 0
    for p in _sin_respuesta(db, antes):
        # Un recordatorio anterior al envío es de un ciclo viejo: el presupuesto se reenvió
        vigente = p.recordatorio_ultimo is not None and p.recordatorio_ultimo >= p.fecha_actualizacion
        hechos = p.recordatorios if vigente else 0
        if hechos >= maximo or (vigente and p.recordatorio_ultimo > antes):
            continue
        # Nunca se le recordó y ya espera más de dos plazos (p. ej. desde antes de activar los
        # recordatorios): no se le escribe tarde y de golpe. El taller lo sigue viendo en
        # «Presupuestos sin respuesta»; si lo reenvía, la cuenta empieza de nuevo.
        if not vigente and p.fecha_actualizacion <= ahora - timedelta(days=2 * cada):
            continue
        # fecha_actualizacion va explícita: si no, el onupdate del modelo la pisa con la hora
        # actual y se pierde desde cuándo espera (panel, filtros y este mismo ciclo).
        # El filtro por estado evita avisar si el cliente respondió mientras tanto.
        tocadas = (db.query(P).filter(P.id == p.id, P.estado == models.PresupuestoEstado.ENVIADO.value)
                   .update({"recordatorios": hechos + 1, "recordatorio_ultimo": ahora,
                            "fecha_actualizacion": P.fecha_actualizacion}, synchronize_session=False))
        if not tocadas:
            continue
        t, dias = p.ticket, (ahora - p.fecha_actualizacion).days
        if t.cliente:
            avisos.notificar(db, [t.cliente], models.TipoNotificacion.PRESUPUESTO,
                             f"Tu presupuesto espera respuesta: {t.numero_rma}",
                             f"El presupuesto de tu {t.producto} espera tu respuesta {_hace(dias)}.",
                             ticket_id=t.id)
        email.cliente_presupuesto_recordatorio(db, t)
        if hechos + 1 >= maximo:
            _avisar_taller(db, t, dias)
        n += 1
    db.commit()
    return n
