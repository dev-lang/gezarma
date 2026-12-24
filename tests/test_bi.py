"""Feed OData para Power BI / Tableau: tokens, $metadata, tablas, filtros y paginación."""
import base64
import xml.etree.ElementTree as ET
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from backend.app import database, models
from backend.app.services import bi
from backend.app.services.horas import hoy


def _token(client, admin, nombre="Power BI test", clientes=False):
    r = client.post("/bi/tokens", headers=admin, json={"nombre": nombre, "incluir_clientes": clientes})
    assert r.status_code == 201, r.text
    return r.json()


def _basic(token, usuario="powerbi"):
    return {"Authorization": "Basic " + base64.b64encode(f"{usuario}:{token}".encode()).decode()}


def test_sin_token_pide_autenticacion_basica(client, admin):
    r = client.get("/bi/v1/")
    assert r.status_code == 401 and r.headers["WWW-Authenticate"].startswith("Basic")
    assert client.get("/bi/v1/tickets", headers=_basic("gzbi_inventado")).status_code == 401
    assert client.get("/bi/v1/$metadata", headers={"Authorization": "Bearer otra-cosa"}).status_code == 401
    # Con el token de la sesión (JWT) tampoco: el feed es solo con token de BI
    assert client.get("/bi/v1/", headers=admin).status_code == 401


def test_servicio_metadata_y_todas_las_tablas(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    make_ticket(cli)
    t = _token(client, admin)
    assert t["token"].startswith("gzbi_") and t["muestra"].startswith("gzbi_")
    h = _basic(t["token"])
    s = client.get("/bi/v1/", headers=h)
    assert s.status_code == 200 and s.headers["OData-Version"] == "4.0"
    nombres = [x["name"] for x in s.json()["value"]]
    assert {"pedido_items", "presupuesto_items", "stock_diario", "cotizaciones", "historial_estados"} <= set(nombres)
    m = client.get("/bi/v1/$metadata", headers=h)
    assert m.status_code == 200 and m.headers["content-type"].startswith("application/xml")
    raiz = ET.fromstring(m.text)
    ns = {"edm": "http://docs.oasis-open.org/odata/ns/edm"}
    sets = {e.get("Name") for e in raiz.iter("{http://docs.oasis-open.org/odata/ns/edm}EntitySet")}
    assert sets == set(nombres)
    tipos = {p.get("Name"): p.get("Type") for p in raiz.find(".//edm:EntityType[@Name='pedido_items']", ns)
             .findall("edm:Property", ns)}
    assert tipos["precio_real"] == "Edm.Decimal" and tipos["fecha_recepcion"] == "Edm.DateTimeOffset"
    assert "cliente_email" not in m.text                       # token sin datos de clientes
    for n in nombres:                                           # todas responden
        r = client.get(f"/bi/v1/{n}", headers=h)
        assert r.status_code == 200, (n, r.text)
        assert r.json()["@odata.context"].endswith(f"$metadata#{n}")
    # La API del admin lista las tablas con sus filas
    info = client.get("/bi/tablas", headers=admin).json()
    assert info["url"].endswith("/bi/v1/")
    assert {x["nombre"] for x in info["tablas"]} == set(nombres) and all(x["filas"] >= 0 for x in info["tablas"])


def test_filtro_select_orden_count_y_paginacion(client, admin, make_user, make_ticket, monkeypatch):
    cli, _ = make_user()
    for _ in range(5):
        make_ticket(cli)
    h = _basic(_token(client, admin)["token"])
    monkeypatch.setattr(bi, "PAGINA", 2)
    r = client.get("/bi/v1/tickets", headers=h, params={"$select": "id,rma,fecha_ingreso", "$count": "true"}).json()
    assert len(r["value"]) == 2 and set(r["value"][0]) == {"id", "rma", "fecha_ingreso"}
    assert r["@odata.count"] >= 5 and r["value"][0]["fecha_ingreso"].endswith("Z")
    vistos = [x["id"] for x in r["value"]]
    siguiente = r["@odata.nextLink"]
    while siguiente:
        u = urlparse(siguiente)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        assert "$select" in q
        r = client.get(u.path, headers=h, params=q).json()
        vistos += [x["id"] for x in r["value"]]
        siguiente = r.get("@odata.nextLink")
    assert len(vistos) == len(set(vistos)) and vistos == sorted(vistos)   # sin repetir ni saltear
    # $top corta aunque haya más
    r = client.get("/bi/v1/tickets", headers=h, params={"$top": "3"}).json()
    assert len(r["value"]) == 2 and parse_qs(urlparse(r["@odata.nextLink"]).query)["$top"] == ["1"]
    # Filtro de fechas como el de la actualización incremental de Power BI
    desde = (hoy() - timedelta(days=1)).isoformat() + "T00:00:00Z"
    r = client.get("/bi/v1/tickets", headers=h, params={
        "$filter": f"fecha_ingreso ge {desde} and fecha_ingreso lt 2999-01-01T00:00:00-03:00", "$count": "true"}).json()
    assert r["@odata.count"] >= 5
    r = client.get("/bi/v1/tickets", headers=h, params={"$filter": "fecha_ingreso lt 2000-01-01T00:00:00Z"}).json()
    assert r["value"] == []
    r = client.get("/bi/v1/tickets", headers=h, params={"$orderby": "id desc", "$top": "1"}).json()
    assert r["value"][0]["id"] == max(vistos)
    # Lo que no soporta, lo dice claro
    assert client.get("/bi/v1/tickets", headers=h, params={"$filter": "year(fecha_ingreso) eq 2026"}).status_code == 501
    assert client.get("/bi/v1/tickets", headers=h, params={"$filter": "inventada eq 1"}).status_code == 400
    assert client.get("/bi/v1/tickets", headers=h, params={"$select": "inventada"}).status_code == 400
    assert client.get("/bi/v1/noexiste", headers=h).status_code == 404


def test_clientes_solo_si_el_token_lo_permite_y_revocar(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    make_ticket(cli)
    anonimo = _token(client, admin, "Anónimo")
    completo = _token(client, admin, "Con clientes", clientes=True)
    fila = client.get("/bi/v1/tickets", headers=_basic(anonimo["token"])).json()["value"][-1]
    assert "cliente" not in fila and "cliente_email" not in fila and fila["cliente_id"]
    fila = client.get("/bi/v1/tickets", headers={"Authorization": f"Bearer {completo['token']}"}).json()["value"][-1]
    assert "cliente" in fila and "cliente_email" in fila
    lista = client.get("/bi/tokens", headers=admin).json()
    usado = next(x for x in lista if x["id"] == anonimo["id"])
    assert usado["ultimo_uso"] and "token" not in usado
    assert client.delete(f"/bi/tokens/{anonimo['id']}", headers=admin).status_code == 204
    assert client.get("/bi/v1/", headers=_basic(anonimo["token"])).status_code == 401
    assert next(x for x in client.get("/bi/tokens", headers=admin).json() if x["id"] == anonimo["id"])["revocado_en"]
    cli_h, _ = make_user()
    assert client.post("/bi/tokens", headers=cli_h, json={"nombre": "x"}).status_code == 403


def test_montos_en_dolares_y_cotizacion_diaria(client, admin):
    db = database.SessionLocal()
    try:
        db.query(models.Cotizacion).delete()
        h0 = hoy()
        viernes = h0 - timedelta(days=(h0.weekday() - 4) % 7 or 7)
        db.add(models.Cotizacion(fecha=viernes - timedelta(days=7), valor=1000, fuente="manual"))
        db.commit()
        rep = models.Repuesto(nombre="Rep BI", codigo="BI-1", stock=3, precio=2000, proveedor="Prov BI")
        db.add(rep)
        db.commit()
        db.add(models.StockDiario(fecha=viernes, repuesto_id=rep.id, stock=3, costo_unitario=2000))
        db.commit()
    finally:
        db.close()
    h = _basic(_token(client, admin)["token"])
    r = client.get("/bi/v1/stock_diario", headers=h, params={"$filter": f"fecha eq {viernes.isoformat()}"}).json()
    fila = next(x for x in r["value"] if x["repuesto"] == "Rep BI")
    assert fila["valor"] == 6000 and fila["valor_usd"] == 6 and fila["fecha"] == viernes.isoformat()
    cot = client.get("/bi/v1/cotizaciones", headers=h).json()["value"]
    assert cot[0]["fecha"] == (viernes - timedelta(days=7)).isoformat()
    assert len(cot) == (h0 - (viernes - timedelta(days=7))).days + 1             # una fila por día hasta hoy
    assert all(x["valor"] == 1000 for x in cot) and cot[0]["dia_habil_con_dato"] and not cot[1]["dia_habil_con_dato"]


def test_historial_con_duracion(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli)
    for estado in ("En revisión", "Aprobado para RMA"):
        assert client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": estado}).status_code in (200, 204)
    h = _basic(_token(client, admin)["token"])
    filas = [x for x in client.get("/bi/v1/historial_estados", headers=h).json()["value"] if x["ticket_id"] == t["id"]]
    assert len(filas) >= 2
    assert filas[0]["hasta"] == filas[1]["desde"] and filas[0]["horas"] is not None
    assert filas[-1]["hasta"] is None and filas[-1]["horas"] is None              # el estado actual sigue abierto


def test_lo_aprobado_a_la_noche_toma_el_mismo_dolar_que_finanzas(client, admin, make_user, make_ticket):
    """A las 22:30 en Argentina ya es el día siguiente en UTC: el dólar es el del día del negocio."""
    from datetime import datetime, time
    from backend.app.services import horas
    cli, _ = make_user()
    t = make_ticket(cli)
    dia = hoy() - timedelta(days=2)
    db = database.SessionLocal()
    try:
        guardadas = [(c.fecha, c.valor, c.fuente) for c in db.query(models.Cotizacion).all()]
        aprobados = db.query(models.Presupuesto).filter_by(estado="aprobado")
        otros = [p.id for p in aprobados]
        aprobados.update({"estado": "borrador"})            # que Finanzas sume solo este
        db.query(models.Cotizacion).delete()
        db.add_all([models.Cotizacion(fecha=dia, valor=1000, fuente="manual"),
                    models.Cotizacion(fecha=dia + timedelta(days=1), valor=2000, fuente="manual")])
        p = models.Presupuesto(ticket_id=t["id"], estado="aprobado", version=1)
        p.fecha_creacion = p.fecha_actualizacion = horas.a_utc(datetime.combine(dia, time(22, 30)))
        db.add(p)
        db.flush()
        db.add(models.PresupuestoItem(presupuesto_id=p.id, descripcion="Arreglo", cantidad=1, costo_interno=0, precio_cliente=6000))
        db.commit()
        h = _basic(_token(client, admin)["token"])
        fila = next(x for x in client.get("/bi/v1/presupuesto_items", headers=h).json()["value"] if x["ticket_id"] == t["id"])
        finanzas = client.get("/budget/stats/financiero", headers=admin, params={"moneda": "USD"}).json()
        assert fila["precio_usd"] == finanzas["ingreso_total"] == 6
    finally:
        db.rollback()
        db.query(models.PresupuestoItem).filter_by(descripcion="Arreglo").delete()
        db.query(models.Presupuesto).filter_by(ticket_id=t["id"]).delete()
        db.query(models.Presupuesto).filter(models.Presupuesto.id.in_(otros)).update({"estado": "aprobado"})
        db.query(models.Cotizacion).delete()
        db.add_all([models.Cotizacion(fecha=f, valor=v, fuente=o) for f, v, o in guardadas])
        db.commit()
        db.close()


@pytest.mark.parametrize("zona", ["", "Z", "-03:00", "+02:00"])
def test_actualizacion_incremental_de_stock_diario(client, admin, zona):
    """stock_diario[fecha] es fecha y RangeStart / RangeEnd son fecha y hora."""
    dias = [hoy() - timedelta(days=400 - n) for n in range(3)]
    db = database.SessionLocal()
    rep = models.Repuesto(nombre="Rep incremental", codigo=f"INC-{zona or 'x'}", stock=1, precio=1, proveedor="")
    db.add(rep)
    db.flush()
    db.add_all([models.StockDiario(fecha=d, repuesto_id=rep.id, stock=1, costo_unitario=1) for d in dias])
    db.commit()
    rid = rep.id
    db.close()
    h = _basic(_token(client, admin)["token"])
    f = f"fecha ge {dias[1]}T00:00:00{zona} and fecha lt {dias[2]}T00:00:00{zona} and repuesto_id eq {rid}"
    r = client.get("/bi/v1/stock_diario", headers=h, params={"$filter": f})
    assert r.status_code == 200, r.text
    assert [x["fecha"] for x in r.json()["value"]] == [dias[1].isoformat()]
