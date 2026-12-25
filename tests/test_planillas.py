"""Las planillas que se bajan se pueden usar al abrirlas: columnas, fechas y números de verdad."""
import csv
import io
import uuid
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook

from backend.app import database, models
from backend.app.services import planillas
from backend.app.timeutils import now_local
from test_importacion import _parte, _subir


def _csv(r):
    assert r.status_code == 200, r.text
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))


def _hoja(r):
    assert r.status_code == 200, r.text
    ws = load_workbook(io.BytesIO(r.content)).active
    cab = [c.value for c in ws[1]]
    return ws, [dict(zip(cab, fila)) for fila in ws.iter_rows(min_row=2)]


@pytest.fixture
def repuesto(client, admin):
    cod = f"PL-{uuid.uuid4().hex[:6]}"
    p = _parte(client, admin, cod, categoria="Fuentes", stock_minimo=2)
    with database.SessionLocal() as db:
        rep = db.get(models.Repuesto, p["id"])
        rep.precio, rep.stock = 85.125, -5
        rep.ubicacion = models.Ubicacion(nombre=f"Estante {cod}", codigo=cod)
        db.commit()
    return cod


def test_repuestos_en_csv(client, admin, repuesto):
    f = next(x for x in _csv(client.get("/export/repuestos?formato=csv", headers=admin)) if x["Código"] == repuesto)
    assert (f["Precio de compra"], f["Stock"]) == ("85,13", "-5")          # coma decimal, y un negativo sigue siendo número
    assert list(f)[-3:] == ["Categoría", "Stock mínimo", "Ubicación"]
    assert (f["Categoría"], f["Stock mínimo"], f["Ubicación"]) == ("Fuentes", "2", f"Estante {repuesto}")
    assert planillas.a_csv(["x"], [[85.0], [0.1 + 0.2], [1234567.5]]).split() == ['"x"', '"85,00"', '"0,30"', '"1234567,50"']


def test_xlsx_con_fechas_y_numeros_de_verdad(client, admin, make_user, make_ticket, repuesto):
    ws, filas = _hoja(client.get("/export/repuestos?formato=xlsx", headers=admin))
    c = next(f for f in filas if f["Código"].value == repuesto)["Precio de compra"]
    assert c.data_type == "n" and c.value == 85.13
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref == ws.dimensions
    t = make_ticket(make_user()[0], serie=f"SN-{repuesto}")
    _, filas = _hoja(client.get("/export/tickets?formato=xlsx", headers=admin))
    f = next(f for f in filas if f["RMA"].value == t["numero_rma"])
    assert f["Fecha Creación"].is_date and abs(f["Fecha Creación"].value - now_local()) < timedelta(minutes=5)
    assert f["Fecha Cierre"].value is None and list(f)[-1] == "Categoría"


@pytest.mark.parametrize("entidad", ["repuestos", "productos"])
@pytest.mark.parametrize("formato", ["csv", "xlsx"])
def test_lo_que_se_baja_vuelve_a_entrar_sin_cambios(client, admin, repuesto, entidad, formato):
    marca = f"Marca {uuid.uuid4().hex[:6]}"
    r = client.post("/products/", headers=admin, json={"marca": marca, "modelo": "=X-1", "categoria": "Otra", "numero_parte": f"+{marca}"})
    assert r.status_code in (200, 201), r.text
    bajado = client.get(f"/export/{entidad}?formato={formato}", headers=admin).content
    v = _subir(client, admin, entidad, bajado, f"x.{formato}").json()
    # Solo lo de esta prueba: la base es compartida, y hay productos repetidos a propósito
    mias = [f for f in v["filas"] if repuesto == f["datos"].get("codigo") or marca == f["datos"].get("marca")]
    assert [f["accion"] for f in mias] == ["sin_cambios"] and v["resumen"]["error"] == 0, mias


def test_celda_segura():
    c = planillas.celda_segura
    for texto in ("=1+1", "@SUM(A1)", "+cmd|x", "-1+2", "\t=1", "\r=1", "+54 11=1"):
        assert c(texto) == c(texto, xlsx=True) == "'" + texto
    for igual in ("-5", "-5,50", "hola", "", 5, -5, 1.5, None):
        assert c(igual) == c(igual, xlsx=True) == igual
    # Un teléfono: en Excel se lee como en la ficha; en CSV, sin el apóstrofo sería un número
    for tel in ("+5491144445555", "+54 (11) 4444-5555", "+54.11.4444"):
        assert c(tel, xlsx=True) == tel and c(tel) == "'" + tel


def test_el_telefono_de_los_usuarios(client, admin, make_user):
    _, u = make_user()
    client.patch(f"/users/{u['id']}", headers=admin, json={"telefono": "+5491144445555"})
    _, filas = _hoja(client.get("/export/usuarios?formato=xlsx", headers=admin))
    f = next(f for f in filas if f["ID"].value == u["id"])
    assert f["Teléfono"].value == "+5491144445555" and f["Teléfono"].data_type == "s" and f["Fecha Creación"].is_date
    assert next(f for f in _csv(client.get("/export/usuarios?formato=csv", headers=admin)) if f["ID"] == str(u["id"]))["Teléfono"] == "'+5491144445555"


def test_envios_y_horas(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0])
    r = client.post(f"/tickets/{t['id']}/envios", headers=admin, json={"destino": "Fábrica", "guia": "=1+1"})
    assert r.status_code in (200, 201), r.text
    _, filas = _hoja(client.get("/envios/exportar", headers=admin))
    f = next(f for f in filas if f["Ticket"].value == t["numero_rma"])
    assert f["Fecha de envío"].is_date and f["Fecha de envío"].value.date() == now_local().date()
    assert f["Fecha de vuelta"].value is None and f["Guía"].value == "'=1+1"
    f = next(f for f in _csv(client.get("/envios/exportar?formato=csv", headers=admin)) if f["Ticket"] == t["numero_rma"])
    assert f["Fecha de envío"] == f"{now_local():%d/%m/%Y}" and f["Fecha de vuelta"] == ""

    with database.SessionLocal() as db:
        u = db.query(models.Usuario).filter_by(username="admin").one()
        w = models.TiempoTrabajo(ticket_id=t["id"], usuario_id=u.id, inicio=datetime(2026, 3, 2, 13), fin=datetime(2026, 3, 2, 14, 30), manual=True)
        db.add(w)
        db.commit()
        wid = w.id
    p = {"desde": "2026-03-01", "hasta": "2026-03-07"}
    _, filas = _hoja(client.get("/tiempo/exportar", headers=admin, params=p))
    f = next(f for f in filas if f["Ticket"].value == t["numero_rma"])
    assert f["Fecha"].is_date and f["Fecha"].value.date() == date(2026, 3, 2) and f["Desde"].value == "10:00" and f["Horas"].value == 1.5
    f = next(f for f in _csv(client.get("/tiempo/exportar", headers=admin, params={**p, "formato": "csv"})) if f["Ticket"] == t["numero_rma"])
    assert (f["Fecha"], f["Horas"]) == ("02/03/2026", "1,50")
    with database.SessionLocal() as db:
        db.delete(db.get(models.TiempoTrabajo, wid))
        db.commit()


def test_la_planilla_con_titulo_filtra_desde_los_encabezados():
    ws = load_workbook(io.BytesIO(planillas.a_xlsx(["A", "B"], [[date(2026, 1, 2), 1.5]], "Hoja", "Un título"))).active
    assert ws["A1"].value == "Un título" and ws.freeze_panes == "A3" and ws.auto_filter.ref == "A2:B3" and ws["A3"].is_date
