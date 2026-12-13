"""Costos históricos: costo unitario de cada movimiento de stock, foto diaria del
stock y la migración que completa lo que ya existía."""
import sqlite3
import uuid
from datetime import date

from alembic import command
from sqlalchemy import create_engine

from backend.app import database, models
from backend.app.services import costos
from test_migrations import _cfg


def _repuesto(client, admin, precio, stock=10, proveedor="Prov costos"):
    cod = f"C-{uuid.uuid4().hex[:6]}"
    r = client.post("/parts/", headers=admin, json={"nombre": f"Repuesto {cod}", "codigo": cod, "stock": stock,
                                                    "proveedor": proveedor, "precio": precio, "stock_minimo": 0})
    assert r.status_code == 201, r.text
    return r.json()


def _precio(client, admin, rep, precio):
    r = client.put(f"/parts/{rep['id']}", headers=admin, json={**rep, "precio": precio})
    assert r.status_code == 200, r.text


def _movs(repuesto_id):
    db = database.SessionLocal()
    try:
        return [(m.tipo, m.cantidad, m.costo_unitario) for m in
                db.query(models.StockMovimiento).filter_by(repuesto_id=repuesto_id).order_by(models.StockMovimiento.id)]
    finally:
        db.close()


def test_consumo_y_anulacion_conservan_el_costo_de_entonces(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    rep = _repuesto(client, admin, precio=1000)
    t = make_ticket(cli)
    assert client.post(f"/tickets/{t['id']}/parts", headers=admin,
                       json={"part_id": rep["id"], "cantidad": 2}).status_code == 200
    _precio(client, admin, rep, 1500)                     # sube el precio después del consumo
    consumo = [m for m in client.get("/stock/history", headers=admin, params={"repuesto_id": rep["id"]}).json()
               if m["tipo"] == "consumo"][0]
    assert client.post(f"/stock/history/{consumo['id']}/anular", headers=admin).status_code == 200
    r = client.post("/stock/reposicion", headers=admin, params={"repuesto_id": rep["id"], "cantidad": 3})
    assert r.status_code == 200
    movs = _movs(rep["id"])
    assert ("consumo", -2, 1000) in movs
    assert ("anulacion", 2, 1000) in movs                 # la anulación vuelve al costo del consumo, no al de hoy
    assert ("reposicion", 3, 1500) in movs


def test_recepcion_de_pedido_usa_el_precio_del_pedido(client, admin):
    prov = f"Prov {uuid.uuid4().hex[:5]}"
    rep = _repuesto(client, admin, precio=800, stock=0, proveedor=prov)
    p = client.post("/pedidos/", headers=admin, json={"proveedor": prov,
                    "items": [{"repuesto_id": rep["id"], "cantidad": 5}]})
    assert p.status_code in (200, 201), p.text
    p = p.json()
    client.post(f"/pedidos/{p['id']}/enviar", headers=admin, json={})
    _precio(client, admin, rep, 999)                      # cambia el precio de lista antes de que llegue
    item = p["items"][0]["id"]
    r = client.post(f"/pedidos/{p['id']}/recibir", headers=admin, json={"items": [{"item_id": item, "cantidad": 5}]})
    assert r.status_code == 200, r.text
    assert ("reposicion", 5, 800) in _movs(rep["id"])


def test_foto_diaria_del_stock_una_vez_por_dia(client, admin):
    rep = _repuesto(client, admin, precio=250, stock=7)
    dia = date(2031, 1, 15)
    db = database.SessionLocal()
    try:
        n = costos.foto_stock(db, dia)
        assert n >= 1
        assert costos.foto_stock(db, dia) == 0             # repetir el mismo día no duplica
        fila = db.query(models.StockDiario).filter_by(fecha=dia, repuesto_id=rep["id"]).one()
        assert (fila.stock, fila.costo_unitario) == (7, 250)
        assert db.query(models.StockDiario).filter_by(fecha=dia).count() == db.query(models.Repuesto).count()
    finally:
        db.query(models.StockDiario).filter_by(fecha=dia).delete()
        db.commit()
        db.close()


def test_migracion_0020_completa_costos_y_tarifas(tmp_path):
    db = tmp_path / "costos.db"
    url = f"sqlite:///{db}"
    command.upgrade(_cfg(url), "0019")
    c = sqlite3.connect(db)
    c.execute("insert into usuarios (id, username, nombre, rol, activo, token_version) values (1, 'a', 'A', 'administrador', 1, 0)")
    c.execute("insert into config_sistema (clave, valor) values ('tarifa_hora', '9000')")
    c.execute("insert into repuestos (id, nombre, codigo, stock, precio) values (1, 'Pantalla', 'P1', 5, 3000)")
    c.execute("insert into repuestos (id, nombre, codigo, stock, precio) values (2, 'Batería', 'B1', 5, 700)")
    c.execute("insert into pedidos_proveedor (id, proveedor, estado, fecha_creacion, creado_por) "
              "values (1, 'X', 'recibido', '2026-01-10 10:00:00', 1)")
    c.execute("insert into pedido_items (id, pedido_id, repuesto_id, cantidad, recibido, precio) values (1, 1, 1, 4, 4, 2000)")
    movs = [
        (1, 1, "reposicion", 4, "2026-01-12 10:00:00", 1, None),   # recepción del pedido → 2000
        (2, 1, "consumo", -1, "2026-01-05 10:00:00", None, None),  # antes del pedido → precio actual 3000
        (3, 1, "consumo", -1, "2026-02-01 10:00:00", None, None),  # después del pedido → 2000
        (4, 2, "consumo", -1, "2026-02-01 10:00:00", None, None),  # nunca pedido → 700
        (5, 1, "anulacion", 1, "2026-02-02 10:00:00", None, 3),    # anula el 3 → 2000
    ]
    for id_, rep, tipo, cant, fecha, item, anula in movs:
        c.execute("insert into stock_movimientos (id, repuesto_id, usuario_id, tipo, cantidad, fecha, pedido_item_id, "
                  "anula_id, anulado) values (?, ?, 1, ?, ?, ?, ?, ?, 0)", (id_, rep, tipo, cant, fecha, item, anula))
    c.execute("insert into tiempos_trabajo (usuario_id, inicio, fin, manual, editado) "
              "values (1, '2026-01-05 10:00:00', '2026-01-05 11:00:00', 0, 0)")
    c.commit(); c.close()

    command.upgrade(_cfg(url), "0020")
    c = sqlite3.connect(db)
    costo = dict(c.execute("select id, costo_unitario from stock_movimientos"))
    assert costo == {1: 2000, 2: 3000, 3: 2000, 4: 700, 5: 2000}
    assert c.execute("select tarifa_hora from tiempos_trabajo").fetchall() == [(9000,)]
    c.close()
    command.downgrade(_cfg(url), "0019")                    # y se puede volver atrás
    assert create_engine(url).connect().exec_driver_sql("select count(*) from stock_movimientos").scalar() == 5
