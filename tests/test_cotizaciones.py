"""Cotización del dólar: lectura de la API del BCRA (simulada), carga diaria,
carga manual y montos de Finanzas en dólares."""
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from backend.app import database, models
from backend.app.services import cotizaciones as svc
from backend.app.services.horas import hoy


def _respuesta(dias, offset=0, total=None):
    """Arma una respuesta como la de la API de evolución de moneda."""
    return {"status": 200,
            "metadata": {"resultset": {"count": total if total is not None else len(dias), "offset": offset, "limit": 1000}},
            "results": [{"fecha": d.isoformat(), "detalle": [{"codigoMoneda": "USD", "descripcion": "DOLAR E.E.U.U.",
                                                               "tipoPase": 1.0, "tipoCotizacion": v}]} for d, v in dias]}


@pytest.fixture
def bcra(monkeypatch):
    """La API simulada: devuelve `datos[fecha] = valor` dentro del rango pedido, paginando de a `pagina`."""
    estado = {"datos": {}, "pagina": 1000, "pedidos": [], "error": None}

    def pedir(url):
        if estado["error"]:
            raise svc.ErrorCotizacion(estado["error"])
        q = parse_qs(urlparse(url).query)
        estado["pedidos"].append(q)
        d0, d1 = date.fromisoformat(q["fechadesde"][0]), date.fromisoformat(q["fechahasta"][0])
        off = int(q["offset"][0])
        dias = sorted((d, v) for d, v in estado["datos"].items() if d0 <= d <= d1)
        return _respuesta(dias[off:off + estado["pagina"]], off, len(dias))

    monkeypatch.setattr(svc, "_pedir", pedir)
    monkeypatch.setattr(svc, "_intento", {})
    return estado


def _limpiar():
    db = database.SessionLocal()
    db.query(models.Cotizacion).delete()
    db.commit()
    db.close()


def test_lee_la_api_paginada(bcra):
    base = date(2026, 3, 2)
    bcra["datos"] = {base + timedelta(days=i): 1000 + i for i in range(25)}
    bcra["pagina"] = 10
    filas = svc.traer_bcra(base, base + timedelta(days=40))
    assert len(filas) == 25 and filas[0] == (base, 1000.0) and filas[-1] == (base + timedelta(days=24), 1024.0)
    assert [int(p["offset"][0]) for p in bcra["pedidos"]] == [0, 10, 20]


def test_carga_diaria_y_manual(client, admin, bcra):
    _limpiar()
    h = hoy()
    viernes = h - timedelta(days=(h.weekday() - 4) % 7 or 7)     # el último viernes antes de hoy
    bcra["datos"] = {viernes - timedelta(days=1): 1400.0, viernes: 1410.0}
    r = client.post("/cotizaciones/actualizar", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["nuevas"] == 2
    # La primera vez pide desde una semana antes del dato más viejo (y al menos 37 días)
    assert date.fromisoformat(bcra["pedidos"][0]["fechadesde"][0]) <= viernes - timedelta(days=1)
    # La tarea diaria no repite el pedido el mismo día
    n = len(bcra["pedidos"])
    db = database.SessionLocal()
    try:
        assert svc.tarea_diaria(db) == 0 and len(bcra["pedidos"]) == n
        conv = svc.Conversor(db)
        assert conv.valor(viernes) == 1410 and conv.valor(viernes + timedelta(days=1)) == 1410   # sábado = viernes
        assert conv.valor(date(2000, 1, 1)) is None
    finally:
        db.close()

    # A mano: pisa lo automático y una carga automática después no lo pisa
    assert client.post("/cotizaciones/", headers=admin, json={"filas": [{"fecha": viernes.isoformat(), "valor": 1500}]}).status_code == 200
    bcra["datos"][viernes] = 1420.0
    client.post("/cotizaciones/actualizar", headers=admin)
    d = client.get("/cotizaciones/", headers=admin).json()
    fila = next(f for f in d["filas"] if f["fecha"] == viernes.isoformat())
    assert (fila["valor"], fila["fuente"]) == (1500, "manual")
    assert d["resumen"]["cantidad"] == 2
    futuro = (h + timedelta(days=2)).isoformat()
    assert client.post("/cotizaciones/", headers=admin, json={"filas": [{"fecha": futuro, "valor": 1}]}).status_code == 400
    assert client.post("/cotizaciones/", headers=admin, json={"filas": [{"fecha": h.isoformat(), "valor": 0}]}).status_code == 422
    assert client.delete(f"/cotizaciones/{viernes.isoformat()}", headers=admin).status_code == 204
    assert client.delete(f"/cotizaciones/{viernes.isoformat()}", headers=admin).status_code == 404


def test_si_el_bcra_no_responde_sigue(client, admin, bcra):
    bcra["error"] = "No se pudo conectar con el BCRA (timeout)"
    db = database.SessionLocal()
    try:
        assert svc.tarea_diaria(db) == 0
    finally:
        db.close()
    r = client.post("/cotizaciones/actualizar", headers=admin)
    assert r.status_code == 502 and "BCRA" in r.json()["detail"]
    client.put("/config/ajustes", headers=admin, json={"cotizacion_fuente": "manual"})
    try:
        assert client.post("/cotizaciones/actualizar", headers=admin).status_code == 400
    finally:
        client.put("/config/ajustes", headers=admin, json={"cotizacion_fuente": "bcra"})


def test_finanzas_en_dolares(client, admin, make_user, make_ticket):
    _limpiar()
    a, _ = make_user()
    t = make_ticket(a)
    client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin, json={
        "notas": "", "items": [{"descripcion": "Pantalla", "cantidad": 1, "costo_interno": 80000, "precio_cliente": 150000}]})
    for e in ("enviado", "aprobado"):
        assert client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": e}).status_code == 200
    sin = client.get("/budget/stats/financiero?moneda=USD", headers=admin).json()
    assert sin["moneda"] == "USD" and sin["sin_cotizacion"] >= 1 and sin["ingreso_total"] == 0
    client.post("/cotizaciones/", headers=admin, json={"filas": [{"fecha": (hoy() - timedelta(days=3)).isoformat(), "valor": 1000}]})
    ars = client.get("/budget/stats/financiero", headers=admin).json()
    usd = client.get("/budget/stats/financiero?moneda=USD", headers=admin).json()
    assert usd["sin_cotizacion"] == 0 and ars["moneda"] == "ARS"
    assert usd["ingreso_total"] == pytest.approx(ars["ingreso_total"] / 1000, abs=0.02)
    assert usd["tickets_con_presupuesto"] == ars["tickets_con_presupuesto"]
    assert client.get("/budget/stats/financiero?moneda=EUR", headers=admin).status_code == 422


def test_completa_hacia_atras_si_aparecen_datos_mas_viejos(client, admin, bcra):
    _limpiar()
    h = hoy()
    viejo = h - timedelta(days=200)
    bcra["datos"] = {viejo - timedelta(days=10) + timedelta(days=i): 900.0 + i for i in range(0, 230)}
    client.post("/cotizaciones/", headers=admin, json={"filas": [{"fecha": (h - timedelta(days=5)).isoformat(), "valor": 1500}]})
    db = database.SessionLocal()
    try:
        t = db.query(models.Ticket).first()
        anterior = t.fecha_creacion
        t.fecha_creacion = datetime_de(viejo)
        db.commit()
        n = svc.actualizar(db, forzar=True)
        primera = db.query(models.Cotizacion.fecha).order_by(models.Cotizacion.fecha).first()[0]
        assert n > 150 and primera <= viejo - timedelta(days=7)
        t.fecha_creacion = anterior
        db.commit()
    finally:
        db.close()
    _limpiar()


def datetime_de(d):
    from datetime import datetime
    return datetime(d.year, d.month, d.day, 15, 0)
