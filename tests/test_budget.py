"""Presupuestos: el cliente ve el precio, nunca el costo interno ni la ganancia."""
import pytest


@pytest.fixture
def ticket_con_presupuesto(client, admin, make_user, make_ticket):
    a, _ = make_user()
    t = make_ticket(a)
    client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin, json={
        "notas": "n", "items": [{"descripcion": "Pantalla", "cantidad": 1,
                                 "costo_interno": 80, "precio_cliente": 150}]})
    client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "enviado"})
    return a, t["id"]


def test_cliente_no_recibe_costos(client, ticket_con_presupuesto):
    a, tid = ticket_con_presupuesto
    p = client.get(f"/budget/tickets/{tid}/presupuesto", headers=a).json()
    assert p["precio_total"] == 150
    assert p["costo_total"] is None and p["ganancia"] is None and p["versiones"] == []
    assert all(i["costo_interno"] is None and i["costo_total"] is None for i in p["items"])


def test_taller_si_ve_costos(client, admin, ticket_con_presupuesto):
    _, tid = ticket_con_presupuesto
    p = client.get(f"/budget/tickets/{tid}/presupuesto", headers=admin).json()
    assert p["costo_total"] == 80 and p["ganancia"] == 70


def test_plantillas_con_costos_solo_para_taller(client, make_user):
    cli, _ = make_user()
    tec, _ = make_user("tecnico")
    assert client.get("/budget/plantillas", headers=cli).status_code == 403
    assert client.get("/budget/plantillas", headers=tec).status_code == 200


def test_otro_cliente_no_aprueba_presupuesto_ajeno(client, make_user, ticket_con_presupuesto):
    _, tid = ticket_con_presupuesto
    b, _ = make_user()
    r = client.patch(f"/budget/tickets/{tid}/presupuesto/estado", headers=b, json={"estado": "aprobado"})
    assert r.status_code == 403


def test_cliente_solo_aprueba_o_rechaza(client, ticket_con_presupuesto):
    a, tid = ticket_con_presupuesto
    url = f"/budget/tickets/{tid}/presupuesto/estado"
    assert client.patch(url, headers=a, json={"estado": "borrador", "version": 2}).status_code == 403
    r = client.patch(url, headers=a, json={"estado": "aprobado", "version": 2})
    assert r.status_code == 200 and r.json()["ganancia"] is None


# ── El servicio, sin pasar por HTTP ───────────────────────────────────────────

def test_servicio_estadisticas_coinciden_con_el_endpoint(client, admin, ticket_con_presupuesto):
    from backend.app.database import SessionLocal
    from backend.app.services import presupuestos
    _, tid = ticket_con_presupuesto
    with SessionLocal() as db:
        antes = presupuestos.estadisticas_financieras(db)
    r = client.patch(f"/budget/tickets/{tid}/presupuesto/estado", headers=admin, json={"estado": "aprobado"})
    assert r.status_code == 200
    with SessionLocal() as db:
        despues = presupuestos.estadisticas_financieras(db)
    assert despues["tickets_con_presupuesto"] == antes["tickets_con_presupuesto"] + 1
    assert round(despues["ingreso_total"] - antes["ingreso_total"], 2) == 150
    assert round(despues["costo_total"] - antes["costo_total"], 2) == 80
    assert round(despues["ganancia_total"] - antes["ganancia_total"], 2) == 70
    assert client.get("/budget/stats/financiero", headers=admin).json() == despues


def test_servicio_guarda_version_sin_commit(ticket_con_presupuesto):
    from backend.app import models
    from backend.app.database import SessionLocal
    from backend.app.services import presupuestos
    _, tid = ticket_con_presupuesto
    with SessionLocal() as db:
        p = db.query(models.Presupuesto).filter_by(ticket_id=tid).first()
        cuantas = len(p.versiones)
        presupuestos.guardar_version(db, p, p.creado_por)
        db.flush()
        db.refresh(p)
        assert len(p.versiones) == cuantas + 1
        nueva = max(p.versiones, key=lambda v: v.id)
        assert nueva.items_snapshot[0]["precio_total"] == 150 and nueva.version == p.version
        db.rollback()
        db.refresh(p)
        assert len(p.versiones) == cuantas   # quien llama decide el commit


# ── Cantidades y envío ───────────────────────────────────────────────────────

def test_no_se_envia_un_presupuesto_sin_items(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0])
    url = f"/budget/tickets/{t['id']}/presupuesto"
    assert client.post(url, headers=admin, json={"items": []}).status_code == 200      # el borrador sí se puede guardar
    r = client.patch(url + "/estado", headers=admin, json={"estado": "enviado"})
    assert r.status_code == 400 and "no tiene ítems" in r.json()["detail"]


def test_una_hora_y_media_vale_una_hora_y_media(client, admin, make_user, make_ticket):
    """En la API, el papel y el feed de Power BI."""
    import base64
    t = make_ticket(make_user()[0])
    url = f"/budget/tickets/{t['id']}/presupuesto"
    p = client.post(url, headers=admin, json={"items": [
        {"descripcion": "Mano de obra", "cantidad": 1.5, "costo_interno": 1000, "precio_cliente": 10000}]}).json()
    assert p["items"][0]["cantidad"] == 1.5 and p["precio_total"] == 15000
    papel = client.get(f"/tickets/{t['id']}/documentos/presupuesto", headers=admin, params={"formato": "html"}).text
    assert ">1,5<" in papel and "15.000,00" in papel
    token = client.post("/bi/tokens", headers=admin, json={"nombre": "x", "incluir_clientes": False}).json()["token"]
    h = {"Authorization": "Basic " + base64.b64encode(f"p:{token}".encode()).decode()}
    fila = client.get("/bi/v1/presupuesto_items", headers=h, params={"$filter": f"ticket_id eq {t['id']}"}).json()["value"][0]
    assert fila["cantidad_decimal"] == 1.5 and fila["precio"] == 15000
    assert fila["cantidad"] == 1                         # el tipo de siempre: es parte del contrato
