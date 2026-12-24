"""Los números del panel dicen lo de hoy: qué está abierto, en el banco y en los últimos 90 días."""
import uuid
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.services import reportes
from backend.app.timeutils import utcnow


def _panel(client, h):
    return client.get("/tickets/stats/dashboard", headers=h).json()


def _estado(client, admin, t, estado):
    r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": estado})
    assert r.status_code == 200, r.text


@pytest.fixture
def tecnico(make_user):
    return make_user("tecnico")


def test_la_carga_cuenta_solo_lo_que_esta_en_el_banco(client, admin, tecnico, make_user, make_ticket):
    _, tec = tecnico
    h, _ = make_user()
    antes = _panel(client, admin)
    for i, estado in enumerate(["Cerrado", "Cerrado", "Cancelado", "Reparado", "Enviado al cliente", "En reparación"]):
        t = make_ticket(h, serie=f"CARGA-{i}")
        assert client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tec["id"]}).status_code == 200
        _estado(client, admin, t, estado)
    make_ticket(h, serie="CARGA-sin")
    d = _panel(client, admin)
    assert d["tickets_por_tecnico"][tec["nombre"]] == 1
    assert d["tickets_por_tecnico"]["Sin asignar"] == antes["tickets_por_tecnico"].get("Sin asignar", 0) + 1
    f, f0 = d["fuera_del_banco"], antes["fuera_del_banco"]
    assert (f["listos"], f["enviados"], f["fabricante"]) == (f0["listos"] + 1, f0["enviados"] + 1, f0["fabricante"])
    # Los cuatro grupos suman los abiertos, los mismos que muestra el acceso Tickets
    abiertos = client.get("/users/me/accesos", headers=admin).json()["abiertos"]
    assert sum(d["tickets_por_tecnico"].values()) + sum(f.values()) == d["abiertos"] == abiertos


def test_un_final_propio_del_taller_no_cuenta_como_abierto(client, admin, make_user, make_ticket):
    e = client.post("/config/estados", headers=admin, json={"valor": f"Donado {uuid.uuid4().hex[:4]}", "etiqueta": "Donado", "es_final": True}).json()
    antes = _panel(client, admin)
    t = make_ticket(make_user()[0], serie="FINAL-1")
    _estado(client, admin, t, e["valor"])
    d = _panel(client, admin)
    assert d["abiertos"] == antes["abiertos"] and d["tickets_por_tecnico"] == antes["tickets_por_tecnico"]


def test_el_tiempo_de_reparacion_es_la_mediana_de_90_dias(client, admin, make_user, make_ticket):
    h, _ = make_user()
    T = models.Ticket
    with database.SessionLocal() as db:       # lo que cerraron otras pruebas no cuenta acá
        viejos = {t.id: t.fecha_cierre for t in db.query(T).filter(T.fecha_cierre.isnot(None))}
        db.query(T).filter(T.id.in_(viejos)).update({"fecha_cierre": utcnow() - timedelta(days=400)}, synchronize_session=False)
        db.commit()
        assert reportes.tiempo_de_reparacion(db) == {"horas": None, "casos": 0}
    try:
        for i, (horas, hace) in enumerate([(10, 1), (20, 2), (3000, 3), (1, 120)]):       # el último, fuera de los 90 días
            t = make_ticket(h, serie=f"MED-{i}")
            _estado(client, admin, t, "Cerrado")
            with database.SessionLocal() as db:
                x = db.get(T, t["id"])
                x.fecha_cierre = utcnow() - timedelta(days=hace)
                x.fecha_creacion = x.fecha_cierre - timedelta(hours=horas)
                db.commit()
        assert _panel(client, admin)["tiempo_reparacion"] == {"horas": 20.0, "casos": 3}
    finally:
        with database.SessionLocal() as db:
            for id_, f in viejos.items():
                db.get(T, id_).fecha_cierre = f
            db.commit()


def test_las_fallas_son_de_los_ultimos_90_dias(client, admin, make_user):
    h, _ = make_user()
    nombre = f"Modelo {uuid.uuid4().hex[:6]}"
    ids = [client.post("/tickets/", headers=h, json={"numero_serie": f"F{i}", "fecha_compra": "2026-01-01T00:00:00",
                                                     "descripcion": "x", "producto": nombre}).json()["id"] for i in range(30)]
    assert _panel(client, admin)["fallas_por_producto"][nombre] == 30
    with database.SessionLocal() as db:
        db.query(models.Ticket).filter(models.Ticket.id.in_(ids[1:])).update(
            {"fecha_creacion": utcnow() - timedelta(days=100)}, synchronize_session=False)
        db.commit()
    assert _panel(client, admin)["fallas_por_producto"].get(nombre, 1) == 1


def test_el_monto_del_presupuesto_es_solo_del_administrador(client, admin, tecnico, make_user, make_ticket):
    t = make_ticket(make_user()[0])
    client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin, json={"items": [
        {"descripcion": "Pantalla", "cantidad": 2, "precio_cliente": 100}]})
    client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "enviado"})
    fila = lambda h: next((x for x in client.get("/tickets/presupuestos/pendientes", headers=h).json() if x["id"] == t["id"]), None)  # noqa: E731
    assert fila(admin)["total"] == 200
    assert "total" not in fila(tecnico[0])
    _estado(client, admin, t, "Cancelado")
    assert fila(admin) is None
