"""
estados.py — Cambiar el estado de un ticket con todas sus consecuencias
(SLA, cierre, aviso de retiro, historial, notificaciones y mail al cliente).

Lo usan PUT /tickets/{id}/status y los cambios automáticos (envío al fabricante y su vuelta).
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import ajustes, models
from ..timeutils import utcnow
from . import avisos, email, horas, ubicaciones
from . import retiro as retiro_service
from .ticket_service import calculate_sla_deadline, log_event, notify_ticket_actors

VALID_ESTADOS = {s.value for s in models.TicketStatus}


def validar(db: Session, estado: str) -> models.TicketStatusConfig:
    """Los estados se configuran en Administración → Estados (no solo los de fábrica)."""
    cfgs = {e.valor: e for e in db.query(models.TicketStatusConfig).all()}
    cfg = cfgs.get(estado)
    if cfgs:
        if not cfg or not cfg.activo:
            raise HTTPException(status_code=400, detail="Estado inválido o desactivado")
    elif estado not in VALID_ESTADOS:
        raise HTTPException(status_code=400, detail="Estado inválido")
    return cfg


def es_final(db: Session, estado: str) -> bool:
    cfg = db.query(models.TicketStatusConfig).filter_by(valor=estado).first()
    return cfg.es_final if cfg else estado in (models.TicketStatus.CERRADO, models.TicketStatus.CANCELADO)


def finales(db: Session) -> set:
    """Los estados en los que el ticket ya terminó: los marcados como finales en
    Administración → Estados, más Cerrado y Cancelado."""
    marcados = {e.valor for e in db.query(models.TicketStatusConfig).filter_by(es_final=True).all()}
    return marcados | {models.TicketStatus.CERRADO.value, models.TicketStatus.CANCELADO.value}


def terminados(db: Session) -> set:
    """Los estados en los que el trabajo se hizo y el equipo ya no está para reparar: los
    finales menos Cancelado, más Enviado al cliente. Para la garantía de la reparación."""
    return (finales(db) - {models.TicketStatus.CANCELADO.value}) | {models.TicketStatus.ENVIADO.value}


def _no_dejar_colgado(db: Session, ticket: models.Ticket, estado: str, usuario: models.Usuario) -> None:
    """El ticket terminó o el equipo se fue: se pausan sus cronómetros, de cualquier técnico, y se
    desocupa el estante. Cancelado no lo desocupa: el equipo sigue en el taller hasta que lo retiren."""
    for r in db.query(models.TiempoTrabajo).filter_by(ticket_id=ticket.id, fin=None).all():
        horas.cerrar(db, r, utcnow())
        # TIEMPO_EDITADO: el historial no se lo muestra al cliente
        log_event(db, ticket.id, usuario.id, models.EventoHistorial.TIEMPO_EDITADO,
                  detalle=f"Cronómetro de {r.usuario.nombre} pausado: el ticket pasó a «{estado}»")
    if estado != models.TicketStatus.CANCELADO:
        ubicaciones.mover_ticket(db, ticket, None, usuario, motivo="salida", permitir_externa=True)


def cambiar(db: Session, ticket: models.Ticket, estado: str, usuario: models.Usuario, detalle: str = None,
            automatico: bool = False) -> bool:
    """Devuelve False si ya estaba en ese estado (no deja historial ni avisa). No hace commit.

    automatico: el cambio lo hace el sistema (envío al fabricante y su vuelta). Vale aunque el
    estado esté desactivado: en una base vieja puede haber quedado así, y el equipo volvió igual."""
    if automatico:
        cfg = db.query(models.TicketStatusConfig).filter_by(valor=estado).first()
    else:
        cfg = validar(db, estado)
    if ticket.estado == estado:
        return False
    estado_ant = ticket.estado
    if estado_ant == models.TicketStatus.SERVICIO_EXTERNO.value and \
            db.query(models.EnvioExterno).filter_by(ticket_id=ticket.id, estado="enviado").first():
        raise HTTPException(status_code=400, detail="El equipo está en el servicio técnico oficial: registrá primero la vuelta.")
    ticket.estado = estado
    ticket.fecha_actualizacion = utcnow()
    final = cfg.es_final if cfg else estado in (models.TicketStatus.CERRADO, models.TicketStatus.CANCELADO)
    # reabierto: deja de contar como cerrado (promedios, garantía)
    ticket.fecha_cierre = utcnow() if final else None
    if final or estado == models.TicketStatus.ENVIADO:
        _no_dejar_colgado(db, ticket, estado, usuario)
    ticket.deadline_sla = calculate_sla_deadline(estado, db)
    avisado = retiro_service.al_cambiar_estado(db, ticket) and bool(ticket.cliente)
    if avisado:
        m = retiro_service.mensaje(db, ticket)
        avisos.notificar(db, [ticket.cliente], models.TipoNotificacion.CAMBIO_ESTADO,
                         f"{m['titulo']}: {ticket.numero_rma}",
                         f"{m['texto']} {ajustes.politica_retiro(db)}", ticket_id=ticket.id)
    log_event(db, ticket.id, usuario.id, models.EventoHistorial.CAMBIO_ESTADO,
              detalle=detalle or f"Estado: {estado_ant} → {estado}",
              estado_ant=estado_ant, estado_nuevo=estado)
    notify_ticket_actors(
        db, ticket,
        tipo=models.TipoNotificacion.CAMBIO_ESTADO,
        titulo=f"Estado actualizado: {ticket.numero_rma}",
        mensaje=f"{usuario.nombre} cambió el estado a «{estado}»",
        origen_usuario_id=usuario.id,
        sin_cliente=avisado,     # ya tiene la suya: dos avisos del mismo hecho se contradecían
    )
    email.cliente_cambio_estado(db, ticket)   # se envía después del commit
    return True
