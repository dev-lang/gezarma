"""
costos.py — Costos guardados en el momento, para que los informes (y Power BI)
valoricen el pasado a los precios de entonces y no a los de hoy.

- Cada movimiento de stock guarda su costo unitario: el precio del pedido si es
  una recepción, el del movimiento anulado si es una anulación, y si no, el
  precio del repuesto en ese momento.
- Cada tramo de trabajo guarda la tarifa por hora vigente al cargarlo.
- Una vez por día se guarda una foto del stock (cantidad y costo de cada repuesto).

Los dos primeros se completan en un evento `before_flush`, así valen para todos
los lugares que crean movimientos o tramos (consumo, anulación, recepción de
pedidos, ajustes, importación, cronómetro, carga manual…) sin tocar cada uno.
"""
from sqlalchemy import Date, event, func, insert, literal, select
from sqlalchemy.orm import Session

from .. import ajustes, models

def _costo_movimiento(db: Session, mov: models.StockMovimiento):
    if mov.pedido_item_id:
        item = mov.pedido_item or db.get(models.PedidoItem, mov.pedido_item_id)
        if item is not None and item.precio is not None:
            return item.precio
    if mov.anula_id:
        original = db.get(models.StockMovimiento, mov.anula_id)
        if original is not None and original.costo_unitario is not None:
            return original.costo_unitario
    repuesto = mov.repuesto or (db.get(models.Repuesto, mov.repuesto_id) if mov.repuesto_id else None)
    return repuesto.precio if repuesto is not None else None


@event.listens_for(Session, "before_flush")
def _completar_costos(db: Session, _contexto, _instancias) -> None:
    nuevos = [o for o in db.new if isinstance(o, (models.StockMovimiento, models.TiempoTrabajo))]
    if not nuevos:
        return
    with db.no_autoflush:
        tarifa = None
        for o in nuevos:
            if isinstance(o, models.StockMovimiento):
                if o.costo_unitario is None:
                    o.costo_unitario = _costo_movimiento(db, o)
            elif o.tarifa_hora is None:
                if tarifa is None:
                    tarifa = float(ajustes.get(db, "tarifa_hora") or 0)
                o.tarifa_hora = tarifa or None


def tarifa_de(db: Session, r: models.TiempoTrabajo, actual=None) -> float:
    """La tarifa guardada en el tramo; si es un registro viejo sin tarifa, la actual."""
    if r.tarifa_hora is not None:
        return r.tarifa_hora
    return float(actual if actual is not None else ajustes.get(db, "tarifa_hora") or 0)


def costo_tramos(db: Session, tramos) -> float | None:
    """Costo de mano de obra de [(registro, minutos)], cada uno con su tarifa.
    None si no hay tarifa (ni en Ajustes ni en los tramos)."""
    actual = float(ajustes.get(db, "tarifa_hora") or 0)
    total, con_tarifa = 0.0, actual > 0
    for r, minutos in tramos:
        t = tarifa_de(db, r, actual)
        if t:
            con_tarifa = True
            total += minutos / 60 * t
    return round(total, 2) if con_tarifa else None


def foto_stock(db: Session, fecha=None) -> int:
    """Guarda el stock de hoy de cada repuesto (una vez por día; si ya está, no hace
    nada). Devuelve cuántos repuestos se guardaron."""
    from .horas import hoy
    fecha = fecha or hoy()
    if db.query(models.StockDiario.id).filter_by(fecha=fecha).first():
        return 0
    R = models.Repuesto
    resultado = db.execute(insert(models.StockDiario).from_select(
        ["repuesto_id", "stock", "costo_unitario", "fecha"],
        select(R.id, func.coalesce(R.stock, 0), R.precio, literal(fecha, Date))))
    db.commit()
    return resultado.rowcount or 0
