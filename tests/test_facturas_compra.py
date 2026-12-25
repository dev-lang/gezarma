"""Ninguna factura de compra perdida: cada entrega guarda la suya, y la planilla del período."""
import csv
import io
import uuid

import pytest

from backend.app import database, models


@pytest.fixture
def comprar(client, admin):
    """comprar(proveedor=None) → un pedido enviado de 10 unidades."""
    def armar(prov=None, cantidad=10):
        prov, cod = prov or f"Prov {uuid.uuid4().hex[:5]}", f"F-{uuid.uuid4().hex[:6]}"
        rep = client.post("/parts/", headers=admin, json={"nombre": cod, "codigo": cod, "stock": 0, "proveedor": prov, "precio": 100}).json()
        p = client.post("/pedidos/", headers=admin, json={"proveedor": prov, "items": [{"repuesto_id": rep["id"], "cantidad": cantidad}]}).json()
        client.post(f"/pedidos/{p['id']}/enviar", headers=admin, json={})

        class P:
            id, proveedor, repuesto, url = p["id"], prov, rep["id"], f"/pedidos/{p['id']}/facturas"

            def ver(self):
                return client.get(f"/pedidos/{p['id']}", headers=admin).json()

            def recibir(self, cantidad=1, numero="", fecha=None, total=None):
                r = client.post(f"/pedidos/{p['id']}/recibir", headers=admin, json={
                    "items": [{"item_id": p["items"][0]["id"], "cantidad": cantidad}], "factura_numero": numero, "factura_fecha": fecha, "factura_total": total})
                assert r.status_code == 200, r.text
                return r.json()

            def numeros(self):
                return [f["numero"] for f in self.ver()["facturas"]]

            def agregar(self, numero="B-1", fecha="2026-12-01", **q):
                return client.post(self.url, headers=admin, json={"numero": numero, "fecha": fecha, **q})

            def movimientos(self):
                return client.get("/stock/history", headers=admin, params={"repuesto_id": rep["id"]}).json()
        return P()
    return armar


def _planilla(client, admin, desde="2026-12-01", hasta="2026-12-31"):
    r = client.get("/pedidos/facturas/exportar", headers=admin, params={"desde": desde, "hasta": hasta, "formato": "csv"})
    assert r.status_code == 200, r.text
    lineas = r.content.decode("utf-8-sig").splitlines()
    assert "no es el Libro IVA" in lineas[0]
    return list(csv.DictReader(io.StringIO("\n".join(lineas[1:])), delimiter=csv.Sniffer().sniff(lineas[1]).delimiter))


def test_dos_entregas_con_dos_facturas_dejan_dos(comprar):
    p = comprar()
    p.recibir(2, "A-1", "2026-12-01", 500)
    p.recibir(2, "A-2", "2026-12-05")
    v = p.ver()
    assert [(f["numero"], f["fecha"], f["total"]) for f in v["facturas"]] == [("A-1", "2026-12-01", 500), ("A-2", "2026-12-05", None)]
    assert (v["factura_numero"], v["factura_fecha"]) == ("A-2", "2026-12-05")       # el feed sigue con la última
    p.recibir(1, " a-1 ", "2026-12-09")                                             # la misma, escrita distinto
    assert p.numeros() == ["A-1", "A-2"]
    p.recibir(1)
    assert p.numeros() == ["A-1", "A-2"]
    notas = [m["nota"] for m in p.movimientos()]
    assert notas[0] == f"Pedido N° {p.id} a {p.proveedor}" and notas[1].endswith("· factura A-1") and notas[2].endswith("· factura A-2")


def test_una_factura_que_llega_despues(client, admin, comprar):
    p = comprar()
    assert p.agregar().status_code == 400 and p.ver()["puede_facturar"] is False     # todavía no llegó nada
    p.recibir(10)
    antes = len(p.movimientos())
    r = p.agregar("B-7", total=1234.5)
    assert r.status_code == 200, r.text
    f = r.json()["facturas"][0]
    assert p.ver()["factura_numero"] == "B-7" and len(p.movimientos()) == antes
    r = client.put(f"{p.url}/{f['id']}", headers=admin, json={"numero": "B-8", "fecha": "2026-12-02", "total": None})
    assert r.status_code == 200 and r.json()["facturas"] == [{"id": f["id"], "numero": "B-8", "fecha": "2026-12-02", "total": None}]
    p.agregar("B-9", "2026-12-03")
    assert client.put(f"{p.url}/{f['id']}", headers=admin, json={"numero": "b-9", "fecha": "2026-12-02"}).status_code == 400
    ultima = p.ver()["facturas"][-1]["id"]
    # Al quitar la última, las columnas del pedido vuelven a la anterior o quedan vacías
    assert client.delete(f"{p.url}/{ultima}", headers=admin).json()["factura_numero"] == "B-8"
    r = client.delete(f"{p.url}/{f['id']}", headers=admin).json()
    assert (r["factura_numero"], r["factura_fecha"], r["facturas"]) == (None, None, [])


def test_validaciones_y_permisos(client, admin, make_user, comprar):
    p, otro = comprar(), comprar()
    p.recibir(1, "V-1", "2026-12-01")
    otro.recibir(1)
    f = p.ver()["facturas"][0]["id"]
    assert p.agregar("  ").status_code == 400 and p.agregar("V-2", None).status_code == 400
    assert p.agregar("V-2", total=-1).status_code == 422
    assert client.delete(f"{otro.url}/{f}", headers=admin).status_code == 404
    h, _ = make_user()
    assert client.post(p.url, headers=h, json={"numero": "x", "fecha": "2026-12-01"}).status_code == 403
    assert client.get("/pedidos/facturas/exportar?desde=2026-12-01&hasta=2026-12-31", headers=h).status_code == 403


def test_tambien_si_se_anulo_o_se_cancelo(client, admin, comprar):
    p = comprar()
    p.recibir(3, "C-1", "2026-12-01")
    m = p.movimientos()[0]["id"]
    client.post(f"/stock/history/{m}/anular", headers=admin)
    v = p.ver()
    assert v["estado"] == "enviado" and v["puede_facturar"] is True
    client.delete(f"{p.url}/{v['facturas'][0]['id']}", headers=admin)          # cargada por error: se quita
    assert not [x for x in _planilla(client, admin) if x["Pedido"] == str(p.id)]
    client.post(f"/pedidos/{p.id}/cancelar", headers=admin)
    assert p.agregar("C-2").status_code == 200                                  # cancelado, pero algo había llegado
    assert [x["Factura"] for x in _planilla(client, admin) if x["Pedido"] == str(p.id)] == ["C-2"]
    q = comprar()
    client.post(f"/pedidos/{q.id}/cancelar", headers=admin)
    assert q.agregar().status_code == 400


def test_la_misma_factura_en_dos_pedidos_avisa_y_sale_marcada(client, admin, comprar):
    a = comprar()
    b = comprar(a.proveedor)
    ajeno = comprar()
    assert a.recibir(1, "R-1", "2026-12-01")["aviso_factura"] is None
    r = b.recibir(1, "r-1", "2026-12-01")
    assert str(a.id) in r["aviso_factura"] and [f["numero"] for f in r["facturas"]] == ["r-1"]
    assert ajeno.recibir(1, "R-1", "2026-12-01")["aviso_factura"] is None       # otro proveedor: no es la misma
    filas = {x["Pedido"]: x["Observaciones"] for x in _planilla(client, admin)}
    assert filas[str(a.id)] == f"repetida en el pedido {b.id}" and filas[str(b.id)] == f"repetida en el pedido {a.id}"
    assert filas[str(ajeno.id)] == ""


def test_la_planilla_es_por_fecha_de_factura(client, admin, comprar):
    p = comprar()
    prov = next(x for x in client.get("/proveedores/", headers=admin).json() if x["nombre"] == p.proveedor)
    db = database.SessionLocal()
    db.query(models.Proveedor).filter_by(id=prov["id"]).update({"cuit": "30-11111111-9", "condicion_pago": "30 días"})
    db.commit()
    p.recibir(1, "P-1", "2026-11-30")
    p.recibir(1, "P-2", "2026-12-31", 99.5)
    p.recibir(1, "P-3", None)
    db.close()
    filas = {x["Factura"]: x for x in _planilla(client, admin) if x["Pedido"] == str(p.id)}
    assert set(filas) == {"P-2", "P-3"} and filas["P-3"]["Observaciones"] == "sin fecha"      # sin fecha sale siempre
    assert (filas["P-2"]["CUIT"], filas["P-2"]["Condición de pago"], filas["P-2"]["Proveedor"]) == ("30-11111111-9", "30 días", p.proveedor)
    assert client.get("/pedidos/facturas/exportar?desde=2026-12-31&hasta=2026-12-01", headers=admin).status_code == 400
    r = client.get("/pedidos/facturas/exportar", headers=admin, params={"desde": "2026-12-01", "hasta": "2026-12-31"})
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(r.content)).active
    assert "no es el Libro IVA" in ws["A1"].value and ws["A2"].value == "Proveedor"


def test_la_migracion_copia_la_factura_de_cada_pedido(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, text
    from test_migrations import _cfg
    url = f"sqlite:///{tmp_path / 'f.db'}"
    command.upgrade(_cfg(url), "0028")
    with create_engine(url).begin() as c:
        for i, (n, f) in enumerate([("A-1", "2026-10-02 00:00:00.000000"), ("A-2", None), ("  ", None), (None, "2026-10-02 00:00:00.000000")], 1):
            c.execute(text("insert into pedidos_proveedor (id, proveedor, estado, factura_numero, factura_fecha) values (:i, 'P', 'recibido', :n, :f)"),
                      {"i": i, "n": n, "f": f})
    command.upgrade(_cfg(url), "0029")
    with create_engine(url).begin() as c:
        assert c.execute(text("select pedido_id, numero, fecha, total from pedido_facturas order by id")).fetchall() == [
            (1, "A-1", "2026-10-02", None), (2, "A-2", None, None)]
