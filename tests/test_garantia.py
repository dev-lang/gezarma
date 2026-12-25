"""Garantía de la reparación (reingreso dentro del plazo) y garantía de compra."""
import uuid
from datetime import date, datetime, timedelta

import pytest

from backend.app import database, models
from backend.app.services import email, ticket_service
from backend.app.timeutils import now_local, utcnow
from test_email import smtp  # noqa: F401  (fixture)
from test_rendimiento import contar_consultas


def _cerrado_hace(ticket_id, dias):
    db = database.SessionLocal()
    try:
        db.get(models.Ticket, ticket_id).fecha_cierre = utcnow() - timedelta(days=dias)
        db.commit()
    finally:
        db.close()


def _reparado_y_cerrado(client, admin, tecnico_id, t):
    client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tecnico_id})
    client.put(f"/tickets/{t['id']}/diagnostic", headers=admin, json={"diagnostico": "Cambio de conector de carga"})
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Cerrado"})


def test_reingreso_dentro_del_plazo(client, admin, make_user, make_ticket, smtp):  # noqa: F811
    h, _ = make_user()
    tec_h, tec = make_user(rol="tecnico")
    t1 = make_ticket(h, serie="GAR-100")
    _reparado_y_cerrado(client, admin, tec["id"], t1)
    _cerrado_hace(t1["id"], 30)
    t2 = make_ticket(h, serie=" gar-100")                 # mismo equipo (mayúsculas y espacios no importan)
    assert t2["reingreso_garantia"] is True
    assert t2["reingreso_de"] == t1["id"] and t2["rma_reingreso_de"] == t1["numero_rma"]
    assert t2["ticket_relacionado"] == t1["id"] and t2["prioridad"] == "Alta"
    notifs = client.get("/notifications/", headers=tec_h).json()
    assert any(n["titulo"] == f"Reingreso en garantía: {t2['numero_rma']}" for n in notifs)
    hist = client.get(f"/tickets/{t2['id']}/history", headers=admin).json()
    assert any("Reingreso en garantía" in (x["detalle"] or "") for x in hist)
    email.esperar_envios()
    m = smtp.para(tec["email"])[-1]
    assert "Reingreso en garantía" in m["Subject"] and "Cambio de conector" in m.get_body(("plain",)).get_content()
    # Sale en la orden de ingreso y en el comprobante
    for doc in ("ingreso", "ticket_ingreso"):
        r = client.get(f"/tickets/{t2['id']}/documentos/{doc}?formato=html", headers=admin)
        assert f"Reingreso en garantía de la reparación {t1['numero_rma']}" in r.text


def test_fuera_de_plazo_o_sin_cerrar_no_es_reingreso(client, admin, make_user, make_ticket):
    h, _ = make_user()
    _, tec = make_user(rol="tecnico")
    viejo = make_ticket(h, serie="GAR-200")
    _reparado_y_cerrado(client, admin, tec["id"], viejo)
    _cerrado_hace(viejo["id"], 91)
    assert make_ticket(h, serie="GAR-200")["reingreso_garantia"] is False
    abierto = make_ticket(h, serie="GAR-300")
    assert abierto["reingreso_garantia"] is False
    assert make_ticket(h, serie="GAR-300")["reingreso_garantia"] is False   # el anterior sigue abierto
    cancelado = make_ticket(h, serie="GAR-400")
    client.put(f"/tickets/{cancelado['id']}/status", headers=admin, json={"estado": "Cancelado"})
    assert make_ticket(h, serie="GAR-400")["reingreso_garantia"] is False


def test_plazo_configurable_y_desactivable(client, admin, make_user, make_ticket):
    h, _ = make_user()
    _, tec = make_user(rol="tecnico")
    t1 = make_ticket(h, serie="GAR-500")
    _reparado_y_cerrado(client, admin, tec["id"], t1)
    _cerrado_hace(t1["id"], 100)
    client.put("/config/ajustes", headers=admin, json={"garantia_reparacion_dias": 180})
    try:
        assert make_ticket(h, serie="GAR-500")["reingreso_garantia"] is True
        client.put("/config/ajustes", headers=admin, json={"garantia_reparacion_dias": 0})
        assert make_ticket(h, serie="GAR-500")["reingreso_garantia"] is False
    finally:
        client.put("/config/ajustes", headers=admin, json={"garantia_reparacion_dias": 90})


def test_urgente_se_mantiene(client, admin, make_user):
    """Si el taller lo carga como Urgente (el cliente no elige prioridad), no baja a Alta."""
    h, cli = make_user()
    _, tec = make_user(rol="tecnico")
    cuerpo = {"producto": "X", "numero_serie": "GAR-600", "fecha_compra": "2026-01-01T00:00:00", "descripcion": "No enciende"}
    t1 = client.post("/tickets/", headers=h, json=cuerpo).json()
    _reparado_y_cerrado(client, admin, tec["id"], t1)
    t2 = client.post("/mostrador/ingreso", headers=admin,
                     json={"cliente_id": cli["id"], "ticket": {**cuerpo, "prioridad": "Urgente"}}).json()
    assert t2["reingreso_garantia"] is True and t2["prioridad"] == "Urgente"


def test_no_cruza_clientes(client, admin, make_user, make_ticket):
    """Con el N° de serie de un equipo ajeno no se obtiene su RMA."""
    victima, _ = make_user()
    otro, _ = make_user()
    _, tec = make_user(rol="tecnico")
    t1 = make_ticket(victima, serie="GAR-AJENO")
    _reparado_y_cerrado(client, admin, tec["id"], t1)
    t2 = make_ticket(otro, serie="GAR-AJENO")
    assert t2["reingreso_garantia"] is False and t2["rma_reingreso_de"] is None
    assert t2["ticket_relacionado"] is None and t2["rma_relacionado"] is None
    hist = client.get(f"/tickets/{t2['id']}/history", headers=otro).json()
    assert not any(t1["numero_rma"] in (x["detalle"] or "") for x in hist)


# ── Garantía de compra: vencimiento, corrección de la fecha y vista previa ───
def _producto(client, admin, meses):
    r = client.post("/products/", headers=admin, json={"marca": "GC", "modelo": f"GC-{uuid.uuid4().hex[:6]}",
                                                       "categoria": "X", "periodo_garantia_meses": meses})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _compra(hace_meses, dias=0):
    """Día de compra de hace N meses (medianoche, hora del taller)."""
    hoy = now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    return ticket_service.sumar_meses(hoy, -hace_meses) + timedelta(days=dias)


def _alta(client, h, compra, producto_id=None):
    r = client.post("/tickets/", headers=h, json={"producto_id": producto_id, "producto": "GC", "descripcion": "No enciende",
                                                  "numero_serie": f"GC-{uuid.uuid4().hex[:8]}", "fecha_compra": compra.isoformat()})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("meses", [12, 24, 36, None])
def test_vencimiento_segun_el_producto(client, admin, make_user, meses):
    h, _ = make_user()
    pid = _producto(client, admin, meses) if meses else None
    t = _alta(client, h, datetime(2024, 2, 29), pid)
    esperado = ticket_service.sumar_meses(datetime(2024, 2, 29), meses or 12).date().isoformat()
    for quien in (h, admin):
        d = client.get(f"/tickets/{t['id']}", headers=quien).json()
        assert (d["garantia_meses"], d["garantia_vence"]) == (meses or 12, esperado)
    fila = next(x for x in client.get("/tickets/", headers=h).json() if x["id"] == t["id"])
    assert fila["garantia_vence"] == esperado


def test_el_dia_que_vence_todavia_esta_en_garantia():
    compra, G = datetime(2025, 3, 12), ticket_service.calcular_garantia
    assert G(None, compra, datetime(2026, 3, 12, 18)) == (12, date(2026, 3, 12), True)
    assert G(None, compra, datetime(2026, 3, 13))[2] is False
    # Sin garantía (0 meses) no cubre ni el día de la compra; un período absurdo no da error
    assert G(models.Producto(periodo_garantia_meses=0), compra, compra)[2] is False
    assert G(models.Producto(periodo_garantia_meses=10**6), compra, compra)[2] is True


def test_corregir_la_fecha_de_compra(client, admin, make_user):
    h, _ = make_user()
    vieja, nueva = _compra(20), _compra(3)
    t = _alta(client, h, vieja)
    url = f"/tickets/{t['id']}"
    assert t["en_garantia"] is False and t["prioridad"] == "Normal"
    d = client.patch(f"{url}/fields", headers=admin, json={"fecha_compra": nueva.date().isoformat()}).json()
    assert d["en_garantia"] is True and d["prioridad"] == "Normal"      # la prioridad no se recalcula
    assert d["fecha_compra"] == nueva.isoformat()
    assert d["garantia_vence"] == ticket_service.sumar_meses(nueva, 12).date().isoformat()
    eventos = lambda: {x["campo"]: (x["valor_anterior"], x["valor_nuevo"])  # noqa: E731
                       for x in client.get(f"{url}/history", headers=admin).json() if x["campo"]}
    assert eventos() == {"fecha_compra": (f"{vieja:%d/%m/%Y}", f"{nueva:%d/%m/%Y}"), "en_garantia": ("No", "Sí")}
    # La misma fecha no agrega eventos
    n = len(client.get(f"{url}/history", headers=admin).json())
    client.patch(f"{url}/fields", headers=admin, json={"fecha_compra": nueva.isoformat() + "Z"})
    assert len(client.get(f"{url}/history", headers=admin).json()) == n


def test_la_correccion_se_evalua_al_dia_del_ingreso(client, admin, make_user):
    """Si entró en garantía, corregir la fecha meses después no se la saca."""
    h, _ = make_user()
    t = _alta(client, h, _compra(1))
    db = database.SessionLocal()
    try:
        db.get(models.Ticket, t["id"]).fecha_creacion = utcnow() - timedelta(days=200)
        db.commit()
    finally:
        db.close()
    compra = _compra(14)      # hoy vencida; hace 200 días, no
    d = client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"fecha_compra": compra.isoformat()}).json()
    assert d["en_garantia"] is True and d["garantia_vence"] < now_local().date().isoformat()


def test_correccion_invalida_o_sin_permiso(client, admin, make_user):
    h, _ = make_user()
    t = _alta(client, h, _compra(2))
    url = f"/tickets/{t['id']}/fields"
    for valor, texto in [("2099-01-01", "futura"), ("1985-01-01", "demasiado vieja"), (None, "Falta")]:
        r = client.patch(url, headers=admin, json={"fecha_compra": valor, "descripcion": "otra"})
        assert r.status_code == 400 and texto in r.json()["detail"]
    assert client.patch(url, headers=h, json={"fecha_compra": "2025-01-01"}).status_code == 403
    d = client.get(f"/tickets/{t['id']}", headers=admin).json()
    assert d["fecha_compra"] == t["fecha_compra"] and d["descripcion"] == t["descripcion"]


def test_vista_previa_coincide_con_el_alta(client, admin, make_user):
    h, _ = make_user()
    pid = _producto(client, admin, 36)
    url = "/tickets/garantia/calculo"
    for producto, compra in [(pid, _compra(30)), (pid, _compra(40)), (None, _compra(30))]:
        params = {"fecha_compra": compra.date().isoformat(), **({"producto_id": producto} if producto else {})}
        c = client.get(url, headers=admin, params=params).json()
        t = _alta(client, h, compra, producto)
        assert c == {"meses": t["garantia_meses"], "vence": t["garantia_vence"], "en_garantia": t["en_garantia"]}
    assert client.get(url, headers=h, params={"fecha_compra": "2025-01-01"}).status_code == 403
    assert client.get(url, params={"fecha_compra": "2025-01-01"}).status_code == 401
    assert client.get(url, headers=admin, params={"fecha_compra": "2099-01-01"}).status_code == 400
    assert client.get(url, headers=admin, params={"fecha_compra": "2025-01-01", "producto_id": 10**6}).status_code == 400


def test_listado_con_productos_sin_consultas_extra(client, admin, make_user):
    h, _ = make_user()
    totales = []
    for _ in range(2):
        for _ in range(3):
            _alta(client, h, _compra(2), _producto(client, admin, 24))
        with contar_consultas() as c:
            client.get("/tickets/", headers=h)
        totales.append(c["total"])
    assert totales[0] == totales[1]
