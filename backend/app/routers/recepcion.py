"""
recepcion.py — Ingreso en mostrador y recepción del equipo.

- Búsqueda de clientes y alta de cliente + ticket en un solo paso (el ticket
  queda a nombre del cliente, aunque lo cargue el taller).
- Checklist de ingreso (accesorios, estado físico, si enciende, si tiene bloqueo).
- Firmas del cliente en pantalla, al ingreso y a la entrega.
- Búsqueda exacta por N° de RMA (para el lector de código de barras).
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import auth, database, models, schemas
from ..services import estados, recepcion, series, telefonos, ubicaciones
from ..services.ticket_service import log_event, process_ticket_creation
from ..timeutils import es_de_hoy

router = APIRouter(tags=["recepcion"])

TALLER = auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])


class ClienteNuevo(BaseModel):
    nombre:       schemas.Nombre
    telefono:     str = ""
    email:        schemas.Email = ""
    tipo_cliente: str = "persona"
    otra_persona: bool = False             # el teléfono ya es de otro cliente, y es otra persona


class FirmaIn(BaseModel):
    imagen:     str                # data:image/png;base64,...
    aclaracion: str = ""


class IngresoIn(BaseModel):
    cliente_id:    Optional[int] = None
    cliente_nuevo: Optional[ClienteNuevo] = None
    ticket:        schemas.TicketAlta
    sin_serie:     bool = False            # no tiene o no se lee: se le pone un código propio
    checklist:     schemas.ChecklistIngreso = schemas.ChecklistIngreso()
    firma:         Optional[FirmaIn] = None


def _fichas(db: Session, clientes: list) -> list:
    """`confirmar`: tiene clave, así que la cuenta la pudo crear cualquiera por internet con el nombre de
    otro, y todavía no se le terminó ninguna reparación."""
    T = models.Ticket
    con_clave = [u.id for u in clientes if u.password_hash]
    conocidos = {i for (i,) in db.query(T.usuario_id).filter(
        T.usuario_id.in_(con_clave), T.estado.in_(estados.terminados(db))).distinct()} if con_clave else set()
    return [{"id": u.id, "nombre": u.nombre, "email": u.email, "telefono": u.telefono,
             "tipo_cliente": u.tipo_cliente, "username": u.username, "tiene_clave": bool(u.password_hash),
             "activo": u.activo, "confirmar": bool(u.password_hash) and u.id not in conocidos} for u in clientes]


@router.get("/mostrador/clientes")
def buscar_clientes(q: str = Query("", max_length=100), db: Session = Depends(database.get_db),
                    _: models.Usuario = Depends(TALLER)):
    """Clientes por nombre, email, teléfono o usuario (máx. 10)."""
    q = q.strip()
    if len(q) < 2:
        return []
    like = f"%{q.lower()}%"
    condiciones = [func.lower(models.Usuario.nombre).like(like),
                   func.lower(models.Usuario.email).like(like),
                   func.lower(models.Usuario.username).like(like),
                   models.Usuario.telefono.like(f"%{q}%")]
    por_telefono = telefonos.contiene(models.Usuario.telefono, q)
    if por_telefono is not None:
        condiciones.append(por_telefono)
    clientes = (db.query(models.Usuario)
                .filter(models.Usuario.rol == models.UserRole.CLIENTE, models.Usuario.activo.is_(True),
                        or_(*condiciones))
                .order_by(models.Usuario.nombre).limit(10).all())
    return _fichas(db, clientes)


@router.get("/mostrador/clientes/{cliente_id}")
def ficha_de_cliente(cliente_id: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(TALLER)):
    """Lo mismo que da la búsqueda, de uno solo: para el que se elige desde el aviso de teléfono repetido."""
    u = db.query(models.Usuario).filter_by(id=cliente_id, rol=models.UserRole.CLIENTE.value).first()
    if not u:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return _fichas(db, [u])[0]


@router.post("/mostrador/ingreso", response_model=schemas.Ticket)
def ingreso(data: IngresoIn, request: Request, db: Session = Depends(database.get_db),
            current_user: models.Usuario = Depends(TALLER)):
    """Alta del ticket a nombre del cliente (existente o nuevo, sin clave), con
    checklist y, si el cliente firmó, su firma de conformidad."""
    if (data.cliente_id is None) == (data.cliente_nuevo is None):
        raise HTTPException(status_code=400, detail="Elegí un cliente de la lista o cargá uno nuevo.")
    if data.sin_serie:
        data.ticket.numero_serie = series.generar(db)
    recepcion.validar_equipo(data.ticket)   # antes de crear nada
    # La firma se valida antes de crear nada: si es inválida no queda un ticket a medias
    firma = recepcion.procesar_firma(data.firma.imagen) if data.firma else None

    if data.cliente_id is not None:
        cliente = db.query(models.Usuario).filter_by(id=data.cliente_id).first()
        if not cliente or cliente.rol != models.UserRole.CLIENTE:
            raise HTTPException(status_code=404, detail="Cliente no encontrado")
        if not cliente.activo:
            raise HTTPException(status_code=400, detail="La cuenta de ese cliente está deshabilitada.")
    else:
        n = data.cliente_nuevo
        cliente = recepcion.crear_cliente(db, n.nombre, n.telefono, n.email, n.tipo_cliente, n.otra_persona)

    ip = request.client.host if request.client else None
    ticket = process_ticket_creation(db, data.ticket, current_user, ip_address=ip, cliente=cliente,
                                     checklist=data.checklist.model_dump())
    if firma:
        recepcion.guardar_firma(db, ticket, "ingreso", *firma, data.firma.aclaracion, current_user)
        log_event(db, ticket.id, current_user.id, models.EventoHistorial.FIRMA_REGISTRADA,
                  detalle="El cliente firmó la conformidad del ingreso")
        db.commit()
        db.refresh(ticket)
    return schemas.Ticket.for_viewer(ticket, current_user)


@router.get("/mostrador/serie")
def tickets_de_la_serie(numero: str = Query(..., min_length=1, max_length=60), db: Session = Depends(database.get_db),
                        _: models.Usuario = Depends(TALLER)):
    """Tickets con ese N° de serie (sin distinguir mayúsculas ni espacios): primero los abiertos
    y, dentro de cada grupo, del más nuevo al más viejo. Para avisar en el mostrador si el
    equipo ya está en el taller, y para el lector de códigos. «S/N» no es una serie: no encuentra nada."""
    if series.es_comodin(numero):
        return []
    serie = numero.strip().upper()
    finales = estados.finales(db)
    T = models.Ticket
    filas = (db.query(T).filter(func.upper(func.trim(T.numero_serie)) == serie)
             .order_by(T.estado.in_(finales), T.fecha_creacion.desc()).limit(5).all())
    from ..timeutils import iso_utc
    return [{"id": t.id, "numero_rma": t.numero_rma, "estado": t.estado, "abierto": t.estado not in finales,
             "producto": t.producto, "cliente": t.cliente.nombre if t.cliente else None,
             "fecha": iso_utc(t.fecha_creacion)} for t in filas]


def _ticket(db: Session, ticket_id: int) -> models.Ticket:
    t = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")
    return t


@router.put("/tickets/{ticket_id}/checklist", response_model=schemas.Ticket)
def editar_checklist(ticket_id: int, checklist: schemas.ChecklistIngreso, db: Session = Depends(database.get_db),
                     current_user: models.Usuario = Depends(TALLER)):
    t = _ticket(db, ticket_id)
    t.checklist_ingreso = checklist.model_dump()
    log_event(db, t.id, current_user.id, models.EventoHistorial.CHECKLIST_INGRESO,
              detalle="Checklist de ingreso actualizado")
    db.commit()
    db.refresh(t)
    return schemas.Ticket.for_viewer(t, current_user)


class TelefonoIn(BaseModel):
    telefono:     str = ""
    otra_persona: bool = False


@router.put("/tickets/{ticket_id}/cliente/telefono")
def corregir_telefono(ticket_id: int, data: TelefonoIn, db: Session = Depends(database.get_db),
                      current_user: models.Usuario = Depends(TALLER)):
    """El teléfono del cliente del ticket, y nada más: lo corrige también un técnico, que es quien
    se entera de que está mal. En el historial queda quién lo cambió, sin los números."""
    cliente = _ticket(db, ticket_id).cliente
    if not cliente or cliente.rol != models.UserRole.CLIENTE:
        raise HTTPException(status_code=403, detail="Desde el ticket solo se corrige el teléfono de un cliente.")
    telefono = telefonos.para_guardar(db, data.telefono, cliente, otra_persona=data.otra_persona)
    if telefono != cliente.telefono:
        recepcion.exigir_contacto(cliente, telefono, cliente.email)
        cliente.telefono = telefono
        log_event(db, ticket_id, current_user.id, models.EventoHistorial.TELEFONO_CORREGIDO, detalle="Teléfono del cliente corregido")
        db.commit()
    return {"telefono": cliente.telefono}


@router.put("/tickets/{ticket_id}/firmas/{momento}", response_model=schemas.Ticket)
def firmar(ticket_id: int, momento: Literal["ingreso", "entrega"], data: FirmaIn,
           db: Session = Depends(database.get_db), current_user: models.Usuario = Depends(TALLER)):
    """Registra (o reemplaza) la firma del cliente. La firma se hace en el equipo
    del mostrador, con la sesión del taller."""
    t = _ticket(db, ticket_id)
    firma = t.firma(momento)
    habia = firma is not None
    # Antes de guardar: guardar_firma le pone la fecha de ahora
    if habia and current_user.rol != models.UserRole.ADMINISTRADOR and t.estado in estados.finales(db) and not es_de_hoy(firma.fecha):
        raise HTTPException(status_code=403, detail="El ticket ya terminó y esa firma es de otro día: solo la reemplaza un administrador.")
    png = recepcion.procesar_firma(data.imagen)
    recepcion.guardar_firma(db, t, momento, *png, data.aclaracion, current_user)
    log_event(db, t.id, current_user.id, models.EventoHistorial.FIRMA_REGISTRADA,
              detalle=("Firma de " + ("ingreso" if momento == "ingreso" else "entrega")
                       + (" reemplazada" if habia else " registrada")))
    if momento == "entrega" and t.estado in estados.finales(db):
        # Un cancelado que se retira: recién ahora deja libre el estante
        ubicaciones.mover_ticket(db, t, None, current_user, motivo="salida", permitir_externa=True)
    db.commit()
    db.refresh(t)
    return schemas.Ticket.for_viewer(t, current_user)


@router.get("/tickets/{ticket_id}/firmas/{momento}/imagen")
def imagen_firma(ticket_id: int, momento: Literal["ingreso", "entrega"], db: Session = Depends(database.get_db),
                 current_user: models.Usuario = Depends(auth.get_current_user)):
    t = _ticket(db, ticket_id)
    if current_user.rol == models.UserRole.CLIENTE and t.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Acceso denegado")
    f = t.firma(momento)
    if not f:
        raise HTTPException(status_code=404, detail="Sin firma")
    return Response(content=f.imagen, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/tickets/rma/{rma}", response_model=schemas.Ticket)
def por_rma(rma: str, db: Session = Depends(database.get_db),
            current_user: models.Usuario = Depends(auth.get_current_user)):
    """Ticket por N° de RMA exacto (sin distinguir mayúsculas). Lo usa el lector de
    código de barras: escanear la etiqueta abre el ticket directo."""
    t = (db.query(models.Ticket)
         .filter(func.upper(models.Ticket.numero_rma) == rma.strip().upper()).first())
    if not t or (current_user.rol == models.UserRole.CLIENTE and t.usuario_id != current_user.id):
        raise HTTPException(status_code=404, detail="No hay un ticket con ese N° de RMA")
    return schemas.Ticket.for_viewer(t, current_user)
