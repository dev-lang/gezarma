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
        assert db.query(models.PedidoFactura).join(models.PedidoProveedor).filter(models.PedidoProveedor.demo.is_(True)).count() >= 2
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


def test_datos_de_ejemplo_en_json_coherentes():
    """Los datos de ejemplo salen de datos_demo/*.json: cada repuesto apunta a un proveedor
    que existe y cada categoría de producto tiene repuestos que usar."""
    from backend.app.services import datos_demo, rubros
    h = datos_demo.cargar("historia")
    proveedores = {p["nombre"] for p in h["proveedores"]}
    assert all(r["proveedor"] in proveedores for r in h["repuestos"])
    usadas = {c for r in h["repuestos"] for c in r["se_usa_en"]}
    assert {p["categoria"] for p in h["productos"]} <= usadas
    assert all(c["tipo"] in ("persona", "empresa") for c in h["clientes"])
    b = datos_demo.cargar("base")
    assert set(b["rubros"]) == set(rubros.RUBROS)
    assert all(c["tipo"] in ("persona", "empresa") for c in b["clientes"])
