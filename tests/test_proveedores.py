"""Proveedores: enlace automático desde repuestos y pedidos, parecidos, unificar,
renombrar, precio real al recibir y la migración que agrupa los nombres viejos."""
import sqlite3
import uuid

from alembic import command

from backend.app import database, models
from test_migrations import _cfg


def _nombre(base):
    return f"{base} {uuid.uuid4().hex[:4]}"


def _repuesto(client, admin, proveedor="", proveedor_id=None, precio=100, stock=5, minimo=0):
    cod = f"P-{uuid.uuid4().hex[:6]}"
    body = {"nombre": f"Rep {cod}", "codigo": cod, "stock": stock, "proveedor": proveedor, "precio": precio,
            "stock_minimo": minimo}
    if proveedor_id:
        body["proveedor_id"] = proveedor_id
    r = client.post("/parts/", headers=admin, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _prov(client, admin, pid):
    return client.get(f"/proveedores/{pid}", headers=admin).json()


def test_mismo_nombre_escrito_distinto_es_un_solo_proveedor(client, admin):
    base = uuid.uuid4().hex[:5]
    a = _repuesto(client, admin, f"Import {base}")
    b = _repuesto(client, admin, f"  import{base.upper()} ")
    c = _repuesto(client, admin, f"IMPORT-{base}.")
    assert a["proveedor_id"] and a["proveedor_id"] == b["proveedor_id"] == c["proveedor_id"]
    assert b["proveedor"] == c["proveedor"] == f"Import {base}"      # todos muestran el mismo nombre
    p = _prov(client, admin, a["proveedor_id"])
    assert p["metricas"]["repuestos"] == 3
    assert client.get("/proveedores/x", headers=admin).status_code == 422


def test_crear_editar_y_validar(client, admin, make_user):
    nombre = _nombre("Distribuidora")
    r = client.post("/proveedores/", headers=admin, json={"nombre": nombre, "email": "sin-arroba"})
    assert r.status_code == 400
    r = client.post("/proveedores/", headers=admin, json={"nombre": nombre, "cuit": "30-1", "email": "a@b.com",
                                                         "condicion_pago": "30 días", "demora_dias": 5})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["faltan"] == [] and p["demora_dias"] == 5
    assert client.post("/proveedores/", headers=admin, json={"nombre": nombre.upper()}).status_code == 400
    rep = _repuesto(client, admin, proveedor_id=p["id"])
    assert rep["proveedor"] == nombre
    assert client.delete(f"/proveedores/{p['id']}", headers=admin).status_code == 400   # tiene repuestos
    cli_h, _ = make_user()
    assert client.get("/proveedores/", headers=cli_h).status_code == 403


def test_parecidos_distintos_y_unificar(client, admin):
    base = uuid.uuid4().hex[:6]
    a = _repuesto(client, admin, f"Tecno{base} Partes SRL")
    b = _repuesto(client, admin, f"Tecno{base}partes")
    pa, pb = a["proveedor_id"], b["proveedor_id"]
    assert pa != pb
    client.put(f"/proveedores/{pb}", headers=admin, json={"nombre": f"Tecno{base}partes", "email": "x@tp.com"})
    pares = client.get("/proveedores/parecidos", headers=admin).json()
    assert any({x["a"]["id"], x["b"]["id"]} == {pa, pb} for x in pares)

    assert client.post("/proveedores/distintos", headers=admin, json={"a_id": pb, "b_id": pa}).status_code == 204
    pares = client.get("/proveedores/parecidos", headers=admin).json()
    assert not any({x["a"]["id"], x["b"]["id"]} == {pa, pb} for x in pares)

    r = client.post("/proveedores/unificar", headers=admin, json={"queda_id": pa, "se_va_id": pb})
    assert r.status_code == 200, r.text
    queda = r.json()
    assert queda["alias"] == [f"Tecno{base}partes"]
    assert queda["email"] == "x@tp.com"                       # se quedó con el dato que le faltaba
    assert queda["metricas"]["repuestos"] == 2
    assert client.get(f"/proveedores/{pb}", headers=admin).status_code == 404
    b2 = client.get("/parts/", headers=admin).json()
    assert next(x for x in b2 if x["id"] == b["id"])["proveedor"] == f"Tecno{base} Partes SRL"
    # El nombre viejo se reconoce (importación, alta a mano…)
    c = _repuesto(client, admin, f"tecno{base}PARTES")
    assert c["proveedor_id"] == pa


def test_renombrar_cambia_repuestos_y_borradores_pero_no_lo_enviado(client, admin):
    viejo, nuevo = _nombre("Viejo"), _nombre("Nuevo")
    rep = _repuesto(client, admin, viejo)
    pid = rep["proveedor_id"]
    enviado = client.post("/pedidos/", headers=admin, json={"proveedor_id": pid,
                          "items": [{"repuesto_id": rep["id"], "cantidad": 1}]}).json()
    client.post(f"/pedidos/{enviado['id']}/enviar", headers=admin, json={})
    borrador = client.post("/pedidos/", headers=admin, json={"proveedor": viejo.lower(),
                           "items": [{"repuesto_id": rep["id"], "cantidad": 2}]}).json()
    assert borrador["proveedor_id"] == pid and borrador["proveedor"] == viejo
    r = client.put(f"/proveedores/{pid}", headers=admin, json={"nombre": nuevo})
    assert r.status_code == 200 and r.json()["alias"] == [viejo]
    assert client.get(f"/pedidos/{borrador['id']}", headers=admin).json()["proveedor"] == nuevo
    assert client.get(f"/pedidos/{enviado['id']}", headers=admin).json()["proveedor"] == viejo
    assert next(x for x in client.get("/parts/", headers=admin).json() if x["id"] == rep["id"])["proveedor"] == nuevo
    otro = _repuesto(client, admin, _nombre("Otro"))
    choque = client.put(f"/proveedores/{otro['proveedor_id']}", headers=admin, json={"nombre": nuevo})
    assert choque.status_code == 400


def test_recepcion_con_precio_real_iva_y_metricas(client, admin):
    client.put("/config/ajustes", headers=admin, json={"precios_con_iva": "con", "alicuota_iva": 21})
    prov = client.post("/proveedores/", headers=admin, json={"nombre": _nombre("Mayorista"),
                       "email": "pedidos@mayorista.com", "demora_dias": 3}).json()
    rep = _repuesto(client, admin, proveedor_id=prov["id"], precio=1210, stock=0, minimo=2)
    sug = [g for g in client.get("/pedidos/sugeridos", headers=admin).json() if g["proveedor"] == prov["nombre"]]
    assert sug and sug[0]["items"][0]["repuesto_id"] == rep["id"]
    p = client.post("/pedidos/", headers=admin, json={"proveedor_id": prov["id"],
                    "items": [{"repuesto_id": rep["id"], "cantidad": 4}]}).json()
    assert p["proveedor_email"] == "pedidos@mayorista.com"
    client.post(f"/pedidos/{p['id']}/enviar", headers=admin, json={})
    item = p["items"][0]["id"]
    # Factura sin IVA a $1200 → con IVA (criterio del taller) = $1452
    r = client.post(f"/pedidos/{p['id']}/recibir", headers=admin, json={
        "items": [{"item_id": item, "cantidad": 3, "precio": 1200}], "factura_numero": "A-0001-00000123",
        "factura_fecha": "2026-12-10", "factura_con_iva": False, "actualizar_precio": True})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["items"][0]["precio_real"] == 1452 and d["factura_numero"] == "A-0001-00000123"
    assert d["factura_fecha"] == "2026-12-10"
    db = database.SessionLocal()
    try:
        mov = db.query(models.StockMovimiento).filter_by(pedido_item_id=item).one()
        assert mov.costo_unitario == 1452
        assert db.get(models.Repuesto, rep["id"]).precio == 1452
    finally:
        db.close()
    client.post(f"/pedidos/{p['id']}/cancelar", headers=admin)
    m = _prov(client, admin, prov["id"])["metricas"]
    assert m["compras"] == 3 * 1452 and m["completo_pct"] == 75
    neg = client.post(f"/pedidos/{p['id']}/recibir", headers=admin,
                      json={"items": [{"item_id": item, "cantidad": 1, "precio": -1}]})
    assert neg.status_code == 400


def test_migracion_0021_agrupa_los_nombres(tmp_path):
    db = tmp_path / "prov.db"
    url = f"sqlite:///{db}"
    command.upgrade(_cfg(url), "0020")
    c = sqlite3.connect(db)
    c.execute("insert into usuarios (id, username, nombre, rol, activo, token_version) values (1, 'a', 'A', 'administrador', 1, 0)")
    filas = [(1, "Import GZ"), (2, "importgz "), (3, "Import GZ"), (4, "Tecnopartes"), (5, ""), (6, None)]
    for id_, prov in filas:
        c.execute("insert into repuestos (id, nombre, codigo, stock, precio, proveedor) values (?, 'R', ?, 0, 0, ?)",
                  (id_, f"C{id_}", prov))
    c.execute("insert into pedidos_proveedor (id, proveedor, estado, creado_por) values (1, 'ImportGZ', 'enviado', 1)")
    c.execute("insert into pedidos_proveedor (id, proveedor, estado, creado_por) values (2, 'Nuevo Prov', 'borrador', 1)")
    c.commit(); c.close()

    command.upgrade(_cfg(url), "0021")
    c = sqlite3.connect(db)
    provs = dict(c.execute("select clave, nombre from proveedores"))
    assert provs == {"importgz": "Import GZ", "tecnopartes": "Tecnopartes", "nuevoprov": "Nuevo Prov"}
    ids = dict(c.execute("select clave, id from proveedores"))
    reps = dict(c.execute("select id, proveedor_id from repuestos"))
    assert reps == {1: ids["importgz"], 2: ids["importgz"], 3: ids["importgz"], 4: ids["tecnopartes"], 5: None, 6: None}
    assert c.execute("select proveedor from repuestos where id = 2").fetchone()[0] == "Import GZ"
    peds = c.execute("select id, proveedor, proveedor_id from pedidos_proveedor order by id").fetchall()
    assert peds == [(1, "ImportGZ", ids["importgz"]), (2, "Nuevo Prov", ids["nuevoprov"])]   # el texto del pedido no cambia
    c.close()
    command.downgrade(_cfg(url), "0020")
