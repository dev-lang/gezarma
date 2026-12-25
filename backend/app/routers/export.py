"""
export.py — CSV and XLSX export endpoints for all four main entities.
GET /export/{entidad}?formato=csv|xlsx   (tickets: acepta los filtros de la lista, ver services/filtros.py)
entidad: tickets | productos | repuestos | usuarios
         (English aliases accepted: users | products | parts — used by the admin panel)
"""
import io
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from .. import database, models, auth
from ..services import filtros, planillas
from ..timeutils import now_local, utc_to_local


def _local(dt):
    """Fecha guardada en UTC → en la hora local del negocio (TIMEZONE)."""
    return utc_to_local(dt) if dt else None

router = APIRouter(prefix="/export", tags=["export"])

ENTIDADES = {"tickets", "productos", "repuestos", "usuarios"}
ALIASES   = {"users": "usuarios", "products": "productos", "parts": "repuestos"}
FORMATOS  = {"csv", "xlsx"}


@router.get("/{entidad}")
def export_data(
    entidad: str,
    formato: str = Query("csv", pattern="^(csv|xlsx)$"),
    f: filtros.Filtros = Depends(filtros.desde_query),
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    entidad = ALIASES.get(entidad, entidad)
    if entidad not in ENTIDADES:
        raise HTTPException(status_code=404, detail=f"Entidad inválida. Opciones: {sorted(ENTIDADES)}")

    today = now_local().strftime("%Y-%m-%d")

    # ── TICKETS ────────────────────────────────────────────────────────────────
    if entidad == "tickets":
        from sqlalchemy.orm import joinedload
        T = models.Ticket
        q = db.query(T).options(joinedload(T.cliente), joinedload(T.tecnico), joinedload(T.origen),
                                joinedload(T.relacionado), joinedload(T.producto_obj))
        items = filtros.aplicar(q, db, f, current_user).order_by(T.fecha_creacion.desc()).all()
        headers = ["ID", "RMA", "Producto", "Nº Serie", "Estado", "Prioridad",
                   "Cliente", "Técnico", "Garantía", "Descripción", "Diagnóstico",
                   "Transporte", "Tracking", "Clonado de", "Relacionado con",
                   "Fecha Creación", "Fecha Actualización", "Fecha Cierre", "Categoría"]
        rows = []
        for t in items:
            rows.append([
                t.id, t.numero_rma, t.producto or "", t.numero_serie,
                t.estado, t.prioridad,
                t.cliente.nombre  if t.cliente  else "",
                t.tecnico.nombre  if t.tecnico  else "",
                "Sí" if t.en_garantia else "No",
                t.descripcion or "",
                t.diagnostico or "",
                t.empresa_transporte or "", t.tracking_number or "",
                t.origen.numero_rma    if t.origen     else "",
                t.relacionado.numero_rma if t.relacionado else "",
                _local(t.fecha_creacion),
                _local(t.fecha_actualizacion),
                _local(t.fecha_cierre),
                (t.producto_obj.categoria or "") if t.producto_obj else "",
            ])
        filename = f"tickets_rma_{today}"

    # ── PRODUCTOS ──────────────────────────────────────────────────────────────
    elif entidad == "productos":
        items = db.query(models.Producto).order_by(models.Producto.marca).all()
        headers = ["ID", "Marca", "Modelo", "Categoría", "Garantía (meses)", "Nº de Parte"]
        rows = [[p.id, p.marca, p.modelo, p.categoria,
                 p.periodo_garantia_meses, p.numero_parte or ""] for p in items]
        filename = f"productos_{today}"

    # ── REPUESTOS ──────────────────────────────────────────────────────────────
    elif entidad == "repuestos":
        items = db.query(models.Repuesto).order_by(models.Repuesto.nombre).all()
        headers = ["ID", "Código", "Nombre", "Proveedor", "Stock", "Precio de compra", "Categoría", "Stock mínimo", "Ubicación"]
        rows = [[r.id, r.codigo, r.nombre, r.proveedor, r.stock, r.precio,
                 r.categoria or "", r.stock_minimo, r.ubicacion_ruta or ""] for r in items]
        filename = f"repuestos_{today}"

    # ── USUARIOS ───────────────────────────────────────────────────────────────
    else:
        if current_user.rol != models.UserRole.ADMINISTRADOR:
            raise HTTPException(status_code=403, detail="Solo administradores pueden exportar usuarios")
        items = db.query(models.Usuario).order_by(models.Usuario.rol, models.Usuario.nombre).all()
        headers = ["ID", "Usuario", "Nombre", "Email", "Rol", "Tipo Cliente", "Activo", "Fecha Creación", "Teléfono"]
        rows = [[
            u.id, u.username, u.nombre, u.email, u.rol,
            u.tipo_cliente, "Sí" if u.activo else "No",
            _local(u.fecha_creacion).date() if u.fecha_creacion else None,
            u.telefono or "",
        ] for u in items]
        filename = f"usuarios_{today}"

    if formato == "xlsx":
        content     = planillas.a_xlsx(headers, rows, entidad.capitalize())
        media_type  = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        disposition = f"attachment; filename={filename}.xlsx"
        return StreamingResponse(
            io.BytesIO(content),
            media_type=media_type,
            headers={"Content-Disposition": disposition}
        )
    else:
        # utf-8-sig adds a BOM so Excel opens accents (ñ, á…) correctly
        content     = planillas.a_csv(headers, rows).encode("utf-8-sig")
        media_type  = "text/csv; charset=utf-8"
        disposition = f"attachment; filename={filename}.csv"
        return StreamingResponse(
            io.BytesIO(content),
            media_type=media_type,
            headers={"Content-Disposition": disposition}
        )
