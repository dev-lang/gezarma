"""
facturas_compra.py — Las facturas de cada pedido a proveedor. Es control interno: no lleva
vencimientos, pagos ni deuda.

Un pedido que llega en dos entregas tiene dos facturas. Las columnas factura_numero y
factura_fecha del pedido siguen con la última (las lee el feed); acá se mantienen al día.
"""
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models

TITULO = "Control interno: no es el Libro IVA"


def _clave(numero: str | None) -> str:
    return "".join((numero or "").split()).casefold()


def exigir_que_haya_llegado_algo(db: Session, pedido: models.PedidoProveedor) -> None:
    if not llego_algo(db, pedido):
        raise HTTPException(400, "Todavía no llegó nada de este pedido: la factura se carga al recibir la mercadería")


def llego_algo(db: Session, pedido: models.PedidoProveedor) -> bool:
    """¿Tuvo alguna recepción, aunque después se haya anulado o cancelado el pedido? Lo dicen los
    movimientos de stock: `recibido` vuelve a 0 al anular."""
    if pedido.estado in ("parcial", "recibido") or pedido.facturas or any(i.recibido for i in pedido.items):
        return True
    M = models.StockMovimiento
    return bool(db.query(M.id).filter(M.pedido_item_id.in_([i.id for i in pedido.items])).first())


def _al_dia(pedido: models.PedidoProveedor) -> None:
    ultima = pedido.facturas[-1] if pedido.facturas else None
    pedido.factura_numero = ultima.numero if ultima else None
    pedido.factura_fecha = datetime.combine(ultima.fecha, datetime.min.time()) if ultima and ultima.fecha else None


def _del_pedido(pedido: models.PedidoProveedor, numero: str):
    return next((f for f in pedido.facturas if _clave(f.numero) == _clave(numero)), None)


def agregar(pedido: models.PedidoProveedor, numero: str, fecha: date | None, total: float | None) -> models.PedidoFactura:
    """Si ese número ya está en el pedido, es la misma: solo se completa lo que le faltaba."""
    f = _del_pedido(pedido, numero)
    if f is None:
        f = models.PedidoFactura(numero=numero.strip(), fecha=fecha, total=total)
        pedido.facturas.append(f)
    else:
        f.fecha = f.fecha or fecha
        f.total = f.total if f.total is not None else total
    _al_dia(pedido)
    return f


def corregir(pedido: models.PedidoProveedor, f: models.PedidoFactura, numero: str, fecha: date, total: float | None) -> None:
    otra = _del_pedido(pedido, numero)
    if otra is not None and otra is not f:
        raise HTTPException(400, f"El pedido ya tiene la factura {otra.numero}")
    f.numero, f.fecha, f.total = numero.strip(), fecha, total
    _al_dia(pedido)


def quitar(pedido: models.PedidoProveedor, f: models.PedidoFactura) -> None:
    pedido.facturas.remove(f)
    _al_dia(pedido)


def _repetidas(db: Session) -> dict:
    """(proveedor, número) → los pedidos que la tienen."""
    F, P = models.PedidoFactura, models.PedidoProveedor
    donde: dict = {}
    for prov_id, prov, numero, pedido_id in db.query(P.proveedor_id, P.proveedor, F.numero, P.id).join(P, P.id == F.pedido_id).order_by(P.id):
        donde.setdefault((prov_id or prov, _clave(numero)), []).append(pedido_id)
    return donde


def en_otro_pedido(db: Session, f: models.PedidoFactura) -> str | None:
    """Puede ser una factura que cubre dos pedidos o un error: se avisa y se deja seguir."""
    db.flush()
    p = f.pedido
    otros = [i for i in _repetidas(db)[(p.proveedor_id or p.proveedor, _clave(f.numero))] if i != p.id]
    if not otros:
        return None
    return f"La factura {f.numero} de {p.proveedor} también está en el pedido {', '.join(map(str, otros))}"


def planilla(db: Session, desde: date, hasta: date) -> tuple[list, list]:
    """(encabezados, filas) por fecha de factura. Una sin fecha sale siempre, marcada."""
    F, P = models.PedidoFactura, models.PedidoProveedor
    donde = _repetidas(db)
    filas = []
    for f in (db.query(F).join(P, P.id == F.pedido_id).filter(F.fecha.is_(None) | F.fecha.between(desde, hasta))
              .order_by(F.fecha, F.id)):
        p, prov = f.pedido, f.pedido.proveedor_obj
        otros = [i for i in donde[(p.proveedor_id or p.proveedor, _clave(f.numero))] if i != p.id]
        notas = ([] if f.fecha else ["sin fecha"]) + ([f"repetida en el pedido {', '.join(map(str, otros))}"] if otros else [])
        filas.append([(prov.razon_social if prov else None) or p.proveedor, (prov.cuit if prov else None) or "",
                      (prov.condicion_pago if prov else None) or "", f.numero,
                      f.fecha.strftime("%d/%m/%Y") if f.fecha else "", f.total if f.total is not None else "", p.id, "; ".join(notas)])
    return ["Proveedor", "CUIT", "Condición de pago", "Factura", "Fecha", "Total", "Pedido", "Observaciones"], filas
