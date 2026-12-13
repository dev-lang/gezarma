"""Historia de ejemplo para informes: carga meses de datos coherentes y se borra
con «Borrar datos de ejemplo»."""
from datetime import timedelta

from backend.app import database, models
from backend.app.services import demo_historia, setup
from backend.app.timeutils import utcnow


def test_historia_coherente_y_se_borra(client, admin, monkeypatch):
    monkeypatch.setattr(setup, "hay_tickets_reales", lambda db: False)
    db = database.SessionLocal()
    try:
        yo = db.query(models.Usuario).filter_by(username="admin").first()
        r = demo_historia.crear(db, yo, meses=3)
        db.commit()
        assert r["pedidos"] >= 6 and r["tickets"] >= 40 and r["presupuestos_aprobados"] >= 15 and r["fotos_de_stock"] > 0
        hace = utcnow() - timedelta(days=60)
        assert db.query(models.PedidoProveedor).filter(models.PedidoProveedor.demo.is_(True),
                                                       models.PedidoProveedor.fecha_creacion < hace).count() >= 2
        # El stock final de cada repuesto coincide con la foto de hoy y con sus movimientos
        for rep in db.query(models.Repuesto).filter(models.Repuesto.codigo.like("EJ-%")):
            ultimo = db.query(models.StockDiario).filter_by(repuesto_id=rep.id).order_by(models.StockDiario.fecha.desc()).first()
            assert ultimo.stock == rep.stock, rep.codigo
        # Hay precios reales distintos del pedido y costos guardados
        assert db.query(models.PedidoItem).filter(models.PedidoItem.precio_real.isnot(None),
                                                  models.PedidoItem.precio_real != models.PedidoItem.precio).count() > 0
        assert db.query(models.StockMovimiento).filter(models.StockMovimiento.tipo == "consumo",
                                                       models.StockMovimiento.costo_unitario.is_(None)).count() == 0
    finally:
        db.close()
    # Se ve en el feed y no se puede cargar dos veces
    assert client.post("/setup/demo/historia", headers=admin).status_code == 400
    # Se borra con los datos de ejemplo
    assert client.delete("/setup/demo", headers=admin).status_code == 200
    db = database.SessionLocal()
    try:
        assert db.query(models.PedidoProveedor).filter(models.PedidoProveedor.demo.is_(True)).count() == 0
        assert db.query(models.Repuesto).filter(models.Repuesto.codigo == "EJ-PAN-61").count() == 0
        assert db.query(models.Ticket).filter(models.Ticket.demo.is_(True)).count() == 0
    finally:
        db.close()
