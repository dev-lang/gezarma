"""Un producto o una categoría cuenta una sola vez."""
import uuid
from datetime import datetime

import pytest

from backend.app import database, models
from backend.app.services import catalogo
from test_importacion import _csv, _subir


@pytest.fixture
def x():
    return uuid.uuid4().hex[:6]


def _producto(client, admin, x, modelo="X515", **mas):
    r = client.post("/products/", headers=admin, json={"marca": f"ASUS{x}", "modelo": modelo, "categoria": f"Notebooks {x}", **mas})
    assert r.status_code == 201, r.text
    return r.json()


def _ticket(client, h, producto_id=None, texto=None):
    r = client.post("/tickets/", headers=h, json={"producto_id": producto_id, "producto": texto, "numero_serie": "S",
                                                  "fecha_compra": "2026-01-01T00:00:00", "descripcion": "x"})
    assert r.status_code == 200, r.text
    return r.json()


def test_cambiar_la_categoria_no_parte_la_barra(client, admin, make_user, x):
    h, _ = make_user()
    p = _producto(client, admin, x)
    nombre = f"ASUS{x} X515"
    assert _ticket(client, h, p["id"], f"{nombre} (Notebooks {x})")["producto"] == nombre       # sin el paréntesis
    client.put(f"/products/{p['id']}", headers=admin, json={**p, "categoria": f"Portátiles {x}"})
    _ticket(client, h, p["id"], f"{nombre} (Portátiles {x})")
    with database.SessionLocal() as db:      # uno viejo, con el texto de antes
        db.add(models.Ticket(numero_rma=f"V-{x}", numero_serie="v", usuario_id=1, producto_id=p["id"], estado="Nuevo",
                             producto=f"{nombre} (Notebooks {x})", descripcion="x",
                             fecha_compra=datetime(2026, 1, 1)))
        db.commit()
    for texto in (f"Radio {x}", f"radio  {x} ", nombre):
        _ticket(client, h, None, texto)
    with database.SessionLocal() as db:
        from backend.app.services import reportes
        filas = {n: c for n, c in reportes.fallas_por_producto(db) if x in n}
    assert filas == {nombre: 3, f"Radio {x}": 2, f"{nombre} (escrito a mano)": 1} or \
        filas == {nombre: 3, f"radio  {x} ": 2, f"{nombre} (escrito a mano)": 1}


def test_no_se_carga_dos_veces_pero_uno_ya_repetido_se_puede_editar(client, admin, x):
    p = _producto(client, admin, x)
    r = client.post("/products/", headers=admin, json={"marca": f"asus{x} ", "modelo": "x-515", "categoria": "Otra"})
    assert r.status_code == 201 or "Ya existe" in r.json()["detail"]
    r = client.post("/products/", headers=admin, json={"marca": f"asus{x} ", "modelo": " X515", "categoria": "Otra"})
    assert r.status_code == 400 and f"ASUS{x} X515" in r.json()["detail"]
    with database.SessionLocal() as db:
        db.add(models.Producto(marca=f"ASUS{x}", modelo="X515", categoria="Vieja"))
        db.commit()
    assert client.put(f"/products/{p['id']}", headers=admin, json={**p, "periodo_garantia_meses": 6}).status_code == 200
    q = _producto(client, admin, x, "X415")
    assert client.put(f"/products/{q['id']}", headers=admin, json={**q, "modelo": "x515"}).status_code == 400
    with database.SessionLocal() as db:          # el repetido haría fallar a la prueba de exportar e importar
        db.query(models.Producto).filter_by(categoria="Vieja").delete()
        db.commit()


def test_la_categoria_toma_la_forma_que_ya_existe(client, admin, x):
    _producto(client, admin, x)
    assert _producto(client, admin, x, "Z1", categoria=f" notebooks  {x} ")["categoria"] == f"Notebooks {x}"
    # Corregir la forma la corrige en todos
    partes = [client.post("/parts/", headers=admin, json={"nombre": "B", "codigo": f"{x}-{i}", "stock": 1, "proveedor": "p",
                                                          "precio": 1, "categoria": f"baterias{x}"}).json() for i in range(3)]
    r = client.put(f"/parts/{partes[0]['id']}", headers=admin, json={**partes[0], "categoria": f"Baterías{x}"})
    assert r.status_code == 200, r.text
    assert {p["categoria"] for p in client.get("/parts/", headers=admin).json() if p["codigo"].startswith(x)} == {f"Baterías{x}"}


def test_importar_no_duplica_ni_pisa_otro_producto(client, admin, x):
    a = _producto(client, admin, x, "X515", numero_parte=f"A{x}")
    b = _producto(client, admin, x, "X415", numero_parte=f"B{x}")
    archivo = _csv([["Marca", "Modelo", "N° de parte", "Categoría"],
                    [f"ASUS{x}", "X515", f"B{x}", ""],                  # le pondría al X415 el nombre del X515
                    ["", "x515", f"B{x}", ""],                          # lo mismo, sin la marca
                    [f"Nuevo{x}", "N1", "", f"NOTEBOOKS {x}"],
                    [f"Nuevo{x}", "N2", "", f"Baterias{x}"], [f"Nuevo{x}", "N3", "", f"Baterías{x}"]])
    r = _subir(client, admin, "productos", archivo, "p.csv").json()
    por = {f["fila"]: f for f in r["filas"]}
    assert por[2]["accion"] == "error" and f"Ya existe el producto ASUS{x} X515" in por[2]["errores"][0]
    assert por[3]["accion"] == "error"
    assert _subir(client, admin, "productos", archivo, "p.csv", previa=False).json()["creados"] == 3
    prods = {p["id"]: p for p in client.get("/products/", headers=admin).json()}
    assert (prods[a["id"]]["modelo"], prods[b["id"]]["modelo"]) == ("X515", "X415")
    cats = {p["modelo"]: p["categoria"] for p in prods.values() if p["marca"] == f"Nuevo{x}"}
    assert cats == {"N1": f"Notebooks {x}", "N2": f"Baterias{x}", "N3": f"Baterias{x}"}


def test_las_letras_de_otros_idiomas_no_se_confunden():
    assert catalogo.clave("Модель 5") != catalogo.clave("Тип 5")
    assert catalogo.clave("Baterías") == catalogo.clave(" BATERIAS ") and catalogo.clave("+") == "+"
    assert catalogo.clave("---") == "---"
