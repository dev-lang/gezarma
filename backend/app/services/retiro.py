"""
retiro.py — Equipos listos para retirar.

- Al pasar al estado configurado (Ajustes → Retiro, por defecto «Reparado») se
  registra desde cuándo está listo y se avisa al cliente con el plazo de guarda.
- La tarea periódica (la misma de los SLA) manda recordatorios cada N días, hasta un máximo, y uno
  final una semana antes de vencer; si al cliente no se le puede escribir, le avisa al taller que lo
  llame. Al vencer el plazo, avisa una vez al taller.
- Quien ya firmó la entrega no recibe más recordatorios, aunque falte cerrar el ticket.
- Deja de estar "para retirar" cuando cambia de estado (entregado, enviado…).
"""
import math
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import ajustes, models
from ..timeutils import utc_to_local, utcnow
from . import avisos, avisos_cliente


def estado_retiro(db: Session) -> str:
    return ajustes.get(db, "retiro_estado")


def sin_reparar(db: Session, t: models.Ticket) -> bool:
    """Listo para retirar con el presupuesto rechazado: se lo lleva como lo trajo."""
    return bool(t.estado == estado_retiro(db) and t.presupuesto
                and t.presupuesto.estado == models.PresupuestoEstado.RECHAZADO.value)


def mensaje(db: Session, t: models.Ticket) -> dict:
    """Qué se le dice al cliente cuando su equipo está para retirar. Lo usan los mails, las
    notificaciones, el seguimiento y las alertas: que nadie viaje creyendo que se lo repararon."""
    if sin_reparar(db, t):
        return {"sin_reparar": True, "titulo": "Para pasar a buscar, sin reparar",
                "texto": "Podés pasar a buscarlo; no se hizo la reparación."}
    return {"sin_reparar": False, "titulo": "Listo para retirar", "texto": f"Tu {t.producto} está listo."}


def firmado(t: models.Ticket) -> bool:
    """Ya firmó que se lo llevó y falta cerrar el ticket. Si el equipo volvió a entrar y quedó
    listo de nuevo, fecha_listo es posterior a la firma: no cuenta."""
    f = t.firma("entrega")
    return bool(f and f.fecha and t.fecha_listo and f.fecha >= t.fecha_listo)


def vence(db: Session, t: models.Ticket):
    if not t.fecha_listo:
        return None
    return t.fecha_listo + timedelta(days=ajustes.get(db, "retiro_dias_guarda"))


def al_cambiar_estado(db: Session, t: models.Ticket, ahora: datetime = None) -> bool:
    """Llamar después de cambiar t.estado. Devuelve True si quedó listo para retirar."""
    if t.estado != estado_retiro(db):
        return False
    ahora = ahora or utcnow()
    t.fecha_listo = t.retiro_ultimo_aviso = ahora
    t.retiro_recordatorios = 0
    t.retiro_vencido_avisado = False
    return True


def pendientes(db: Session) -> list:
    from sqlalchemy.orm import joinedload, selectinload
    return (db.query(models.Ticket).options(joinedload(models.Ticket.cliente), joinedload(models.Ticket.presupuesto),
                                             selectinload(models.Ticket.firmas))
            .filter(models.Ticket.estado == estado_retiro(db), models.Ticket.fecha_listo.isnot(None))
            .order_by(models.Ticket.fecha_listo.asc()).all())


def info(db: Session, t: models.Ticket, ahora: datetime = None) -> dict:
    ahora = ahora or utcnow()
    v = vence(db, t)
    return {"listo_desde": t.fecha_listo, "vence": v, "dias_esperando": (ahora - t.fecha_listo).days,
            # Días que quedan, redondeando para arriba: el día del aviso con 90 de plazo, "quedan 90"
            "dias_restantes": max(0, math.ceil((v - ahora).total_seconds() / 86400)) if v else None,
            "vencido": bool(v and ahora >= v),
            "sin_reparar": sin_reparar(db, t), "firmado": firmado(t),
            "recordatorios": t.retiro_recordatorios}


def _recordar(db: Session, t: models.Ticket, ahora: datetime, ultimo: bool = False) -> None:
    from . import email
    if t.cliente:
        dias, m = (ahora - t.fecha_listo).days, mensaje(db, t)
        if ultimo:
            texto = f"Último recordatorio: podés retirar tu {t.producto} hasta el {_dia(vence(db, t), '%d/%m/%Y')}."
            if m["sin_reparar"]:
                texto += " No se hizo la reparación."
        elif m["sin_reparar"]:
            texto = f"Tu {t.producto} te espera desde hace {dias} días. {m['texto']}"
        else:
            texto = f"Tu {t.producto} está listo para retirar desde hace {dias} días."
        avisos.notificar(db, [t.cliente], models.TipoNotificacion.CAMBIO_ESTADO, f"Tu equipo te espera: {t.numero_rma}",
                         texto, ticket_id=t.id)
    email.cliente_retiro(db, t, recordatorio=True, ultimo=ultimo)
    t.retiro_ultimo_aviso = ahora
    if t.cliente and not email.por_que_no(db, t.cliente, "email_cliente_retiro"):      # solo lo que le puede llegar
        t.retiro_recordatorios += 1


def _llamalo(db: Session, equipos: list) -> None:
    """Al cliente no se le puede escribir y se le vence el plazo: un aviso al taller por todos sus equipos."""
    t, dia = equipos[0], _dia(vence(db, equipos[0]), "%d/%m")
    cuales = " · ".join(f"{x.producto} ({x.numero_rma})" for x in equipos)
    telefono = f" Teléfono: {t.cliente.telefono}." if t.cliente.telefono else ""
    avisos.notificar(db, avisos.admins(db), models.TipoNotificacion.CAMBIO_ESTADO,
                     f"Llamalo antes del {dia}: {t.cliente.nombre}",
                     f"No le llega el mail y se le vence el plazo para retirar: {cuales}.{telefono}"
                     f"{avisos_cliente.ultimo_contacto(db, t)}", ticket_id=t.id)


def _dia(fecha: datetime, formato: str) -> str:
    return utc_to_local(fecha).strftime(formato)


ULTIMOS = timedelta(days=7)        # en la última semana del plazo sale solo el recordatorio final


def revisar(db: Session, ahora: datetime = None) -> int:
    """Recordatorios al cliente y aviso de plazo vencido. Devuelve cuántos avisos mandó.

    Los comunes tienen tope por cantidad y por fecha: a quien no se le puede mandar el mail la cuenta
    no le sube. En la última semana sale solo el final, si no hubo otro en esos días; o el «llamalo»
    al taller, que no depende de que los recordatorios estén prendidos."""
    ahora = ahora or utcnow()
    cada, maximo = timedelta(days=ajustes.get(db, "retiro_recordatorio_dias")), ajustes.get(db, "retiro_recordatorio_max")
    from . import email
    n, llamar = 0, {}
    for t in pendientes(db):
        if firmado(t):       # ya se lo llevó: ni «tu equipo te espera» ni «sin retirar»
            continue
        v, anterior = vence(db, t), t.retiro_ultimo_aviso or t.fecha_listo
        if ahora >= v:
            if not t.retiro_vencido_avisado:
                avisos.notificar(db, avisos.admins(db), models.TipoNotificacion.CAMBIO_ESTADO,
                                 f"Sin retirar: {t.numero_rma}",
                                 f"{t.producto} de {t.cliente.nombre if t.cliente else 'cliente'} lleva "
                                 f"{(ahora - t.fecha_listo).days} días listo y venció el plazo de guarda.",
                                 ticket_id=t.id)
                t.retiro_vencido_avisado = True
                n += 1
        elif ahora >= v - ULTIMOS:
            if anterior >= v - ULTIMOS or ahora - anterior < timedelta(days=1):
                continue
            if t.cliente and t.cliente.rol == models.UserRole.CLIENTE and email.por_que_no(db, t.cliente, "email_cliente_retiro"):
                llamar.setdefault(t.usuario_id, []).append(t)
                t.retiro_ultimo_aviso = ahora
            elif cada:
                _recordar(db, t, ahora, ultimo=True)
                n += 1
        elif (cada and ahora - anterior >= cada and t.retiro_recordatorios < maximo
              and ahora < t.fecha_listo + (maximo + 1) * cada):
            _recordar(db, t, ahora)
            n += 1
    for equipos in llamar.values():
        _llamalo(db, equipos)
        n += 1
    db.commit()
    return n
