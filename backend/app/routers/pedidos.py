"""
pedidos.py — Pedidos de repuestos a proveedores (solo administradores).
"""
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ajustes, auth, database, idiomas, models
from ..services import auditoria, documentos, email, facturas_compra, pedidos
from ..timeutils import iso_utc, utc_to_local, utcnow

router = APIRouter(prefix="/pedidos", tags=["pedidos"])
ADMIN = auth.check_role([models.UserRole.ADMINISTRADOR])


class ItemIn(BaseModel):
    repuesto_id: int
    cantidad:    int


class PedidoIn(BaseModel):
    proveedor:    str = Field("", max_length=120)
    proveedor_id: Optional[int] = None
    notas:     str = Field("", max_length=1000)
    items:     List[ItemIn]


class DesdeSugeridosIn(BaseModel):
    proveedores: Optional[List[str]] = None   # None = todos


class EnviarIn(BaseModel):
    email: str = ""   # si se carga, se le manda el pedido (PDF + CSV) al proveedor


class RecepcionItem(BaseModel):
    item_id:  int
    cantidad: int
    precio:   Optional[float] = None   # costo unitario de la factura; vacío = sin confirmar
    del_pedido: bool = False           # vino al precio del pedido: no se convierte


class RecibirIn(BaseModel):
    items: List[RecepcionItem]
    factura_numero:    str = Field("", max_length=60)
    factura_fecha:     Optional[date] = None
    factura_total:     Optional[float] = Field(None, ge=0)
    factura_con_iva:   Optional[bool] = None     # None = como los precios del taller
    actualizar_precio: bool = False


class FacturaIn(BaseModel):
    numero: str = Field(..., max_length=60)
    fecha:  Optional[date] = None
    total:  Optional[float] = Field(None, ge=0)


def _out(db: Session, p: models.PedidoProveedor, aviso: str | None = None) -> dict:
    prov = p.proveedor_obj
    return {
        "id": p.id, "proveedor": p.proveedor, "estado": p.estado, "notas": p.notas,
        "proveedor_id": p.proveedor_id,
        "proveedor_email": prov.email if prov else None,
        "condicion_pago": prov.condicion_pago if prov else None,
        "demora_dias": prov.demora_dias if prov else None,
        "factura_numero": p.factura_numero,
        "factura_fecha": p.factura_fecha.date().isoformat() if p.factura_fecha else None,
        "facturas": [{"id": f.id, "numero": f.numero, "fecha": f.fecha.isoformat() if f.fecha else None, "total": f.total}
                     for f in p.facturas],
        "puede_facturar": facturas_compra.llego_algo(db, p), "aviso_factura": aviso,
        "fecha_creacion": iso_utc(p.fecha_creacion), "fecha_envio": iso_utc(p.fecha_envio) if p.fecha_envio else None,
        "fecha_recepcion": iso_utc(p.fecha_recepcion) if p.fecha_recepcion else None,
        "creado_por": p.usuario.nombre if p.usuario else None,
        "items": [{"id": i.id, "repuesto_id": i.repuesto_id, "nombre": i.repuesto.nombre, "codigo": i.repuesto.codigo,
                   "stock": i.repuesto.stock, "cantidad": i.cantidad, "recibido": i.recibido,
                   "pendiente": pedidos.pendiente_de(i), "precio": i.precio,
                   "precio_real": i.precio_real} for i in p.items],
        "unidades": sum(i.cantidad for i in p.items),
        "costo_estimado": round(sum(i.cantidad * (i.precio or 0) for i in p.items), 2),
    }


def _pedido(db: Session, pedido_id: int) -> models.PedidoProveedor:
    p = db.query(models.PedidoProveedor).filter_by(id=pedido_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    return p


@router.get("/sugeridos")
def sugeridos(db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    return pedidos.sugeridos(db)


@router.post("/desde-sugeridos")
def desde_sugeridos(data: DesdeSugeridosIn, db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    """Un borrador por proveedor con los repuestos sugeridos."""
    creados = []
    for g in pedidos.sugeridos(db):
        if data.proveedores is not None and g["proveedor"] not in data.proveedores:
            continue
        creados.append(pedidos.crear(db, g["proveedor"], g["items"], "", u))
    if not creados:
        raise HTTPException(status_code=400, detail="No hay repuestos para pedir")
    db.commit()
    return [_out(db, p) for p in creados]


@router.get("/")
def listar(estado: Optional[str] = Query(None), db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    q = db.query(models.PedidoProveedor)
    if estado == "abiertos":
        q = q.filter(models.PedidoProveedor.estado.in_(pedidos.ABIERTOS))
    elif estado:
        q = q.filter(models.PedidoProveedor.estado == estado)
    return [_out(db, p) for p in q.order_by(models.PedidoProveedor.id.desc()).limit(200).all()]


@router.post("/")
def crear(data: PedidoIn, db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    p = pedidos.crear(db, data.proveedor, [i.model_dump() for i in data.items], data.notas, u, data.proveedor_id)
    db.commit()
    return _out(db, p)


@router.get("/{pedido_id}")
def ver(pedido_id: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    return _out(db, _pedido(db, pedido_id))


@router.put("/{pedido_id}")
def editar(pedido_id: int, data: PedidoIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _pedido(db, pedido_id)
    if p.estado != "borrador":
        raise HTTPException(status_code=400, detail="Solo se edita un pedido en borrador")
    pedidos.elegir_proveedor(db, p, data.proveedor, data.proveedor_id)
    p.notas = data.notas.strip() or None
    pedidos.cargar_items(db, p, [i.model_dump() for i in data.items])
    db.commit()
    return _out(db, p)


def _html(db: Session, p: models.PedidoProveedor, imprimir: bool) -> str:
    ctx = {"empresa": ajustes.get(db, "empresa_nombre") or "GEZARMA",
           "empresa_datos": [l for l in (ajustes.get(db, "empresa_datos") or "").splitlines() if l.strip()],
           "t": {"numero_rma": f"Pedido N° {p.id:05d}"}, "hoy": utc_to_local(utcnow()).strftime("%d/%m/%Y %H:%M"),
           "pedido": p, "fecha": utc_to_local(p.fecha_envio or p.fecha_creacion).strftime("%d/%m/%Y")}
    # A un proveedor: en el idioma del taller
    idioma = idiomas.de_usuario(db, None)
    ctx["t"]["numero_rma"] = idiomas.tr(ctx["t"]["numero_rma"], idioma)
    html = documentos._env.get_template("pedido.html").render(**ctx, titulo=idiomas.tr("Pedido de repuestos", idioma),
                                                              imprimir=imprimir)
    return idiomas.traducir_html(html, idioma)


@router.get("/{pedido_id}/pdf")
def pdf(pedido_id: int, formato: Optional[str] = Query(None, pattern="^(pdf|html)$"),
        db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _pedido(db, pedido_id)
    if (formato or ("pdf" if ajustes.get(db, "pdf_modo") == "servidor" else "html")) == "html":
        return HTMLResponse(_html(db, p, True))
    return Response(documentos.render_pdf(_html(db, p, False)), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="pedido-{p.id:05d}.pdf"'})


@router.get("/{pedido_id}/csv")
def csv(pedido_id: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _pedido(db, pedido_id)
    return Response(pedidos.csv_de(p), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="pedido-{p.id:05d}.csv"'})


@router.post("/{pedido_id}/enviar")
def enviar(pedido_id: int, data: EnviarIn, db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    """Marca el pedido como enviado. Con un email, se lo manda al proveedor (y si falla, no se marca)."""
    p = _pedido(db, pedido_id)
    if p.estado != "borrador":
        raise HTTPException(status_code=400, detail="El pedido ya fue enviado")
    p.fecha_envio = utcnow()
    destino = data.email.strip()
    if destino:
        if "@" not in destino:
            raise HTTPException(status_code=400, detail="Email inválido")
        if not ajustes.get(db, "email_activo"):
            raise HTTPException(status_code=400, detail="El envío de emails está desactivado (Ajustes → Email).")
        empresa = ajustes.get(db, "empresa_nombre") or "GEZARMA"
        try:
            email.enviar(db, [destino], f"Pedido de repuestos N° {p.id:05d} — {empresa}", "Pedido de repuestos",
                         [f"Hola {p.proveedor},",
                          f"Les enviamos el pedido N° {p.id:05d} ({sum(i.cantidad for i in p.items)} unidades). "
                          "Va adjunto en PDF y en CSV.",
                          *( [f"Notas: {p.notas}"] if p.notas else [] ),
                          "Por favor, confirmen disponibilidad y plazo de entrega. ¡Gracias!"],
                         adjuntos=[(f"pedido-{p.id:05d}.pdf", documentos.render_pdf(_html(db, p, False)), "application/pdf"),
                                   (f"pedido-{p.id:05d}.csv", pedidos.csv_de(p), "text/csv")])
        except email.ErrorEmail as e:
            db.rollback()
            raise HTTPException(status_code=400, detail=f"No se pudo mandar el mail: {e}")
        if p.proveedor_obj is not None and not p.proveedor_obj.email:
            p.proveedor_obj.email = destino        # queda en la ficha para la próxima
    p.estado = "enviado"
    db.commit()
    return _out(db, p)


@router.post("/{pedido_id}/recibir")
def recibir(pedido_id: int, data: RecibirIn, db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    """Registra lo que llegó (todo o una parte) y lo suma al stock."""
    p = _pedido(db, pedido_id)
    database.bloquear(db, p)
    numero = data.factura_numero.strip()
    factura = facturas_compra.agregar(p, numero, data.factura_fecha, data.factura_total) if numero else None
    pedidos.recibir(db, p, {i.item_id: i.cantidad for i in data.items}, u,
                    precios={i.item_id: i.precio for i in data.items},
                    factura_con_iva=data.factura_con_iva, actualizar_precio=data.actualizar_precio,
                    del_pedido={i.item_id for i in data.items if i.del_pedido}, factura=factura.numero if factura else "")
    aviso = facturas_compra.en_otro_pedido(db, factura) if factura else None
    db.commit()
    return _out(db, p, aviso)


@router.post("/{pedido_id}/cancelar")
def cancelar(pedido_id: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    """Cancela el pedido (lo ya recibido queda en el stock)."""
    p = _pedido(db, pedido_id)
    if p.estado in ("recibido", "cancelado"):
        raise HTTPException(status_code=400, detail=f"El pedido ya está {p.estado}")
    p.estado = "cancelado"
    db.commit()
    return _out(db, p)


# ── Facturas ─────────────────────────────────────────────────────────────────
# Sin recibir mercadería ni tocar stock: la que llega después, corregir una o quitarla.

def _factura(p: models.PedidoProveedor, factura_id: int) -> models.PedidoFactura:
    f = next((f for f in p.facturas if f.id == factura_id), None)
    if f is None:
        raise HTTPException(status_code=404, detail="Factura no encontrada")
    return f


def _revisar(data: FacturaIn) -> None:
    if not data.numero.strip():
        raise HTTPException(status_code=400, detail="Falta el número de la factura")
    if data.fecha is None:
        raise HTTPException(status_code=400, detail="Falta la fecha de la factura")


@router.post("/{pedido_id}/facturas")
def agregar_factura(pedido_id: int, data: FacturaIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _pedido(db, pedido_id)
    database.bloquear(db, p)
    facturas_compra.exigir_que_haya_llegado_algo(db, p)
    _revisar(data)
    aviso = facturas_compra.en_otro_pedido(db, facturas_compra.agregar(p, data.numero, data.fecha, data.total))
    db.commit()
    return _out(db, p, aviso)


@router.put("/{pedido_id}/facturas/{factura_id}")
def corregir_factura(pedido_id: int, factura_id: int, data: FacturaIn, db: Session = Depends(database.get_db),
                     _: models.Usuario = Depends(ADMIN)):
    p = _pedido(db, pedido_id)
    database.bloquear(db, p)
    f = _factura(p, factura_id)
    _revisar(data)
    facturas_compra.corregir(p, f, data.numero, data.fecha, data.total)
    aviso = facturas_compra.en_otro_pedido(db, f)
    db.commit()
    return _out(db, p, aviso)


@router.delete("/{pedido_id}/facturas/{factura_id}")
def quitar_factura(pedido_id: int, factura_id: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _pedido(db, pedido_id)
    database.bloquear(db, p)
    facturas_compra.quitar(p, _factura(p, factura_id))
    db.commit()
    return _out(db, p)


@router.get("/facturas/exportar")
def exportar_facturas(desde: date, hasta: date, formato: str = Query("xlsx", pattern="^(csv|xlsx)$"),
                      db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    """La planilla de facturas de compra del período, por fecha de factura."""
    from ..services import planillas
    if desde > hasta:
        raise HTTPException(status_code=400, detail="La fecha «desde» es posterior a «hasta»")
    cab, filas = facturas_compra.planilla(db, desde, hasta)
    auditoria.exporto(db, u, "facturas_compra", formato, len(filas), {"desde": desde, "hasta": hasta})
    nombre = f"facturas-compra-{desde}-a-{hasta}"
    if formato == "csv":
        return Response(planillas.a_csv(cab, filas, facturas_compra.TITULO).encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}.csv"'})
    return Response(planillas.a_xlsx(cab, filas, "Facturas de compra", facturas_compra.TITULO),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}.xlsx"'})
