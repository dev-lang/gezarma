"""
frases_estado.py — Qué le dice cada estado al cliente: qué está pasando y si tiene que hacer algo.

«Tu equipo está Aprobado para RMA» no se entiende y parece un gasto aprobado. Van en el mail de
cambio de estado y en el seguimiento, bajo el estado de hoy. Son neutras y sin plazos; la de Cerrado
no dice que se reparó. Un estado que creó el taller, o al que le cambió el nombre, no tiene: se le
sigue diciendo la etiqueta.
"""
from sqlalchemy.orm import Session

from .. import models

_NADA = "Por ahora no tenés que hacer nada."
_TRAER = "Si todavía no trajiste el equipo, comunicate con el taller."
POR_RESPONDER = "Tenés un presupuesto por responder."

# estado: (qué pasa, qué hacer o None)
FRASES = {
    "Nuevo": ("Registramos tu pedido.", _TRAER),
    "En revisión": ("Estamos revisando tu pedido.", _NADA),
    "Aprobado para RMA": ("Aceptamos tu pedido de servicio. Esto no aprueba ningún gasto.", _TRAER),
    "Equipo recibido": ("Tu equipo ya está en el taller.", _NADA),
    "En diagnóstico": ("Estamos buscando la falla.", _NADA),
    "En reparación": ("Estamos trabajando en tu equipo.", _NADA),
    "Esperando repuestos": ("Necesitamos un repuesto y lo estamos esperando.", _NADA),
    "En servicio técnico oficial": ("Tu equipo está en el servicio técnico oficial.", _NADA),
    # Solo si el taller eligió otro estado para «listo para retirar»: si no, va el aviso de retiro
    "Reparado": ("Terminamos el trabajo con tu equipo.", "Te avisamos cuando puedas pasar a buscarlo."),
    "Enviado al cliente": ("Tu equipo ya salió del taller.", "Si no te llega, comunicate con el taller."),
    "Cerrado": ("Cerramos este ticket.", None),            # cómo comunicarse ya está al pie
    "Cancelado": ("Cerramos este ticket sin reparación.", "Si tu equipo está en el taller, comunicate para retirarlo."),
}


def frase(db: Session, t: models.Ticket) -> list | None:
    """[qué pasa, qué hacer] para el estado de hoy; None si no tiene (o si es el de retiro, que tiene su aviso)."""
    from . import estados, retiro
    cfg = db.query(models.TicketStatusConfig).filter_by(valor=t.estado).first()
    if t.estado not in FRASES or t.estado == retiro.estado_retiro(db) or (cfg and cfg.etiqueta != cfg.valor):
        return None
    que_pasa, que_hacer = FRASES[t.estado]
    if t.presupuesto and t.presupuesto.estado == models.PresupuestoEstado.ENVIADO.value and not estados.es_final(db, t.estado):
        que_hacer = POR_RESPONDER
    return [x for x in (que_pasa, que_hacer) if x]
