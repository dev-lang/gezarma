from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import case, func
from sqlalchemy.orm import Session, aliased
from typing import List, Literal

from .. import database, models, schemas, auth
from ..timeutils import now_local, utcnow, to_utc_naive, iso_utc, utc_to_local
from ..services import avisos, avisos_cliente, email, filtros, importes, reportes, series, stock_service, telefonos, whatsapp
from ..services import estados as estados_service, sla as sla_service
from ..services import retiro as retiro_service
from ._tickets_comun import con_relaciones, ticket_o_404
from ..services.ticket_service import (
    process_ticket_creation, log_event, notify_ticket_actors,
    garantia_de_compra, serie_para_mostrar, validar_fecha_compra
)

router = APIRouter(prefix="/tickets", tags=["tickets"])

VALID_ESTADOS = {s.value for s in models.TicketStatus}

# ── Helper: serialize historial entries ──────────────────────────────────────
def _historial_out(entries, para_cliente=False):
    """Al cliente no le va el texto de los cambios de estado: puede nombrar al fabricante o a
    otro ticket. La pantalla arma la frase con el estado anterior y el nuevo."""
    result = []
    for e in entries:
        tipo = e.tipo_evento or models.EventoHistorial.CAMBIO_ESTADO.value
        result.append(schemas.HistorialEntry(
            id=e.id, ticket_id=e.ticket_id,
            tipo_evento=tipo,
            estado_anterior=e.estado_anterior,
            estado_nuevo=e.estado_nuevo,
            campo=e.campo,
            valor_anterior=e.valor_anterior,
            valor_nuevo=e.valor_nuevo,
            detalle=None if para_cliente and tipo == models.EventoHistorial.CAMBIO_ESTADO else e.detalle,
            usuario_nombre=e.usuario.nombre if e.usuario else None,
            fecha=e.fecha,
        ))
    return result

def _exigir_serie(serie: str | None) -> None:
    """Sin N° de serie el cliente no puede consultar el seguimiento. Va en el alta y en la edición, no en
    TicketCreate: un ticket viejo sin serie se tiene que poder clonar."""
    if not (serie or "").strip():
        raise HTTPException(status_code=400, detail="Falta el N° de serie del equipo")

# ── Create ────────────────────────────────────────────────────────────────────
MAX_POR_DIA = 50      # tickets que puede cargar un cliente en un día


@router.post("/", response_model=schemas.Ticket)
def create_ticket(
    ticket: schemas.TicketAlta,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    _exigir_serie(ticket.numero_serie)
    if current_user.rol == models.UserRole.CLIENTE:
        desde = to_utc_naive(now_local().replace(hour=0, minute=0, second=0, microsecond=0))
        T = models.Ticket
        if db.query(T.id).filter(T.usuario_id == current_user.id, T.fecha_creacion >= desde).limit(MAX_POR_DIA).count() >= MAX_POR_DIA:
            raise HTTPException(status_code=429, detail=f"Llegaste al máximo de {MAX_POR_DIA} tickets por día. Si necesitás cargar más, comunicate con el taller.")
    ip = request.client.host if request.client else None
    created = process_ticket_creation(db, ticket, current_user, ip_address=ip)
    return schemas.Ticket.for_viewer(created, current_user)

# ── Dashboard stats ───────────────────────────────────────────────────────────
MAX_PRODUCTOS_PANEL = 10   # barras del gráfico de fallas; el resto se suma en "Otros"

def _fallas_por_producto(filas):
    """Los productos con más tickets, de mayor a menor, y el resto junto en "Otros" (al final)."""
    juntas = Counter()   # un ticket cargado por la API puede no tener nombre de producto
    for nombre, n in filas:
        juntas[(nombre or "").strip() or "Sin producto"] += n
    filas = sorted(juntas.items(), key=lambda f: (-f[1], f[0]))
    out = dict(filas[:MAX_PRODUCTOS_PANEL])
    resto = sum(n for _, n in filas[MAX_PRODUCTOS_PANEL:])
    if resto:
        # Si hay un producto que se llama "Otros", se suma ahí para no pisarlo
        out["Otros"] = out.pop("Otros", 0) + resto
    return out

SIN_ASIGNAR = "Sin asignar"

def _tickets_por_tecnico(filas):
    """Un técnico por clave: si dos se llaman igual, se distinguen por su usuario. Sin técnico, al final."""
    veces = Counter(nombre for nombre, _, _ in filas)
    out = {f"{nombre} ({usuario})" if veces[nombre] > 1 else nombre: n for nombre, usuario, n in filas if usuario}
    sin = sum(n for _, usuario, n in filas if not usuario)
    return {**out, SIN_ASIGNAR: sin} if sin else out

@router.get("/stats/dashboard", response_model=schemas.DashboardStats)
def get_dashboard_stats(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    """Los gráficos del panel. Cada número dice qué abarca: la carga, lo abierto; las fallas y el
    tiempo de reparación, los últimos 90 días (services/reportes.py)."""
    finales   = estados_service.finales(db)
    cancelado = models.TicketStatus.CANCELADO.value
    T = models.Ticket
    # Los cuatro conteos en una sola consulta (sin tickets, SUM devuelve NULL)
    contar = lambda condicion: func.coalesce(func.sum(case((condicion, 1), else_=0)), 0)  # noqa: E731
    total, abiertos, cerrados, reparacion = db.query(
        func.count(T.id),
        contar(T.estado.notin_(finales)),
        contar(T.estado.in_(finales - {cancelado})),
        contar(T.estado == models.TicketStatus.REPARACION.value),
    ).one()
    states    = db.query(T.estado, func.count(T.id)).group_by(T.estado).all()
    carga     = reportes.carga_por_tecnico(db, finales=finales)
    return {
        "total_tickets": total, "abiertos": abiertos,
        "cerrados": cerrados,   "en_reparacion": reparacion,
        "dias": reportes.DIAS_PANEL,
        "tiempo_reparacion":    reportes.tiempo_de_reparacion(db, finales=finales),
        "fallas_por_producto":  _fallas_por_producto(reportes.fallas_por_producto(db)),
        "tickets_por_estado":   {s[0]: s[1] for s in states},
        "tickets_por_tecnico":  _tickets_por_tecnico(carga["banco"]),
        "fuera_del_banco":      {k: carga[k] for k in ("listos", "enviados", "fabricante")},
    }

# ── Resumen para las tarjetas del listado (todos los roles) ──────────────────
@router.get("/stats/resumen")
def resumen(
    f: filtros.Filtros = Depends(filtros.desde_query),
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    """Totales reales de las tarjetas del listado (antes se contaban solo los
    tickets de la página cargada). El cliente ve solo los suyos. Acepta los mismos
    filtros que la lista, salvo el estado: así cada chip de estado cuenta con el
    resto de los filtros aplicados."""
    T = models.Ticket
    q = filtros.aplicar(db.query(T.estado, func.count(T.id)), db, f.sin("estado"), current_user)
    por_estado = dict(q.group_by(T.estado).all())
    finales = estados_service.finales(db)
    nuevo = models.TicketStatus.NUEVO.value
    total = sum(por_estado.values())
    return {
        "total": total,
        "nuevos": por_estado.get(nuevo, 0),
        "en_proceso": sum(n for e, n in por_estado.items() if e != nuevo and e not in finales),
        "cerrados": sum(n for e, n in por_estado.items() if e in finales and e != models.TicketStatus.CANCELADO.value),
        "por_estado": por_estado,
    }

# ── Filtros rápidos: cuántos daría cada uno con los demás filtros ───────────
@router.get("/filtros/rapidos")
def filtros_rapidos(
    f: filtros.Filtros = Depends(filtros.desde_query),
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    return filtros.contar_rapidos(db, f, current_user)

@router.get("/filtros/opciones")
def filtros_opciones(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    """Técnicos, prioridades, categorías, etiquetas y ubicaciones para el panel de filtros."""
    return filtros.opciones(db)

# ── SLA: vencidos o por vencer (panel de alertas del dashboard) ──────────────
@router.get("/sla/alertas")
def sla_alertas(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    ahora = utcnow()
    return [{
        "id": t.id, "numero_rma": t.numero_rma, "producto": t.producto, "estado": t.estado,
        "tecnico_nombre": t.tecnico.nombre if t.tecnico else None,
        "deadline_sla": iso_utc(t.deadline_sla),
        "horas_restantes": sla_service.horas_restantes(t, ahora),
    } for t in sla_service.alertas(db, ahora)]

@router.get("/presupuestos/pendientes")
def presupuestos_pendientes(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    """Presupuestos enviados que el cliente todavía no aprobó ni rechazó, del más viejo al más nuevo.
    Los de tickets ya terminados no esperan nada. Corta en 100 (la pantalla dice «100 o más»).
    El total, solo al administrador: el panel queda a la vista en el mostrador."""
    from sqlalchemy.orm import joinedload, selectinload
    P = models.Presupuesto
    ahora = utcnow()
    es_admin = current_user.rol == models.UserRole.ADMINISTRADOR
    filas = (db.query(P).options(joinedload(P.ticket).joinedload(models.Ticket.cliente),
                                 joinedload(P.ticket).joinedload(models.Ticket.presupuesto),
                                 selectinload(P.items))
             .join(P.ticket)
             .filter(P.estado == models.PresupuestoEstado.ENVIADO.value,
                     models.Ticket.estado.notin_(estados_service.finales(db)))
             .order_by(P.fecha_actualizacion.asc()).limit(100).all())
    avisados = avisos_cliente.contactos(db, avisos_cliente.PRESUPUESTO, {p.ticket_id: p.fecha_actualizacion for p in filas})
    return [{"id": p.ticket_id, "numero_rma": p.ticket.numero_rma, "producto": p.ticket.producto,
             "serie": serie_para_mostrar(p.ticket),
             "cliente": p.ticket.cliente.nombre if p.ticket.cliente else None,
             "telefono": p.ticket.cliente.telefono if p.ticket.cliente else None,
             **({"total": importes.del_presupuesto(db, p).final} if es_admin else {}),
             "dias_esperando": max(0, (ahora - p.fecha_actualizacion).days) if p.fecha_actualizacion else 0,
             "avisado": avisados.get(p.ticket_id), "whatsapp": whatsapp.mensaje(db, p.ticket, avisos_cliente.PRESUPUESTO)}
            for p in filas if p.ticket]

@router.get("/retiro/pendientes")
def retiro_pendientes(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    """Equipos listos para retirar, del que más espera al que menos."""
    ahora = utcnow()
    out, listos = [], retiro_service.pendientes(db)
    avisados = avisos_cliente.contactos(db, avisos_cliente.RETIRO, {t.id: t.fecha_listo for t in listos})
    for t in listos:
        i = retiro_service.info(db, t, ahora)
        out.append({"id": t.id, "numero_rma": t.numero_rma, "producto": t.producto, "serie": serie_para_mostrar(t),
                    "cliente": t.cliente.nombre if t.cliente else None,
                    "telefono": t.cliente.telefono if t.cliente else None,
                    "listo_desde": iso_utc(i["listo_desde"]), "vence": iso_utc(i["vence"]),
                    "dias_esperando": i["dias_esperando"], "dias_restantes": i["dias_restantes"],
                    "vencido": i["vencido"], "sin_reparar": i["sin_reparar"], "firmado": i["firmado"],
                    "recordatorios": i["recordatorios"], "avisado": avisados.get(t.id),
                    "whatsapp": whatsapp.mensaje(db, t, avisos_cliente.RETIRO)})
    return out

# ── Avisarle al cliente (services/avisos_cliente.py) ──────────────────────────
class ContactoIn(BaseModel):
    canal: Literal["telefono", "whatsapp", "en_persona", "no_atiende"]

@router.get("/{ticket_id}/aviso")
def aviso_al_cliente(
    ticket_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO]))
):
    """De qué hay que avisarle, por qué no le llega el mail (si no le llega) y quién lo contactó."""
    return avisos_cliente.ficha(db, ticket_o_404(db, ticket_id))

@router.post("/{ticket_id}/aviso")
def ya_le_avise(
    ticket_id: int,
    data: ContactoIn,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO]))
):
    t = ticket_o_404(db, ticket_id)
    avisos_cliente.anotar_contacto(db, t, current_user, data.canal)
    db.commit()
    return avisos_cliente.ficha(db, t)

# ── Global search ─────────────────────────────────────────────────────────────
@router.get("/search/global")
def global_search(
    q: str = Query(..., max_length=200),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    """Busca en RMA, serie, producto, descripción y comentarios. El taller busca además por nombre
    y teléfono del cliente, y el RMA o la serie exactos le salen primero."""
    from sqlalchemy import select
    T, C = models.Ticket, models.Comentario
    es_cliente = current_user.rol == models.UserRole.CLIENTE
    # El cliente no busca dentro de las notas internas (se podría deducir su texto)
    union = T.id == C.ticket_id
    if es_cliente:
        union = union & (C.is_internal == False)  # noqa: E712
    if not es_cliente:
        q = q.strip()          # el lector o un pegado pueden traer espacios
    coincide = (filtros.parecido(T.numero_rma, q) | filtros.parecido(T.numero_serie, q) | filtros.parecido(T.producto, q)
                | filtros.parecido(T.descripcion, q) | filtros.parecido(C.comentario, q))
    orden = [T.fecha_creacion.desc(), T.id.desc()]
    if es_cliente:
        coinciden = select(T.id).outerjoin(C, union).where(coincide, T.usuario_id == current_user.id)
    else:
        U = models.Usuario
        del_cliente = filtros.parecido(U.nombre, q)
        por_telefono = telefonos.contiene(U.telefono, q)
        if por_telefono is not None:
            del_cliente = del_cliente | por_telefono
        coinciden = select(T.id).outerjoin(C, union).where(coincide | T.usuario_id.in_(select(U.id).where(del_cliente)))
        exacto = (func.upper(T.numero_rma) == q.upper()) | (func.upper(func.trim(T.numero_serie)) == q.upper())
        orden.insert(0, case((exacto, 0), else_=1))
    tickets = con_relaciones(db.query(T)).filter(T.id.in_(coinciden)).order_by(*orden).limit(limit).all()
    return [schemas.Ticket.for_viewer(t, current_user) for t in tickets]

# ── List ──────────────────────────────────────────────────────────────────────
@router.get("/", response_model=List[schemas.Ticket])
def list_tickets(
    skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=1000),
    orden: str = Query("fecha_desc", pattern="^(fecha|rma|producto|cliente|tecnico|estado|prioridad|dias)_(asc|desc)$"),
    f: filtros.Filtros = Depends(filtros.desde_query),
    response: Response = None,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    """Lista paginada con filtros (ver services/filtros.py: estado, tecnico, prioridad, cliente,
    categoria, producto, garantia, etiqueta, ubicacion, ingreso/desde/hasta, dias_min, q, rapido).
    `orden` = columna_(asc|desc); el total va en el encabezado X-Total-Count."""
    T = models.Ticket
    query = filtros.aplicar(con_relaciones(db.query(T)), db, f, current_user)
    if response is not None:
        response.headers["X-Total-Count"] = str(query.order_by(None).count())
    campo, sentido = orden.rsplit("_", 1)
    if campo == "cliente":
        C = aliased(models.Usuario)
        query = query.outerjoin(C, C.id == T.usuario_id)
        clave = func.lower(func.coalesce(C.nombre, ""))
    elif campo == "tecnico":
        Tec = aliased(models.Usuario)
        query = query.outerjoin(Tec, Tec.id == T.tecnico_asignado)
        clave = func.lower(func.coalesce(Tec.nombre, "~"))          # sin técnico, al final
    else:
        clave = {
            "fecha": T.fecha_creacion, "dias": T.fecha_creacion, "rma": T.numero_rma,
            "producto": func.lower(func.coalesce(T.producto, "")), "estado": T.estado,
            "prioridad": case({"Urgente": 0, "Alta": 1, "Media": 2, "Normal": 2, "Baja": 3}, value=T.prioridad, else_=2),
        }[campo]
    # "días en el taller" crece hacia atrás en el tiempo: más días = fecha más vieja
    desc = (sentido == "desc") != (campo in ("dias", "prioridad"))
    query = query.order_by(clave.desc() if desc else clave.asc(), T.id.desc())
    tickets = query.offset(skip).limit(limit).all()
    return [schemas.Ticket.for_viewer(t, current_user) for t in tickets]

# ── Garantía de compra: vista previa del mostrador ───────────────────────────
@router.get("/garantia/calculo", response_model=schemas.GarantiaCalculo)
def calculo_garantia(
    fecha_compra: datetime,
    producto_id: int = None,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    """La garantía que tendría hoy un equipo, con la misma cuenta que el alta. Sin producto, 12 meses."""
    if producto_id is not None and not db.get(models.Producto, producto_id):
        raise HTTPException(status_code=400, detail="El producto elegido no existe")
    meses, vence, en_garantia = garantia_de_compra(db, producto_id, validar_fecha_compra(fecha_compra))
    return {"meses": meses, "vence": vence, "en_garantia": en_garantia}

# ── Get single ────────────────────────────────────────────────────────────────
@router.get("/{ticket_id}", response_model=schemas.Ticket)
def get_ticket(
    ticket_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    ticket = ticket_o_404(db, ticket_id)
    if current_user.rol == models.UserRole.CLIENTE and ticket.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Acceso denegado")
    return schemas.Ticket.for_viewer(ticket, current_user)

def _corregir_fecha_compra(db, ticket, compra, usuario):
    """Cambia la fecha de compra y recalcula la garantía al día en que ingresó el equipo
    (no al de la corrección). La prioridad no se toca."""
    dia = lambda f: f.strftime("%d/%m/%Y") if f else None  # noqa: E731
    si_no = lambda v: "Sí" if v else "No"  # noqa: E731
    _, _, en_garantia = garantia_de_compra(db, ticket.producto_id, compra, utc_to_local(ticket.fecha_creacion))
    cambios = [("fecha_compra", dia(ticket.fecha_compra), dia(compra))]
    if bool(ticket.en_garantia) != en_garantia:
        cambios.append(("en_garantia", si_no(ticket.en_garantia), si_no(en_garantia)))
    for campo, antes, despues in cambios:
        log_event(db, ticket.id, usuario.id, models.EventoHistorial.CAMPO_EDITADO,
                  detalle=f"Campo '{campo}' modificado", campo=campo, val_ant=antes, val_nuevo=despues)
    ticket.fecha_compra = compra
    ticket.en_garantia = en_garantia

# ── Edit core fields (Feature 3) ──────────────────────────────────────────────
@router.patch("/{ticket_id}/fields", response_model=schemas.Ticket)
def edit_ticket_fields(
    ticket_id: int,
    fields: schemas.TicketEditFields,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    ticket = ticket_o_404(db, ticket_id)
    data = fields.model_dump(exclude_unset=True)
    if "numero_serie" in data and (data["numero_serie"] or "").strip() != (ticket.numero_serie or "").strip():
        _exigir_serie(data["numero_serie"])      # solo si se la cambia: un ticket viejo sin serie edita lo demás
        if series.es_comodin(data["numero_serie"]):
            raise HTTPException(status_code=400, detail=series.NO_ES_UNA_SERIE)
    for campo, tope, que in (("descripcion", schemas.MAX_TEXTO, "La descripción"), ("numero_serie", schemas.MAX_SERIE, "El N° de serie")):
        nuevo = data.get(campo) or ""
        if len(nuevo) > tope and nuevo != getattr(ticket, campo):     # la que ya estaba, aunque sea más larga, pasa
            raise HTTPException(status_code=400, detail=f"{que} puede tener hasta {tope} caracteres")
    changed_labels = []
    if "fecha_compra" in data:
        compra = validar_fecha_compra(data.pop("fecha_compra"))
        if ticket.fecha_compra is None or ticket.fecha_compra.date() != compra.date():
            _corregir_fecha_compra(db, ticket, compra, current_user)
            changed_labels.append("fecha_compra")
    for campo, valor_nuevo in data.items():
        valor_anterior = getattr(ticket, campo, None)
        if valor_anterior != valor_nuevo:
            log_event(db, ticket_id, current_user.id,
                      models.EventoHistorial.CAMPO_EDITADO,
                      detalle=f"Campo '{campo}' modificado",
                      campo=campo, val_ant=valor_anterior, val_nuevo=valor_nuevo)
            setattr(ticket, campo, valor_nuevo)
            changed_labels.append(campo)
    ticket.fecha_actualizacion = utcnow()
    if changed_labels:
        notify_ticket_actors(
            db, ticket,
            tipo=models.TipoNotificacion.CAMPO_EDITADO,
            titulo=f"Ticket modificado: {ticket.numero_rma}",
            mensaje=f"{current_user.nombre} modificó: {', '.join(changed_labels)}",
            origen_usuario_id=current_user.id,
        )
    db.commit()
    db.refresh(ticket)
    return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)

# ── Update status ────────────────────────────────────────────────────────────
@router.put("/{ticket_id}/status", response_model=schemas.Ticket)
def update_ticket_status(
    ticket_id: int,
    update: schemas.TicketUpdateStatus,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    from ..services import estados
    estados.validar(db, update.estado)
    ticket = ticket_o_404(db, ticket_id)
    if update.devolver:
        if update.estado != models.TicketStatus.CANCELADO:
            raise HTTPException(status_code=400, detail="Los repuestos se devuelven al stock solo al cancelar el ticket.")
        database.bloquear(db, ticket)     # un doble clic no devuelve dos veces
    if update.estado == models.TicketStatus.SERVICIO_EXTERNO.value and ticket.estado != update.estado and \
            not db.query(models.EnvioExterno).filter_by(ticket_id=ticket.id, estado="enviado").first():
        raise HTTPException(status_code=400, detail="Para pasarlo a este estado, usá \"Enviar al fabricante\" en el ticket.")
    if not estados.cambiar(db, ticket, update.estado, current_user):
        return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)
    for d in update.devolver:
        stock_service.devolver_del_ticket(db, ticket, d.part_id, d.cantidad, current_user,
                                          f"Devuelto al cancelar el ticket {ticket.numero_rma}")
    db.commit()
    db.refresh(ticket)
    return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)

# ── Assign technician ─────────────────────────────────────────────────────────
@router.put("/{ticket_id}/assign", response_model=schemas.Ticket)
def assign_technician(
    ticket_id: int,
    assignment: schemas.TicketUpdateAssignment,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    ticket = ticket_o_404(db, ticket_id)
    if assignment.tecnico_id:
        tech = db.query(models.Usuario).filter(models.Usuario.id == assignment.tecnico_id).first()
        if not tech:
            raise HTTPException(status_code=404, detail="Técnico no encontrado")
        # Solo personal del taller (un cliente asignado recibiría las notas internas)
        if tech.rol not in (models.UserRole.TECNICO, models.UserRole.ADMINISTRADOR) or not tech.activo:
            raise HTTPException(status_code=400, detail="Solo se puede asignar a un técnico o administrador activo")
        tech_nombre = tech.nombre
    else:
        tech_nombre = "Sin asignar"

    ant = ticket.tecnico_asignado
    tecnico_cambio = ant != assignment.tecnico_id   # ← only notify if value actually changed

    ticket.tecnico_asignado = assignment.tecnico_id
    ticket.fecha_actualizacion = utcnow()

    if tecnico_cambio:
        log_event(db, ticket_id, current_user.id,
                  models.EventoHistorial.TECNICO_ASIGNADO,
                  detalle=f"Técnico asignado: {tech_nombre}")
        # A cada uno una sola vez: al técnico nuevo, al que lo deja y al dueño del ticket
        if assignment.tecnico_id and assignment.tecnico_id != current_user.id:
            db.add(models.Notificacion(
                usuario_id=assignment.tecnico_id,
                ticket_id=ticket.id,
                tipo=models.TipoNotificacion.ASIGNACION,
                titulo=f"Ticket asignado: {ticket.numero_rma}",
                mensaje=f"{current_user.nombre} te asignó el ticket {ticket.numero_rma} ({ticket.producto})",
                origen_usuario_id=current_user.id,
            ))
        previo = db.get(models.Usuario, ant) if ant else None
        if previo and previo.activo and previo.id != current_user.id:
            corriendo = db.query(models.TiempoTrabajo).filter_by(usuario_id=previo.id, ticket_id=ticket.id, fin=None).first()
            avisos.notificar(
                db, [previo], models.TipoNotificacion.ASIGNACION, f"Ya no tenés asignado el {ticket.numero_rma}",
                (f"{current_user.nombre} se lo pasó a {tech_nombre}." if assignment.tecnico_id
                 else f"{current_user.nombre} lo dejó sin técnico.")
                + (" Tenés el cronómetro andando en ese ticket: pausalo." if corriendo else ""),
                ticket_id=ticket.id, origen_usuario_id=current_user.id)
        if ticket.cliente and ticket.usuario_id not in (current_user.id, assignment.tecnico_id):
            avisos.notificar(db, [ticket.cliente], models.TipoNotificacion.ASIGNACION,
                             f"Técnico asignado: {ticket.numero_rma}", f"Técnico asignado: {tech_nombre}",
                             ticket_id=ticket.id, origen_usuario_id=current_user.id)
        if assignment.tecnico_id and assignment.tecnico_id != current_user.id:
            email.tecnico_asignado(db, ticket, assignment.tecnico_id, current_user.nombre)
    db.commit()
    db.refresh(ticket)
    return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)

# ── Shipping ──────────────────────────────────────────────────────────────────
@router.put("/{ticket_id}/shipping", response_model=schemas.Ticket)
def update_shipping(
    ticket_id: int,
    shipping: schemas.TicketUpdateShipping,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    ticket = ticket_o_404(db, ticket_id)
    ticket.empresa_transporte  = shipping.empresa_transporte
    ticket.tracking_number     = shipping.tracking_number
    ticket.fecha_envio         = to_utc_naive(shipping.fecha_envio) if shipping.fecha_envio else utcnow()
    ticket.fecha_actualizacion = utcnow()
    db.commit()
    db.refresh(ticket)
    return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)

# ── Historial (full, Feature 9) ───────────────────────────────────────────────
@router.get("/{ticket_id}/history", response_model=List[schemas.HistorialEntry])
def get_ticket_history(
    ticket_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.get_current_user)
):
    ticket = ticket_o_404(db, ticket_id)
    if current_user.rol == models.UserRole.CLIENTE and ticket.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Acceso denegado")
    es_cliente = current_user.rol == models.UserRole.CLIENTE
    query = db.query(models.HistorialEstado).filter_by(ticket_id=ticket_id)
    if es_cliente:
        # Solo lo permitido. Los registros muy viejos sin tipo son cambios de estado
        tipo = models.HistorialEstado.tipo_evento
        query = query.filter(tipo.in_([t.value for t in models.EVENTOS_VISIBLES_CLIENTE]) | tipo.is_(None))
    entries = query.order_by(models.HistorialEstado.fecha.desc()).all()
    return _historial_out(entries, para_cliente=es_cliente)

# ── Diagnostic ───────────────────────────────────────────────────────────────
@router.put("/{ticket_id}/diagnostic", response_model=schemas.Ticket)
def update_diagnostic(
    ticket_id: int,
    data: schemas.TicketDiagnostic,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    ticket = ticket_o_404(db, ticket_id)
    old_diag = ticket.diagnostico
    new_diag = data.diagnostico   # obligatorio: antes, sin el campo se borraba el diagnóstico
    if old_diag != new_diag:
        log_event(db, ticket_id, current_user.id, models.EventoHistorial.CAMPO_EDITADO,
                  campo="diagnostico", val_ant=old_diag, val_nuevo=new_diag,
                  detalle="Diagnóstico técnico actualizado")
    ticket.diagnostico = new_diag
    ticket.fecha_actualizacion = utcnow()
    db.commit()
    db.refresh(ticket)
    return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)

# ── Clone ticket (Feature 11) ─────────────────────────────────────────────────
@router.post("/{ticket_id}/clone", response_model=schemas.Ticket)
def clone_ticket(
    ticket_id: int,
    payload: schemas.TicketClone,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    orig = ticket_o_404(db, ticket_id)

    # Por el alta normal: N° de RMA, SLA, garantía (de compra y de reparación),
    # prioridad automática y auditoría, igual que cualquier ticket nuevo
    datos = schemas.TicketCreate(
        producto_id=orig.producto_id, producto=orig.producto, numero_serie=orig.numero_serie or "",
        fecha_compra=orig.fecha_compra, descripcion=orig.descripcion or "",
        prioridad=orig.prioridad if orig.prioridad in ("Baja", "Alta", "Urgente") else None)
    clone = process_ticket_creation(db, datos, current_user, ip_address=request.client.host if request.client else None,
                                    cliente=orig.cliente,
                                    detalle_alta=f"Ticket creado como clon de {orig.numero_rma} por {current_user.nombre}")
    clone.clonado_de = orig.id
    if payload.relacionar and not clone.ticket_relacionado:
        clone.ticket_relacionado = orig.id
    for t in orig.tags:
        clone.tags.append(t)

    log_event(db, clone.id, current_user.id, models.EventoHistorial.TICKET_CLONADO,
              detalle=f"Clonado de {orig.numero_rma}")
    log_event(db, orig.id, current_user.id, models.EventoHistorial.TICKET_RELACIONADO,
              detalle=f"Clonado como {clone.numero_rma}")
    db.commit()
    db.refresh(clone)
    return schemas.Ticket.from_orm_with_tecnico(clone, current_user.id)

# ── Set/remove relation (Feature 11) ─────────────────────────────────────────
@router.patch("/{ticket_id}/relation", response_model=schemas.Ticket)
def set_ticket_relation(
    ticket_id: int,
    payload: schemas.TicketSetRelacion,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    ticket = ticket_o_404(db, ticket_id)
    nuevo = None
    if payload.ticket_relacionado_id is not None:
        nuevo = ticket_o_404(db, payload.ticket_relacionado_id)
        if nuevo.id == ticket.id:
            raise HTTPException(status_code=400, detail="Un ticket no se puede relacionar consigo mismo")
    anterior = ticket.relacionado
    ticket.ticket_relacionado = payload.ticket_relacionado_id
    tipo = models.EventoHistorial.TICKET_DESASOCIADO if nuevo is None else models.EventoHistorial.TICKET_RELACIONADO
    log_event(db, ticket_id, current_user.id, tipo,
              detalle=(f"Relacionado con {nuevo.numero_rma}" if nuevo
                       else f"Ya no está relacionado con {anterior.numero_rma}" if anterior else "Relación quitada"))
    db.commit()
    db.refresh(ticket)
    return schemas.Ticket.from_orm_with_tecnico(ticket, current_user.id)
