"""
whatsapp.py — El mensaje para el cliente que abre el botón de WhatsApp (lo manda la persona).

Se arma acá y no en la pantalla para que salga en el idioma del cliente y no en el de quien atiende,
con los mismos datos que el mail: hasta cuándo, el total que va a pagar y el link si le va a abrir.
"""
from sqlalchemy.orm import Session

from .. import ajustes, idiomas, models
from ..timeutils import utc_to_local, utcnow


def mensaje(db: Session, t: models.Ticket, de_que: str = None) -> str:
    """Según cómo esté el ticket: listo para retirar, presupuesto sin responder o un saludo. En una lista,
    `de_que` ya se sabe y ahorra las consultas."""
    from . import avisos_cliente, documentos, importes, retiro
    from .ticket_service import serie_para_mostrar
    idioma, serie = idiomas.de_usuario(db, t.cliente), serie_para_mostrar(t)
    de_que = de_que or (avisos_cliente.pendiente(db, t) or [None])[0]
    equipo = " · ".join(x for x in (t.producto, f"N° de serie: {serie}" if serie else "", t.numero_rma) if x)
    lineas = [f"Hola {t.cliente.nombre if t.cliente else ''}, te escribimos de {ajustes.get(db, 'empresa_nombre') or 'GEZARMA'}."]
    if de_que == avisos_cliente.RETIRO:
        sin_reparar = retiro.sin_reparar(db, t)
        lineas += ["Ya podés pasar a buscar tu equipo; no se hizo la reparación:" if sin_reparar else "Tu equipo ya está listo para retirar:", equipo]
        vence = retiro.vence(db, t)
        dia = utc_to_local(vence).strftime("%d/%m")
        lineas.append(f"El plazo era hasta el {dia}." if utcnow() >= vence else f"Podés retirarlo hasta el {dia}.")
    elif de_que:
        lineas += ["Ya está el presupuesto de tu equipo y esperamos tu respuesta para seguir:", equipo,
                   f"Total: {documentos._pesos(importes.del_presupuesto(db, t.presupuesto).final)}"]
    else:
        lineas += ["Es por tu equipo:", equipo]
    link = documentos.link_seguimiento(db, ajustes.direccion_clientes(db), t)
    if link:
        lineas.append(f"Seguilo acá: {link}")
    return "\n".join(idiomas.tr(x, idioma) for x in lineas)
