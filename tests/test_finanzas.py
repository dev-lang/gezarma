"""Finanzas dice la verdad: qué suma, de cuándo, y lo mismo que Power BI."""
import base64
from datetime import date, datetime, time

import pytest

from backend.app import database, models
from backend.app.config import ROOT_DIR
from backend.app.services import horas, presupuestos
from backend.app.timeutils import now_local, utc_to_local


def hoy():
    return now_local().date()


@pytest.fixture
def aprobados(client, admin, make_user, make_ticket):
    """Deja a Finanzas mirando solo lo que carga la prueba. Devuelve cargar(fecha local, precio, costo, hora)."""
    cli, _ = make_user()
    db = database.SessionLocal()
    otros = [p.id for p in db.query(models.Presupuesto).filter_by(estado="aprobado")]
    db.query(models.Presupuesto).filter(models.Presupuesto.id.in_(otros)).update({"estado": "borrador"})
    db.commit()
    creados = []

    def cargar(dia, precio, costo=0, hora=time(12)):
        t = make_ticket(cli)
        p = models.Presupuesto(ticket_id=t["id"], estado="aprobado", version=1)
        p.fecha_creacion = p.fecha_actualizacion = horas.a_utc(datetime.combine(dia, hora))
        p.items = [models.PresupuestoItem(descripcion="Arreglo", cantidad=1, costo_interno=costo, precio_cliente=precio)]
        db.add(p)
        db.commit()
        creados.append(p.id)
        return t["id"]
    yield cargar
    db.rollback()
    for i in creados:
        db.delete(db.get(models.Presupuesto, i))
    db.query(models.Presupuesto).filter(models.Presupuesto.id.in_(otros)).update({"estado": "aprobado"})
    db.commit()
    db.close()


def _stats(client, admin, **q):
    r = client.get("/budget/stats/financiero", headers=admin, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _estado(client, admin, tid, estado):
    r = client.put(f"/tickets/{tid}/status", headers=admin, json={"estado": estado})
    assert r.status_code == 200, r.text


def test_lo_aprobado_de_un_ticket_cancelado_no_suma(client, admin, aprobados):
    a, b = aprobados(date(2026, 3, 5), 1000, 400), aprobados(date(2026, 3, 6), 500, 100)
    antes = _stats(client, admin)
    assert (antes["ingreso_total"], antes["tickets_con_presupuesto"]) == (1500, 2)
    assert antes["cancelados"] == {"cantidad": 0, "ingreso": 0, "costo": 0}
    _estado(client, admin, b, "Cancelado")
    s = _stats(client, admin)
    assert (s["ingreso_total"], s["costo_total"], s["ganancia_total"], s["tickets_con_presupuesto"]) == (1000, 400, 600, 1)
    assert s["cancelados"] == {"cantidad": 1, "ingreso": 500, "costo": 100} and s["ingresos_por_mes"] == {"2026-03": 1000}
    # Otros finales suman igual, y al reabrir el cancelado vuelve a sumar
    _estado(client, admin, a, "Cerrado")
    _estado(client, admin, b, "En revisión")
    assert _stats(client, admin) == antes


def test_dice_si_los_montos_llevan_iva(client, admin):
    assert _stats(client, admin)["con_iva"] is True
    client.put("/config/ajustes", headers=admin, json={"precios_con_iva": "sin"})
    try:
        assert _stats(client, admin)["con_iva"] is False
    finally:
        client.put("/config/ajustes", headers=admin, json={"precios_con_iva": "con"})


# ── El período ───────────────────────────────────────────────────────────────

def test_sin_periodo_responde_todo_y_sin_comparar(client, admin, aprobados):
    aprobados(date(2024, 1, 31), 100, 10)
    aprobados(hoy(), 900, 90)
    s = _stats(client, admin)
    assert s == _stats(client, admin, periodo="todo") and s["anterior"] is None and s["desde"] is None
    assert s["ingreso_total"] == 1000 == sum(s["ingresos_por_mes"].values())
    mes = _stats(client, admin, periodo="mes")
    assert mes["ingreso_total"] == 900 and mes["tickets_con_presupuesto"] == 1 and mes["hasta"] == hoy().isoformat()
    assert mes["ingresos_por_mes"] == s["ingresos_por_mes"]          # la tabla sigue mostrando todos los meses
    assert client.get("/budget/stats/financiero?periodo=siempre", headers=admin).status_code == 422


@pytest.mark.parametrize("dia, periodo, actual, anterior", [
    (date(2026, 12, 22), "mes", ("2026-12-01", "2026-12-22"), ("2026-11-01", "2026-11-22")),
    (date(2026, 3, 31), "mes", ("2026-03-01", "2026-03-31"), ("2026-02-01", "2026-02-28")),
    (date(2026, 1, 5), "mes", ("2026-01-01", "2026-01-05"), ("2025-12-01", "2025-12-05")),
    (date(2026, 3, 10), "mes_pasado", ("2026-02-01", "2026-02-28"), ("2026-01-01", "2026-01-31")),
    (date(2026, 1, 31), "mes_pasado", ("2025-12-01", "2025-12-31"), ("2025-11-01", "2025-11-30")),
])
def test_contra_que_se_compara(dia, periodo, actual, anterior):
    db = database.SessionLocal()
    s = presupuestos.estadisticas_financieras(db, periodo=periodo, hoy=dia)
    db.close()
    assert (s["desde"], s["hasta"]) == actual and (s["anterior"]["desde"], s["anterior"]["hasta"]) == anterior


def test_el_tramo_del_mes_anterior_va_por_dias_completos(aprobados):
    aprobados(date(2026, 5, 1), 1000, 300, time(0, 10))       # cae en mayo, no en abril
    aprobados(date(2026, 5, 22), 10, 0, time(23, 50))
    aprobados(date(2026, 4, 22), 200, 50, time(23, 50))
    aprobados(date(2026, 4, 23), 7000, 0, time(0, 5))         # fuera del tramo
    db = database.SessionLocal()
    s = presupuestos.estadisticas_financieras(db, periodo="mes", hoy=date(2026, 5, 22))
    db.close()
    assert (s["ingreso_total"], s["costo_total"]) == (1010, 300)
    assert {k: s["anterior"][k] for k in ("ingreso", "costo", "ganancia", "cantidad")} == {
        "ingreso": 200, "costo": 50, "ganancia": 150, "cantidad": 1}
    assert s["ingresos_por_mes"] == {"2026-04": 7200, "2026-05": 1010}


def test_los_avisos_son_del_periodo_elegido(client, admin, aprobados):
    db = database.SessionLocal()
    guardadas = [(c.fecha, c.valor, c.fuente) for c in db.query(models.Cotizacion).all()]
    try:
        db.query(models.Cotizacion).delete()
        db.add(models.Cotizacion(fecha=date(2026, 5, 10), valor=1000, fuente="manual"))
        db.commit()
        aprobados(date(2026, 4, 3), 5000)          # sin cotización
        aprobados(date(2026, 5, 12), 5000)
        _estado(client, admin, aprobados(date(2026, 4, 4), 5000), "Cancelado")
        mayo = presupuestos.estadisticas_financieras(db, "USD", "mes", date(2026, 5, 20))
        todo = presupuestos.estadisticas_financieras(db, "USD")
        assert (mayo["ingreso_total"], mayo["sin_cotizacion"], mayo["cancelados"]["cantidad"]) == (5, 0, 0)
        assert (todo["ingreso_total"], todo["sin_cotizacion"], todo["cancelados"]["cantidad"]) == (5, 1, 1)
    finally:
        _restaurar(db, guardadas)


def _restaurar(db, guardadas):
    db.rollback()
    db.query(models.Cotizacion).delete()
    db.add_all([models.Cotizacion(fecha=f, valor=v, fuente=o) for f, v, o in guardadas])
    db.commit()
    db.close()


def test_power_bi_da_el_mismo_numero_que_finanzas(client, admin, aprobados):
    """La cuenta de las medidas de docs/powerbi.md: aprobado, ticket no cancelado, mes de la hora del taller."""
    db = database.SessionLocal()
    guardadas = [(c.fecha, c.valor, c.fuente) for c in db.query(models.Cotizacion).all()]
    try:
        db.query(models.Cotizacion).delete()
        db.add_all([models.Cotizacion(fecha=date(2026, 5, 1), valor=1000, fuente="manual"),
                    models.Cotizacion(fecha=date(2026, 6, 1), valor=2000, fuente="manual")])
        db.commit()
        aprobados(date(2026, 5, 31), 6000, 1000, time(22, 30))       # en UTC ya es junio
        aprobados(date(2026, 6, 2), 8000, 3000)
        _estado(client, admin, aprobados(date(2026, 6, 3), 99000, 1), "Cancelado")
        token = client.post("/bi/tokens", headers=admin, json={"nombre": "finanzas"}).json()["token"]
        h = {"Authorization": "Basic " + base64.b64encode(f"x:{token}".encode()).decode()}
        feed = lambda tabla: client.get(f"/bi/v1/{tabla}", headers=h).json()["value"]
        estados = {t["id"]: t["estado"] for t in feed("tickets")}
        filas = [i for i in feed("presupuesto_items") if i["estado_presupuesto"] == "aprobado" and estados[i["ticket_id"]] != "Cancelado"]
        for moneda, sufijo in (("ARS", ""), ("USD", "_usd")):
            finanzas = _stats(client, admin, moneda=moneda)
            for campo, columna in (("ingresos_por_mes", "precio"), ("costos_por_mes", "costo")):
                meses = {}
                for i in filas:
                    mes = utc_to_local(datetime.fromisoformat(i["fecha_respuesta"])).strftime("%Y-%m")
                    meses[mes] = meses.get(mes, 0) + i[columna + sufijo]
                assert meses == finanzas[campo], (moneda, campo)
        assert finanzas["ingresos_por_mes"] == {"2026-05": 6, "2026-06": 4}
    finally:
        _restaurar(db, guardadas)


def test_la_guia_de_power_bi_usa_la_misma_definicion():
    guia = (ROOT_DIR / "docs" / "powerbi.md").read_text(encoding="utf-8")
    finanzas = guia.split("-- Finanzas")[1].split("Aprobación %")[0]
    medidas = [m for m in finanzas.split("CALCULATE")[1:] if '"aprobado"' in m]
    assert len(medidas) >= 6 and all('tickets[estado] <> "Cancelado"' in m or 'tickets[estado] = "Cancelado"' in m for m in medidas)
