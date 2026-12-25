"""
public.py — Endpoints públicos (sin login).

GET /public/seguimiento?rma=...&serie=...
    Estado de una reparación. El N° de RMA y el N° de serie juntos funcionan
    como credencial: el cliente los tiene en su orden de ingreso (y en el QR).
    Devuelve solo lo necesario para seguir el equipo: nada de nombres,
    comentarios, diagnóstico ni montos.
"""
import threading
import time
from collections import deque

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import ajustes, database, models
from ..services import series
from ..timeutils import iso_utc

router = APIRouter(prefix="/public", tags=["público"])

# ── Límite de consultas fallidas por IP (en memoria, por proceso) ────────────
MAX_FALLOS = 10
VENTANA_SEG = 10 * 60
LIMPIEZA_SEG = 60          # cada cuánto se sacan, como mucho, las IPs ya vencidas
_fallos = {}               # ip → deque con el momento de cada fallo (solo IPs con fallos vigentes)
_proxima_limpieza = 0.0
_lock = threading.Lock()


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


def _limpiar_vencidas(ahora: float) -> None:
    """Saca las IPs cuyo último fallo ya venció. Se llama con el _lock tomado."""
    global _proxima_limpieza
    if ahora < _proxima_limpieza:
        return
    _proxima_limpieza = ahora + LIMPIEZA_SEG
    for ip in [ip for ip, q in _fallos.items() if ahora - q[-1] > VENTANA_SEG]:
        del _fallos[ip]


def _bloqueada(ip: str) -> bool:
    with _lock:
        ahora = time.monotonic()
        _limpiar_vencidas(ahora)
        q = _fallos.get(ip)
        if q is None:
            return False
        while q and ahora - q[0] > VENTANA_SEG:
            q.popleft()
        if not q:
            del _fallos[ip]
        return len(q) >= MAX_FALLOS


def _registrar_fallo(ip: str) -> None:
    with _lock:
        _fallos.setdefault(ip, deque()).append(time.monotonic())


def reiniciar_limites() -> None:   # para tests
    global _proxima_limpieza
    with _lock:
        _fallos.clear()
        _proxima_limpieza = 0.0


NO_ENCONTRADO = "No encontramos una reparación con ese N° de RMA y N° de serie. Revisá los datos de tu orden de ingreso."


def _retiro(db: Session, ticket: models.Ticket):
    from ..services import retiro
    if ticket.estado != retiro.estado_retiro(db) or not ticket.fecha_listo:
        return None
    i = retiro.info(db, ticket)
    return {"listo_desde": iso_utc(i["listo_desde"]), "vence": iso_utc(i["vence"]),
            "vencido": i["vencido"], "sin_reparar": i["sin_reparar"],
            "politica": ajustes.politica_con_fecha(db)}


def _encuesta(db: Session, ticket: models.Ticket):
    from ..services import encuestas
    if not encuestas.visible(db, ticket):
        return None
    return {"respondida": ticket.encuesta is not None,
            "puntaje": ticket.encuesta.puntaje if ticket.encuesta else None}


def _serie_anterior(db: Session, ticket: models.Ticket, pedida: str) -> bool:
    """¿Fue la serie de este ticket? El papel que tiene el cliente es de antes de corregirla o de que el
    fabricante cambiara el equipo. Una que no era una serie («S/N») no sirve de credencial."""
    H = models.HistorialEstado
    return not series.es_comodin(pedida) and db.query(H.id).filter(
        H.ticket_id == ticket.id, H.campo == "numero_serie", func.upper(func.trim(H.valor_anterior)) == pedida).first() is not None


def _ticket_publico(db: Session, request: Request, rma: str, serie: str) -> models.Ticket:
    """El ticket de ese RMA + serie, con el mismo límite de intentos fallidos."""
    if not ajustes.get(db, "seguimiento_publico"):
        raise HTTPException(404, "El seguimiento público no está habilitado.")
    ip = _ip(request)
    if _bloqueada(ip):
        raise HTTPException(429, "Demasiados intentos. Probá de nuevo en unos minutos.")
    ticket = (db.query(models.Ticket)
              .filter(func.upper(models.Ticket.numero_rma) == rma.strip().upper())
              .first())
    # RMA + serie es la credencial: sin serie (de cualquiera de los dos lados) no hay nada que comparar
    pedida, guardada = serie.strip().upper(), ((ticket.numero_serie if ticket else None) or "").strip().upper()
    if not pedida or not guardada or (pedida != guardada and not _serie_anterior(db, ticket, pedida)):
        _registrar_fallo(ip)
        raise HTTPException(404, NO_ENCONTRADO)
    return ticket


class EncuestaPublica(BaseModel):
    rma:        str = Field(..., min_length=3, max_length=40)
    serie:      str = Field(..., min_length=1, max_length=80)
    puntaje:    int
    comentario: str = Field("", max_length=1000)


@router.post("/encuesta")
def encuesta(data: EncuestaPublica, request: Request, db: Session = Depends(database.get_db)):
    """Calificación desde el seguimiento público (sirve para clientes sin clave)."""
    from ..services import encuestas
    ticket = _ticket_publico(db, request, data.rma, data.serie)
    encuestas.responder(db, ticket, data.puntaje, data.comentario, "seguimiento")
    db.commit()
    return {"ok": True}


@router.get("/seguimiento")
def seguimiento(
    request: Request,
    rma: str = Query(..., min_length=3, max_length=40),
    serie: str = Query(..., min_length=1, max_length=80),
    db: Session = Depends(database.get_db),
):
    ticket = _ticket_publico(db, request, rma, serie)
    estados = {e.valor: e for e in db.query(models.TicketStatusConfig).all()}

    def estado_info(valor):
        cfg = estados.get(valor)
        return {"valor": valor, "etiqueta": cfg.etiqueta if cfg else valor,
                "color": cfg.color if cfg else "#6b7280", "final": bool(cfg and cfg.es_final)}

    historial = (db.query(models.HistorialEstado)
                 .filter(models.HistorialEstado.ticket_id == ticket.id,
                         models.HistorialEstado.estado_nuevo.isnot(None))
                 .order_by(models.HistorialEstado.fecha.asc()).all())
    linea = []
    for h in historial:
        if not linea or linea[-1]["estado"]["valor"] != h.estado_nuevo:
            linea.append({"estado": estado_info(h.estado_nuevo), "fecha": iso_utc(h.fecha)})

    from ..services import estados as estados_service
    from ..services import frases_estado, presupuestos, retiro
    estado, retiro_info = {**estado_info(ticket.estado), "frase": frases_estado.frase(db, ticket)}, _retiro(db, ticket)
    if retiro.sin_reparar(db, ticket):
        # Rechazó el presupuesto: «Reparado» acá sería mentira. Solo cambia lo que lee el cliente.
        estado["etiqueta"] = "Listo para retirar"
        if linea and linea[-1]["estado"]["valor"] == ticket.estado:
            linea[-1]["estado"]["etiqueta"] = "Listo para retirar"

    pres = ticket.presupuesto
    return {
        "numero_rma": ticket.numero_rma,
        "producto": ticket.producto,
        "estado": estado,
        "en_garantia": bool(ticket.en_garantia),
        "fecha_ingreso": iso_utc(ticket.fecha_creacion) if ticket.fecha_creacion else None,
        "ultima_actualizacion": iso_utc(ticket.fecha_actualizacion) if ticket.fecha_actualizacion else None,
        "envio": ({"empresa": ticket.empresa_transporte, "tracking": ticket.tracking_number,
                   "fecha": iso_utc(ticket.fecha_envio) if ticket.fecha_envio else None}
                  if ticket.tracking_number or ticket.empresa_transporte else None),
        # Solo si hay algo que el cliente tenga que hacer; sin montos
        "presupuesto_pendiente": bool(pres and pres.estado == models.PresupuestoEstado.ENVIADO
                                      and ticket.estado not in estados_service.finales(db)),
        # Si la cargó el taller, es como el cliente se entera a tiempo de algo que no dijo. Sin monto ni nombre
        "presupuesto_respuesta": presupuestos.respuesta(pres),
        "retiro": retiro_info,
        "encuesta": _encuesta(db, ticket),
        "historial": linea,
        "empresa": ajustes.get(db, "empresa_nombre"),
        "contacto": [l.strip() for l in (ajustes.get(db, "empresa_datos") or "").splitlines() if l.strip()],
    }
