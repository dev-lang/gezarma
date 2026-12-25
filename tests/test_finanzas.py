"""Finanzas dice la verdad: qué suma, de cuándo, y lo mismo que Power BI."""
from datetime import date, datetime, time

import pytest

from backend.app import database, models
from backend.app.services import horas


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
