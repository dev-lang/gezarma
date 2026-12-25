"""
budget.py — Presupuesto management for tickets.
  /budget/tickets/{ticket_id}/presupuesto   — CRUD for a ticket's budget
  /budget/tickets/{ticket_id}/presupuesto/estado — state transitions
  /budget/plantillas                         — admin budget item templates
  /budget/stats/financiero                   — financial statistics
"""
from fastapi import Query, APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Literal

from .. import database, models, schemas, auth
from ..services.ticket_service import log_event, notify_ticket_actors
from ..services import documentos, email, estados, importes, presupuestos
from ..timeutils import utcnow

router = APIRouter(prefix="/budget", tags=["budget"])

# ── Helpers ───────────────────────────────────────────────────────────────────

def _presupuesto_out(db: Session, p: models.Presupuesto, user: models.Usuario) -> schemas.PresupuestoOut:
    """Serialize a budget. Clients never receive internal cost, profit or version history."""
    interno = user.rol != models.UserRole.CLIENTE
    total = importes.del_presupuesto(db, p)
    items_out = [
        schemas.PresupuestoItemOut(
            id=i.id,
            descripcion=i.descripcion,
            cantidad=i.cantidad,
            costo_interno=i.costo_interno if interno else None,
            precio_cliente=i.precio_cliente,
            costo_total=i.cantidad * i.costo_interno if interno else None,
            precio_total=i.cantidad * i.precio_cliente,
            repuesto_id=i.repuesto_id,
            repuesto_codigo=(i.repuesto.codigo if i.repuesto else None) if interno else None,
            stock_disponible=(i.repuesto.stock if i.repuesto else None) if interno else None,
        )
        for i in p.items
    ]
    versiones_out = [
        schemas.PresupuestoVersionOut(
            id=v.id,
            version=v.version,
            estado=v.estado,
            notas=v.notas,
            items_snapshot=v.items_snapshot,
            usuario_nombre=v.usuario.nombre if v.usuario else None,
            fecha=v.fecha,
        )
        for v in p.versiones
    ] if interno else []
    return schemas.PresupuestoOut(
        id=p.id,
        ticket_id=p.ticket_id,
        estado=p.estado,
        version=p.version,
        notas=p.notas,
        items=items_out,
        costo_total=p.costo_total if interno else None,
        precio_total=p.precio_total,
        iva=total.iva,
        alicuota_iva=total.alicuota,
        total_final=total.final,
        va_sin_iva=importes.va_sin_iva(db) if interno else None,
        ganancia=p.ganancia if interno else None,
        versiones=versiones_out,
        creador_nombre=p.creador.nombre if p.creador else None,
        fecha_creacion=p.fecha_creacion,
        fecha_actualizacion=p.fecha_actualizacion,
    )

VALID_ESTADOS = {e.value for e in models.PresupuestoEstado}

# Valid state transitions
TRANSITIONS = {
    models.PresupuestoEstado.BORRADOR:  [models.PresupuestoEstado.ENVIADO],
    models.PresupuestoEstado.ENVIADO:   [models.PresupuestoEstado.APROBADO, models.PresupuestoEstado.RECHAZADO, models.PresupuestoEstado.BORRADOR],
    models.PresupuestoEstado.APROBADO:  [],
    models.PresupuestoEstado.RECHAZADO: [models.PresupuestoEstado.BORRADOR],
}

CANCELADO = "El ticket está cancelado: hay que reabrirlo antes de enviar o responder el presupuesto"
SIN_ITEMS = "El presupuesto no tiene ítems: agregá al menos uno antes de enviarlo"


def _avisar(db: Session, ticket: models.Ticket, user: models.Usuario, nuevo: str) -> None:
    estado_labels = {
        "enviado":   "enviado al cliente para aprobación",
        "aprobado":  "aprobado ✓",
        "rechazado": "rechazado",
        "borrador":  "devuelto a borrador",
    }
    notify_ticket_actors(
        db, ticket,
        tipo=models.TipoNotificacion.PRESUPUESTO,
        titulo=f"Presupuesto {estado_labels.get(nuevo, nuevo)}: {ticket.numero_rma}",
        mensaje=f"{user.nombre} cambió el presupuesto a «{nuevo}»",
        origen_usuario_id=user.id,
    )


# ── Ticket Presupuesto CRUD ───────────────────────────────────────────────────

@router.get("/tickets/{ticket_id}/presupuesto", response_model=schemas.PresupuestoOut)
def get_presupuesto(
    ticket_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user),
):
    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket:
        raise HTTPException(404, "Ticket no encontrado")

    # Clients can only see their own tickets
    if current_user.rol == models.UserRole.CLIENTE and ticket.usuario_id != current_user.id:
        raise HTTPException(403, "Sin acceso")

    if not ticket.presupuesto:
        raise HTTPException(404, "Este ticket no tiene presupuesto")
    # El borrador es del taller: el cliente lo ve recién cuando se lo envían
    if current_user.rol == models.UserRole.CLIENTE and ticket.presupuesto.estado == models.PresupuestoEstado.BORRADOR:
        raise HTTPException(404, "Este ticket no tiene presupuesto")

    return _presupuesto_out(db, ticket.presupuesto, current_user)


@router.post("/tickets/{ticket_id}/presupuesto", response_model=schemas.PresupuestoOut)
def create_presupuesto(
    ticket_id: int,
    body: schemas.PresupuestoCreate,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])
    ),
):
    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket:
        raise HTTPException(404, "Ticket no encontrado")
    if ticket.presupuesto:
        raise HTTPException(400, "El ticket ya tiene un presupuesto. Usá PATCH para modificarlo.")

    presupuesto = models.Presupuesto(
        ticket_id=ticket_id,
        estado=models.PresupuestoEstado.BORRADOR,
        version=1,
        notas=body.notas,
        creado_por=current_user.id,
        actualizado_por=current_user.id,
    )
    db.add(presupuesto)
    db.flush()  # get ID

    presupuestos.crear_items(db, presupuesto, body.items)

    log_event(db, ticket_id, current_user.id, models.EventoHistorial.PRESUPUESTO_CREADO, "Presupuesto creado")
    db.commit()
    db.refresh(presupuesto)
    return _presupuesto_out(db, presupuesto, current_user)


@router.patch("/tickets/{ticket_id}/presupuesto", response_model=schemas.PresupuestoOut)
def update_presupuesto(
    ticket_id: int,
    body: schemas.PresupuestoUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])
    ),
):
    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket:
        raise HTTPException(404, "Ticket no encontrado")
    database.bloquear(db, ticket)
    presupuesto = ticket.presupuesto
    if not presupuesto:
        raise HTTPException(404, "No hay presupuesto para este ticket")

    # El aprobado no se toca; los demás sí
    if presupuesto.estado == models.PresupuestoEstado.APROBADO:
        raise HTTPException(400, "No se puede modificar un presupuesto aprobado")

    # Save version snapshot before changes
    presupuestos.guardar_version(db, presupuesto, current_user.id)
    presupuesto.version += 1

    if body.notas is not None:
        presupuesto.notas = body.notas

    if body.items is not None:
        # Delete old items and replace
        for item in list(presupuesto.items):
            db.delete(item)
        db.flush()
        presupuestos.crear_items(db, presupuesto, body.items)

    presupuesto.actualizado_por = current_user.id
    presupuesto.fecha_actualizacion = utcnow()

    # Editar uno enviado o rechazado lo devuelve a borrador: hay que volver a enviarlo
    presupuesto.estado = models.PresupuestoEstado.BORRADOR

    log_event(db, ticket_id, current_user.id, models.EventoHistorial.PRESUPUESTO_MODIFICADO, f"Presupuesto actualizado a versión {presupuesto.version}")
    db.commit()
    db.refresh(presupuesto)
    return _presupuesto_out(db, presupuesto, current_user)


@router.delete("/tickets/{ticket_id}/presupuesto", status_code=204)
def delete_presupuesto(
    ticket_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR])
    ),
):
    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket or not ticket.presupuesto:
        raise HTTPException(404, "Presupuesto no encontrado")
    database.bloquear(db, ticket)
    if not ticket.presupuesto:
        raise HTTPException(404, "Presupuesto no encontrado")
    if ticket.presupuesto.estado == models.PresupuestoEstado.APROBADO:
        raise HTTPException(400, "No se puede eliminar un presupuesto aprobado")
    if presupuestos.se_envio(ticket.presupuesto):
        raise HTTPException(400, "Este presupuesto ya se le envió al cliente: queda guardado y no se puede eliminar. Podés editarlo")
    log_event(db, ticket_id, current_user.id, models.EventoHistorial.PRESUPUESTO_MODIFICADO,
              f"Presupuesto en borrador eliminado · total {documentos._pesos(importes.del_presupuesto(db, ticket.presupuesto).final)}")
    db.delete(ticket.presupuesto)
    db.commit()


@router.patch("/tickets/{ticket_id}/presupuesto/estado", response_model=schemas.PresupuestoOut)
def update_estado_presupuesto(
    ticket_id: int,
    body: schemas.PresupuestoEstadoUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user),
):
    if body.estado not in VALID_ESTADOS:
        raise HTTPException(400, f"Estado inválido: {body.estado}")

    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket:
        raise HTTPException(404, "Ticket no encontrado")
    if current_user.rol == models.UserRole.CLIENTE and ticket.usuario_id != current_user.id:
        raise HTTPException(403, "Sin acceso")
    database.bloquear(db, ticket)

    presupuesto = ticket.presupuesto
    if not presupuesto:
        raise HTTPException(404, "No hay presupuesto para este ticket")

    es_cliente = current_user.rol == models.UserRole.CLIENTE
    nuevo = body.estado
    actual = presupuesto.estado
    vista = presupuesto.version

    # Se responde lo que se vio. Va antes que la transición: si el taller lo está corrigiendo
    # (volvió a borrador), el cliente tiene que leer que cambió y no «transición no permitida».
    if es_cliente and body.version is None:
        raise HTTPException(400, "Falta la versión del presupuesto que estás respondiendo. Actualizá la página.")
    if body.version is not None and body.version != vista:
        raise HTTPException(409, "El presupuesto cambió: revisalo de nuevo")

    if ticket.estado == models.TicketStatus.CANCELADO.value:
        raise HTTPException(400, CANCELADO)
    if es_cliente and estados.es_final(db, ticket.estado):   # el taller sí: anota tarde algo ya aceptado
        raise HTTPException(400, "El ticket ya está cerrado: comunicate con el taller.")

    allowed = [t.value for t in TRANSITIONS.get(actual, [])]
    if nuevo not in allowed:
        raise HTTPException(400, f"Transición no permitida: {actual} → {nuevo}")

    # Clients can only approve/reject; tecnico/admin can do any valid transition
    # (tecnico can also approve/reject for workflow flexibility).
    if es_cliente and nuevo not in (
        models.PresupuestoEstado.APROBADO, models.PresupuestoEstado.RECHAZADO
    ):
        raise HTTPException(403, "El cliente solo puede aprobar o rechazar el presupuesto")

    if nuevo == models.PresupuestoEstado.ENVIADO and not presupuesto.items:
        raise HTTPException(400, SIN_ITEMS)

    presupuestos.guardar_version(db, presupuesto, current_user.id)
    presupuesto.version += 1
    presupuesto.estado = nuevo
    presupuesto.actualizado_por = current_user.id
    presupuesto.fecha_actualizacion = utcnow()

    if nuevo == models.PresupuestoEstado.ENVIADO:
        importes.al_enviar(db, presupuesto)
    presupuestos.anotar_estado(db, presupuesto, current_user.id, actual, nuevo, vista,
                               del_taller=not es_cliente, canal=body.canal, nota=body.nota)
    if nuevo == models.PresupuestoEstado.APROBADO:
        presupuestos.descontar_repuestos(db, ticket, presupuesto, current_user.id)
    if nuevo == models.PresupuestoEstado.ENVIADO:
        email.cliente_presupuesto(db, ticket)   # se envía después del commit
    _avisar(db, ticket, current_user, nuevo)
    db.commit()
    db.refresh(presupuesto)
    return _presupuesto_out(db, presupuesto, current_user)


@router.post("/tickets/{ticket_id}/presupuesto/mostrador", response_model=schemas.PresupuestoOut)
def aceptado_en_el_mostrador(
    ticket_id: int,
    body: schemas.PresupuestoMostrador,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])
    ),
):
    """El cliente lo vio y aceptó en persona: el borrador queda enviado y aprobado en un solo paso,
    con los controles de enviar pero sin mandarle el mail para que apruebe lo que ya aprobó."""
    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket:
        raise HTTPException(404, "Ticket no encontrado")
    database.bloquear(db, ticket)
    presupuesto = ticket.presupuesto
    if not presupuesto:
        raise HTTPException(404, "No hay presupuesto para este ticket")
    vista = presupuesto.version
    if body.version != vista:
        raise HTTPException(409, "El presupuesto cambió: revisalo de nuevo")
    if ticket.estado == models.TicketStatus.CANCELADO.value:
        raise HTTPException(400, CANCELADO)
    borrador, aprobado = models.PresupuestoEstado.BORRADOR, models.PresupuestoEstado.APROBADO
    if presupuesto.estado != borrador:
        raise HTTPException(400, f"Transición no permitida: {presupuesto.estado} → {aprobado.value}")
    if not presupuesto.items:
        raise HTTPException(400, SIN_ITEMS)

    # La versión que aceptó se guarda como «enviado», con la fecha y el IVA de hoy
    presupuesto.estado = models.PresupuestoEstado.ENVIADO
    importes.al_enviar(db, presupuesto)
    presupuestos.guardar_version(db, presupuesto, current_user.id)
    presupuesto.version += 1
    presupuesto.estado = aprobado
    presupuesto.actualizado_por = current_user.id
    presupuesto.fecha_actualizacion = utcnow()
    presupuestos.anotar_estado(db, presupuesto, current_user.id, borrador, aprobado, vista,
                               del_taller=True, canal="en_persona", nota=body.nota)
    presupuestos.descontar_repuestos(db, ticket, presupuesto, current_user.id)
    _avisar(db, ticket, current_user, aprobado.value)
    db.commit()
    db.refresh(presupuesto)
    return _presupuesto_out(db, presupuesto, current_user)


@router.get("/tickets/{ticket_id}/presupuesto/versiones",
            response_model=List[schemas.PresupuestoVersionOut])
def get_versiones(
    ticket_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])
    ),
):
    ticket = db.query(models.Ticket).filter_by(id=ticket_id).first()
    if not ticket or not ticket.presupuesto:
        raise HTTPException(404, "Presupuesto no encontrado")
    versiones = (
        db.query(models.PresupuestoVersion)
        .filter_by(presupuesto_id=ticket.presupuesto.id)
        .order_by(models.PresupuestoVersion.id.desc())
        .all()
    )
    return [
        schemas.PresupuestoVersionOut(
            id=v.id, version=v.version, estado=v.estado, notas=v.notas,
            items_snapshot=v.items_snapshot,
            usuario_nombre=v.usuario.nombre if v.usuario else None,
            fecha=v.fecha,
        )
        for v in versiones
    ]


# ── Budget Item Templates (Admin) ─────────────────────────────────────────────

@router.get("/plantillas", response_model=List[schemas.PlantillaPresupuestoOut])
def list_plantillas(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])
    ),
):
    plantillas = (
        db.query(models.PlantillaPresupuesto)
        .order_by(models.PlantillaPresupuesto.orden, models.PlantillaPresupuesto.id)
        .all()
    )
    return [schemas.PlantillaPresupuestoOut.de(p) for p in plantillas]


def _validar_producto(db: Session, producto_id):
    if producto_id is not None and not db.query(models.Producto).filter_by(id=producto_id).first():
        raise HTTPException(400, "El producto elegido no existe")


@router.post("/plantillas", response_model=schemas.PlantillaPresupuestoOut)
def create_plantilla(
    body: schemas.PlantillaPresupuestoCreate,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR])
    ),
):
    if db.query(models.PlantillaPresupuesto).filter_by(nombre=body.nombre).first():
        raise HTTPException(400, "Ya existe una plantilla con ese nombre")
    _validar_producto(db, body.producto_id)
    obj = models.PlantillaPresupuesto(**body.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return schemas.PlantillaPresupuestoOut.de(obj)


@router.patch("/plantillas/{pid}", response_model=schemas.PlantillaPresupuestoOut)
def update_plantilla(
    pid: int,
    body: schemas.PlantillaPresupuestoCreate,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR])
    ),
):
    obj = db.query(models.PlantillaPresupuesto).filter_by(id=pid).first()
    if not obj:
        raise HTTPException(404, "Plantilla no encontrada")
    conflict = db.query(models.PlantillaPresupuesto).filter(
        models.PlantillaPresupuesto.nombre == body.nombre,
        models.PlantillaPresupuesto.id != pid,
    ).first()
    if conflict:
        raise HTTPException(400, "Ya existe otra plantilla con ese nombre")
    _validar_producto(db, body.producto_id)
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return schemas.PlantillaPresupuestoOut.de(obj)


@router.delete("/plantillas/{pid}", status_code=204)
def delete_plantilla(
    pid: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR])
    ),
):
    obj = db.query(models.PlantillaPresupuesto).filter_by(id=pid).first()
    if not obj:
        raise HTTPException(404, "Plantilla no encontrada")
    db.delete(obj)
    db.commit()


# ── Financial Statistics ──────────────────────────────────────────────────────

@router.get("/stats/financiero", response_model=schemas.FinancialStats)
def get_financial_stats(
    moneda: str = Query("ARS", pattern="^(ARS|USD)$"),
    periodo: Literal["mes", "mes_pasado", "todo"] = "todo",
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(
        auth.check_role([models.UserRole.ADMINISTRADOR])
    ),
):
    return schemas.FinancialStats(**presupuestos.estadisticas_financieras(db, moneda, periodo))
