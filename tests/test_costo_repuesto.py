"""El costo de un repuesto es el que se pagó: recepción, anulación, importación y feed."""
import base64
import io
import uuid
from datetime import datetime

import pytest

from backend.app import database, models
from backend.app.services import importacion


@pytest.fixture
def pedido(client, admin):
    """Un pedido enviado de un repuesto a 100. Devuelve un armador de pasos."""
    prov, cod = f"Prov {uuid.uuid4().hex[:5]}", f"C-{uuid.uuid4().hex[:6]}"
    rep = client.post("/parts/", headers=admin, json={"nombre": cod, "codigo": cod, "stock": 0, "proveedor": prov, "precio": 100}).json()
    p = client.post("/pedidos/", headers=admin, json={"proveedor": prov, "items": [{"repuesto_id": rep["id"], "cantidad": 50}]}).json()
    client.post(f"/pedidos/{p['id']}/enviar", headers=admin, json={})

    class P:
        id, item, repuesto = p["id"], p["items"][0]["id"], rep["id"]

        def recibir(self, cantidad=1, **q):
            linea = {k: q.pop(k) for k in ("precio", "del_pedido") if k in q}
            r = client.post(f"/pedidos/{p['id']}/recibir", headers=admin,
                            json={"items": [{"item_id": self.item, "cantidad": cantidad, **linea}], **q})
            assert r.status_code == 200, r.text
            return r.json()["items"][0]

        def real(self):
            return client.get(f"/pedidos/{p['id']}", headers=admin).json()["items"][0]["precio_real"]

        def ficha(self):
            return next(x for x in client.get("/parts/", headers=admin).json() if x["id"] == rep["id"])

        def catalogo(self):
            return self.ficha()["precio"]

        def anular_ultima(self):
            m = next(m for m in client.get("/stock/history", headers=admin, params={"repuesto_id": rep["id"]}).json()
                     if m["tipo"] == "reposicion" and not m["anulado"])
            r = client.post(f"/stock/history/{m['id']}/anular", headers=admin)
            assert r.status_code == 200, r.text
            return r.json()

        def feed(self):
            token = client.post("/bi/tokens", headers=admin, json={"nombre": "x"}).json()["token"]
            h = {"Authorization": "Basic " + base64.b64encode(f"x:{token}".encode()).decode()}
            return next(i for i in client.get("/bi/v1/pedido_items", headers=h).json()["value"] if i["id"] == self.item)
    return P()


# ── Recepción ────────────────────────────────────────────────────────────────

def test_sin_precio_no_confirma_nada(pedido):
    antes = pedido.ficha()
    i = pedido.recibir(5, factura_con_iva=False, actualizar_precio=True)
    assert i["precio_real"] is None and pedido.ficha()["precio"] == antes["precio"] == 100
    assert pedido.ficha()["precio_fecha"] == antes["precio_fecha"]


def test_el_boton_usa_el_precio_del_pedido_sin_convertir(pedido):
    for con_iva in (False, True):
        i = pedido.recibir(1, del_pedido=True, factura_con_iva=con_iva, actualizar_precio=True)
        assert i["precio_real"] == 100 == pedido.catalogo()
    # Un renglón corregido a mano se convierte según el selector
    assert pedido.recibir(1, precio=200, factura_con_iva=False)["precio_real"] == 242


def test_un_item_sin_precio_de_pedido_queda_sin_confirmar(pedido):
    db = database.SessionLocal()
    db.query(models.PedidoItem).filter_by(id=pedido.item).update({"precio": None})
    db.commit()
    db.close()
    assert pedido.recibir(1, del_pedido=True, actualizar_precio=True)["precio_real"] is None and pedido.catalogo() == 100
    pedido.anular_ultima()
    assert pedido.real() is None            # el costo que se completó con el catálogo no es uno confirmado


# ── Anular una recepción ─────────────────────────────────────────────────────

def test_anular_vuelve_al_costo_anterior(pedido):
    pedido.recibir(2, precio=150)
    pedido.recibir(3, precio=1500)
    assert pedido.real() == 1500
    pedido.anular_ultima()
    assert pedido.real() == 150
    pedido.anular_ultima()
    assert pedido.real() is None


def test_si_el_catalogo_quedo_con_el_precio_anulado_lo_ofrece(client, admin, pedido):
    pedido.recibir(1, precio=150, actualizar_precio=True)
    pedido.recibir(1, precio=1500, actualizar_precio=True)
    r = pedido.anular_ultima()
    assert r["precio_catalogo"] == {"repuesto_id": pedido.repuesto, "actual": 1500, "sugerido": 150}
    assert pedido.catalogo() == 1500        # avisa, no lo cambia solo
    client.put(f"/parts/{pedido.repuesto}/precio", headers=admin, json={"precio": 150})
    assert pedido.catalogo() == 150
    r = pedido.anular_ultima()
    assert r["precio_catalogo"]["sugerido"] == 100
    pedido.recibir(1, precio=130)           # sin tocar el catálogo no hay nada que ofrecer
    assert pedido.anular_ultima()["precio_catalogo"] is None


# ── La fecha del precio ──────────────────────────────────────────────────────

def test_la_fecha_cambia_al_escribir_o_confirmar_el_precio(client, admin, pedido):
    def envejecer():
        db = database.SessionLocal()
        db.query(models.Repuesto).filter_by(id=pedido.repuesto).update({"precio_fecha": datetime(2026, 1, 2)})
        db.commit()
        db.close()

    def vieja():
        return pedido.ficha()["precio_fecha"].startswith("2026-01-02")
    f = pedido.ficha()
    datos = {k: f[k] for k in ("nombre", "codigo", "proveedor", "categoria", "stock_minimo")}
    envejecer()
    r = client.put(f"/parts/{pedido.repuesto}", headers=admin, json={**datos, "stock_minimo": 3})
    assert r.status_code == 200 and vieja() and pedido.catalogo() == 100       # editar otra cosa no toca el precio
    pedido.recibir(1)
    assert vieja()
    pedido.recibir(1, del_pedido=True, actualizar_precio=True)
    assert not vieja()                                                          # confirmarlo cuenta, aunque sea el mismo
    envejecer()
    client.put(f"/parts/{pedido.repuesto}", headers=admin, json={**datos, "precio": 100})
    assert not vieja()


def test_un_repuesto_viejo_no_inventa_fecha(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, text
    from test_migrations import _cfg
    url = f"sqlite:///{tmp_path / 'v.db'}"
    command.upgrade(_cfg(url), "0027")
    with create_engine(url).begin() as c:
        c.execute(text("insert into repuestos (nombre, codigo, precio, stock, stock_minimo) values ('x', 'x', 5, 1, 0)"))
    command.upgrade(_cfg(url), "0028")
    with create_engine(url).begin() as c:
        assert c.execute(text("select precio, precio_fecha from repuestos")).one() == (5, None)


# ── Importar ─────────────────────────────────────────────────────────────────

def _analizar(client, admin, filas):
    from openpyxl import Workbook
    wb = Workbook()
    for f in filas:
        wb.active.append(f)
    b = io.BytesIO()
    wb.save(b)
    r = client.post("/importar/repuestos/vista-previa", headers=admin, files={"archivo": ("a.xlsx", b.getvalue())})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("encabezados, celdas", [
    (["Costo", "Precio de venta"], [50, 90]), (["Precio de venta", "Costo"], [90, 50]), (["Precio", "Costo"], [90, 50]),
    (["Precio de compra"], [50]), (["Precio costo", "Precio"], [50, 90]), (["Precio"], [50])])
def test_al_importar_gana_el_costo(client, admin, encabezados, celdas):
    v = _analizar(client, admin, [["Código", "Nombre", *encabezados], [f"I-{uuid.uuid4().hex[:6]}", "x", *celdas]])
    assert v["filas"][0]["datos"]["precio"] == 50 and v["columnas"][-1] == "Precio de compra"
    assert v["precio_venta"] == ("Precio de venta" in encabezados)


def test_el_precio_de_venta_no_se_toma_solo_y_dice_por_que(client, admin):
    v = _analizar(client, admin, [["Código", "Nombre", "Precio de venta"], [f"I-{uuid.uuid4().hex[:6]}", "x", 90]])
    assert "precio" not in v["filas"][0]["datos"] and v["ignoradas"] == ["Precio de venta"] and v["precio_venta"] is True


def test_importar_otra_cosa_no_renueva_la_fecha_del_precio(client, admin, pedido):
    db = database.SessionLocal()
    rep = db.get(models.Repuesto, pedido.repuesto)
    rep.precio_fecha = datetime(2026, 1, 2)
    db.commit()
    u = db.query(models.Usuario).filter_by(username="admin").one()
    filas = lambda precio: importacion.Planilla([(1, ["Código", "Nombre", "Precio", "Stock mínimo"]), (2, [rep.codigo, rep.nombre, precio, precio])])
    importacion.aplicar(db, importacion.analizar(db, "repuestos", filas(100)), u, "a.xlsx")
    db.refresh(rep)
    assert rep.stock_minimo == 100 and rep.precio_fecha == datetime(2026, 1, 2)
    importacion.aplicar(db, importacion.analizar(db, "repuestos", filas(120)), u, "a.xlsx")
    db.refresh(rep)
    assert rep.precio == 120 and rep.precio_fecha.year == datetime.now().year and rep.precio_fecha != datetime(2026, 1, 2)
    db.close()


# ── El feed (PL-8) ───────────────────────────────────────────────────────────

def test_importe_recibido_suma_lo_que_costo_cada_entrega(pedido):
    pedido.recibir(5, precio=100)
    pedido.recibir(5, precio=150)
    assert pedido.feed()["importe_recibido"] == 1250
    pedido.recibir(1, precio=9999)
    pedido.anular_ultima()
    f = pedido.feed()
    assert (f["importe_recibido"], f["recibido"], f["precio_real"]) == (1250, 10, 150)


def test_importe_de_recepciones_anteriores_al_vinculo(pedido):
    pedido.recibir(4, precio=100)
    pedido.recibir(6, precio=150)
    db = database.SessionLocal()
    movs = db.query(models.StockMovimiento).filter_by(pedido_item_id=pedido.item).order_by(models.StockMovimiento.id).all()
    movs[0].pedido_item_id = None           # como los de antes de la 0013
    db.commit()
    assert pedido.feed()["importe_recibido"] == 6 * 150 + 4 * 150
    movs[1].pedido_item_id = None
    db.commit()
    assert pedido.feed()["importe_recibido"] == 10 * 150
    movs[0].pedido_item_id = movs[1].pedido_item_id = pedido.item
    db.query(models.PedidoItem).filter_by(id=pedido.item).update({"recibido": 7})    # no cierran: la cuenta de siempre
    db.commit()
    assert pedido.feed()["importe_recibido"] == 7 * 150
    db.close()
