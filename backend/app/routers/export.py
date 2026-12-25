"""
export.py — CSV and XLSX export endpoints for all four main entities.
GET /export/{entidad}?formato=csv|xlsx   (tickets: acepta los filtros de la lista, ver services/filtros.py)
entidad: tickets | productos | repuestos | usuarios
         (English aliases accepted: users | products | parts — used by the admin panel)
"""
import io, csv
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from .. import database, models, auth
from ..services import filtros
from ..timeutils import now_local, utc_to_local


def _local(dt, fmt="%d/%m/%Y %H:%M"):
    """Fecha guardada en UTC → texto en la hora local del negocio (TIMEZONE)."""
    return utc_to_local(dt).strftime(fmt) if dt else ""

router = APIRouter(prefix="/export", tags=["export"])

ENTIDADES = {"tickets", "productos", "repuestos", "usuarios"}
ALIASES   = {"users": "usuarios", "products": "productos", "parts": "repuestos"}
FORMATOS  = {"csv", "xlsx"}


def _celda_segura(v):
    """Texto que empieza con = + - @ (o tab/CR) se exporta con un apóstrofo adelante:
    si no, Excel/LibreOffice lo toman como fórmula (p. ej. =HYPERLINK(...) en la
    descripción de un ticket)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _seguras(rows: list) -> list:
    return [[_celda_segura(v) for v in r] for r in rows]


def _to_xlsx(headers: list, rows: list, sheet_name: str, titulo: str = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name

    if titulo:
        ws.append([titulo])
        ws["A1"].font = Font(bold=True)
    # Header row
    ws.append(headers)
    for cell in ws[ws.max_row]:
        cell.font      = Font(bold=True, color="FFFFFF")
        cell.fill      = PatternFill("solid", fgColor="1D4ED8")
        cell.alignment = Alignment(horizontal="center")

    for row in _seguras(rows):
        ws.append(row)

    # Auto-width (approximate)
    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col[1 if titulo else 0:])
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 50)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _to_csv(headers: list, rows: list, titulo: str = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    if titulo:
        w.writerow([titulo])
    w.writerow(headers)
    w.writerows(_seguras(rows))
    return buf.getvalue()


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
                                joinedload(T.relacionado))
        items = filtros.aplicar(q, db, f, current_user).order_by(T.fecha_creacion.desc()).all()
        headers = ["ID", "RMA", "Producto", "Nº Serie", "Estado", "Prioridad",
                   "Cliente", "Técnico", "Garantía", "Descripción", "Diagnóstico",
                   "Transporte", "Tracking", "Clonado de", "Relacionado con",
                   "Fecha Creación", "Fecha Actualización", "Fecha Cierre"]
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
        headers = ["ID", "Código", "Nombre", "Proveedor", "Stock", "Precio de compra"]
        rows = [[r.id, r.codigo, r.nombre, r.proveedor, r.stock, r.precio] for r in items]
        filename = f"repuestos_{today}"

    # ── USUARIOS ───────────────────────────────────────────────────────────────
    else:
        if current_user.rol != models.UserRole.ADMINISTRADOR:
            raise HTTPException(status_code=403, detail="Solo administradores pueden exportar usuarios")
        items = db.query(models.Usuario).order_by(models.Usuario.rol, models.Usuario.nombre).all()
        headers = ["ID", "Usuario", "Nombre", "Email", "Rol", "Tipo Cliente", "Activo", "Fecha Creación"]
        rows = [[
            u.id, u.username, u.nombre, u.email, u.rol,
            u.tipo_cliente, "Sí" if u.activo else "No",
            _local(u.fecha_creacion, "%d/%m/%Y")
        ] for u in items]
        filename = f"usuarios_{today}"

    if formato == "xlsx":
        content     = _to_xlsx(headers, rows, entidad.capitalize())
        media_type  = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        disposition = f"attachment; filename={filename}.xlsx"
        return StreamingResponse(
            io.BytesIO(content),
            media_type=media_type,
            headers={"Content-Disposition": disposition}
        )
    else:
        # utf-8-sig adds a BOM so Excel opens accents (ñ, á…) correctly
        content     = _to_csv(headers, rows).encode("utf-8-sig")
        media_type  = "text/csv; charset=utf-8"
        disposition = f"attachment; filename={filename}.csv"
        return StreamingResponse(
            io.BytesIO(content),
            media_type=media_type,
            headers={"Content-Disposition": disposition}
        )
