"""
avisos_cliente.py — Si al cliente le llegó el aviso y, si no, quién lo llamó.

Es el evento interno «aviso_cliente» del historial: `campo` dice de qué se le avisa (retiro o
presupuesto) y `valor_nuevo`, qué pasó. No lleva `estado_nuevo`: el seguimiento público muestra todo
lo que lo tenga.

- Por cada mail, uno solo: nace «en cola», por si el sistema se cierra, y el hilo que lo manda le
  pone el resultado. «Enviado» es que el servidor de mail lo tomó, no que el cliente lo leyó.
- Si no tiene mail o está deshabilitado, uno por envío (no en cada recordatorio). Con los mails
  apagados en Ajustes, ninguno: eso no es de este cliente.
- «Ya le avisé»: lo que anota el taller, con el canal.
"""
import logging
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from .. import database, models
from ..timeutils import iso_utc, utc_to_local

log = logging.getLogger("uvicorn.error")

RETIRO, PRESUPUESTO = "retiro", "presupuesto"
# El mail que sale por cada cosa: con el de retiro apagado va el común de cambio de estado
MAILS = {RETIRO: ("email_cliente_retiro", "email_cliente_estado"), PRESUPUESTO: ("email_cliente_presupuesto",)}
CANALES = {"telefono": "Avisó al cliente por teléfono", "whatsapp": "Avisó al cliente por WhatsApp",
           "en_persona": "Avisó al cliente en persona", "no_atiende": "Llamó al cliente y no atendió"}
_NOMBRE = {(RETIRO, False): "Aviso de retiro", (RETIRO, True): "Recordatorio de retiro",
           (PRESUPUESTO, False): "Presupuesto", (PRESUPUESTO, True): "Recordatorio del presupuesto"}
_COLA = ": en cola"
TIPO = models.EventoHistorial.AVISO_CLIENTE


def _anotar(db: Session, t: models.Ticket, de_que: str, que_paso: str, detalle: str, usuario_id: int = None):
    from .ticket_service import log_event
    return log_event(db, t.id, usuario_id, TIPO, campo=de_que, val_nuevo=que_paso, detalle=detalle)


def en_cola(db: Session, t: models.Ticket, de_que: str, recordatorio: bool = False) -> int | None:
    """Anota el mail que se está por mandar y devuelve el id del evento; None si no hay a quién."""
    nombre, u = _NOMBRE[de_que, recordatorio], t.cliente
    if u.activo and u.email:
        evento = _anotar(db, t, de_que, "en_cola", f"{nombre} por mail{_COLA}")
        db.flush()
        return evento.id
    if not recordatorio:
        if u.activo:
            _anotar(db, t, de_que, "sin_mail", f"{nombre}: no salió, el cliente no tiene mail")
        else:
            _anotar(db, t, de_que, "deshabilitado", f"{nombre}: no salió, el cliente tiene la cuenta deshabilitada")
    return None


def resultado(evento_id: int, salio: bool, falla: str = None) -> None:
    """Lo llama el hilo del mail, con su propia sesión. Si no hizo falta mandarlo (contestó justo antes), no queda nada."""
    try:
        with database.SessionLocal() as db:
            evento = db.get(models.HistorialEstado, evento_id)
            if evento is None:
                return
            if falla:
                evento.valor_nuevo, evento.detalle = "fallo", evento.detalle.replace(_COLA, f": falló ({falla})")
            elif salio:
                evento.valor_nuevo, evento.detalle = "enviado", evento.detalle.replace(_COLA, ": enviado")
            else:
                db.delete(evento)
            db.commit()
    except Exception:       # el mail ya salió (o no): que no se pueda anotar no rompe nada
        log.warning("No se pudo anotar el resultado de un mail", exc_info=True)


# ── «Avisale vos» y «Ya le avisé» ────────────────────────────────────────────
def pendiente(db: Session, t: models.Ticket) -> tuple[str, datetime] | None:
    """(de qué hay que avisarle, desde cuándo), o None."""
    from . import estados, retiro
    if t.estado == retiro.estado_retiro(db) and t.fecha_listo:
        return None if retiro.firmado(t) else (RETIRO, t.fecha_listo)
    p = t.presupuesto
    if p and p.estado == models.PresupuestoEstado.ENVIADO.value and not estados.es_final(db, t.estado):
        return PRESUPUESTO, p.fecha_actualizacion
    return None


def _contactos(db: Session, de_que: str, desde: dict) -> dict:
    H = models.HistorialEstado
    filas = (db.query(H).options(joinedload(H.usuario))
             .filter(H.tipo_evento == TIPO.value, H.campo == de_que, H.valor_nuevo.in_(CANALES), H.ticket_id.in_(desde))
             .order_by(H.id)) if desde else []
    return {h.ticket_id: h for h in filas if h.fecha >= desde[h.ticket_id]}


def contactos(db: Session, de_que: str, desde: dict) -> dict:
    """{ticket: último «Ya le avisé»} de esos tickets, posterior a `desde[ticket]` (cuándo quedó listo o
    se envió el presupuesto): uno anterior era por otra cosa."""
    return {tid: {"canal": h.valor_nuevo, "usuario": h.usuario.nombre if h.usuario else None, "fecha": iso_utc(h.fecha)}
            for tid, h in _contactos(db, de_que, desde).items()}


def anotar_contacto(db: Session, t: models.Ticket, usuario: models.Usuario, canal: str) -> None:
    toca = pendiente(db, t)
    if not toca:
        raise HTTPException(400, "No hay nada que avisarle al cliente: no está listo para retirar ni tiene un presupuesto sin responder.")
    _anotar(db, t, toca[0], canal, f"{CANALES[canal]}: {'equipo para retirar' if toca[0] == RETIRO else 'presupuesto'}", usuario.id)


def ultimo_contacto(db: Session, t: models.Ticket) -> str:
    """« El 12/12 se lo llamó y no atendió.», para el aviso al taller; "" si nadie anotó nada."""
    toca = pendiente(db, t)
    h = toca and _contactos(db, toca[0], {t.id: toca[1]}).get(t.id)
    if not h:
        return ""
    dia = utc_to_local(h.fecha).strftime("%d/%m")
    return f" El {dia} se lo llamó y no atendió." if h.valor_nuevo == "no_atiende" else f" El {dia} ya se le avisó."


def ficha(db: Session, t: models.Ticket) -> dict:
    """Para el ticket: de qué hay que avisarle, por qué no le llega el mail (None = le llega) y quién lo contactó."""
    from . import email, retiro
    toca, u = pendiente(db, t), t.cliente
    es_cliente = u is not None and u.rol == models.UserRole.CLIENTE
    return {"de_que": toca[0] if toca else None,
            "motivo": email.por_que_no(db, u, *MAILS[toca[0]]) if toca and es_cliente else None,
            "cliente": u.nombre if u else None, "telefono": u.telefono if u else None,
            "numero_rma": t.numero_rma, "producto": t.producto, "sin_reparar": retiro.sin_reparar(db, t),
            "avisado": contactos(db, toca[0], {t.id: toca[1]}).get(t.id) if toca else None}
