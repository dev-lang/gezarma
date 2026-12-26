"""Seguimiento público de reparaciones (sin login)."""
from types import SimpleNamespace

import pytest

from backend.app.routers import public
from conftest import sin_fechas


@pytest.fixture(autouse=True)
def _limpiar_limites():
    public.reiniciar_limites()
    yield
    public.reiniciar_limites()


def _consulta(client, rma, serie):
    return client.get("/public/seguimiento", params={"rma": rma, "serie": serie})


def test_consulta_con_rma_y_serie(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="ABC-123")
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En reparación"})
    client.post(f"/tickets/{t['id']}/comments/", headers=admin, json={"comentario": "secreto", "is_internal": True})
    r = _consulta(client, t["numero_rma"].lower(), " abc-123 ")     # sin importar mayúsculas/espacios
    assert r.status_code == 200
    d = r.json()
    assert d["estado"]["valor"] == "En reparación"
    assert [h["estado"]["valor"] for h in d["historial"]] == ["Nuevo", "En reparación"]
    assert d["historial"][0]["fecha"].endswith("Z")
    texto = str(d)
    for privado in ("secreto", "usuario", "tecnico", "diagnostico", "descripcion", "precio"):
        assert privado not in texto


def test_datos_incorrectos_dan_el_mismo_error(client, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="XYZ")
    r1 = _consulta(client, t["numero_rma"], "OTRA-SERIE")
    r2 = _consulta(client, "RMA-NO-EXISTE", "XYZ")
    assert r1.status_code == r2.status_code == 404
    assert r1.json() == r2.json()


def test_limite_de_intentos_fallidos(client, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="LIM-1")
    for _ in range(public.MAX_FALLOS):
        assert _consulta(client, t["numero_rma"], "mal").status_code == 404
    assert _consulta(client, t["numero_rma"], "LIM-1").status_code == 429   # bloqueado aunque ahora acierte


@pytest.fixture
def reloj(monkeypatch):
    """Reloj falso para el límite: se adelanta con reloj["t"] += segundos."""
    r = {"t": 1000.0}
    monkeypatch.setattr(public, "time", SimpleNamespace(monotonic=lambda: r["t"]))
    return r


def test_consulta_correcta_no_deja_rastro_en_memoria(client, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="MEM-1")
    assert _consulta(client, t["numero_rma"], "MEM-1").status_code == 200
    assert public._fallos == {}


def test_bloqueo_dura_toda_la_ventana_y_despues_se_olvida(client, make_user, make_ticket, reloj):
    cli, _ = make_user()
    t = make_ticket(cli, serie="VEN-1")
    for _ in range(public.MAX_FALLOS):
        assert _consulta(client, t["numero_rma"], "mal").status_code == 404
    reloj["t"] += public.VENTANA_SEG            # justo en el borde sigue bloqueada, aunque ya hubo limpieza
    assert _consulta(client, t["numero_rma"], "VEN-1").status_code == 429
    reloj["t"] += 1
    assert _consulta(client, t["numero_rma"], "VEN-1").status_code == 200
    assert public._fallos == {}


def test_la_limpieza_saca_solo_las_ips_vencidas(reloj):
    for i in range(300):
        public._registrar_fallo(f"10.1.{i // 256}.{i % 256}")
    reloj["t"] += public.VENTANA_SEG - 10
    for _ in range(public.MAX_FALLOS):
        public._registrar_fallo("10.9.9.9")
    assert len(public._fallos) == 301
    reloj["t"] += 11
    assert public._bloqueada("10.8.8.8") is False      # otra IP cualquiera dispara la limpieza
    assert set(public._fallos) == {"10.9.9.9"}
    assert public._bloqueada("10.9.9.9") is True


def test_presupuesto_pendiente_sin_montos(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="PRES-1")
    client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin,
                json={"items": [{"descripcion": "X", "cantidad": 1, "precio_cliente": 1234}]})
    client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "enviado"})
    d = _consulta(client, t["numero_rma"], "PRES-1").json()
    assert d["presupuesto_pendiente"] is True and "1234" not in sin_fechas(d)


def test_se_puede_desactivar(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="OFF-1")
    client.put("/config/ajustes", headers=admin, json={"seguimiento_publico": False})
    try:
        assert _consulta(client, t["numero_rma"], "OFF-1").status_code == 404
    finally:
        client.put("/config/ajustes", headers=admin, json={"seguimiento_publico": True})


def test_pagina_publica(client):
    r = client.get("/seguimiento")
    assert r.status_code == 200 and "Seguimiento de reparación" in r.text


# ── Un ticket sin N° de serie no se abre desde afuera ────────────────────────
def _sin_serie(tid, valor):
    from backend.app import database, models
    with database.SessionLocal() as db:
        db.query(models.Ticket).filter_by(id=tid).update({"numero_serie": valor})
        db.commit()


@pytest.mark.parametrize("guardada", ["", None, "   "])
def test_ticket_sin_serie_no_se_abre(client, make_user, make_ticket, guardada):
    t = make_ticket(make_user()[0], serie="SER-1")
    _sin_serie(t["id"], guardada)
    inexistente = _consulta(client, "RMA-NO-EXISTE", "X").json()
    for serie in (" ", "  ", "\t", "SER-1"):
        r = _consulta(client, t["numero_rma"], serie)
        assert r.status_code == 404 and r.json() == inexistente, repr(serie)
    r = client.post("/public/encuesta", json={"rma": t["numero_rma"], "serie": " ", "puntaje": 5})
    assert r.status_code == 404


def test_la_serie_en_blanco_cuenta_como_intento_fallido(client, make_user, make_ticket):
    t = make_ticket(make_user()[0], serie="SER-2")
    for _ in range(public.MAX_FALLOS):
        assert _consulta(client, t["numero_rma"], " ").status_code == 404
    assert _consulta(client, t["numero_rma"], "SER-2").status_code == 429


def test_no_se_carga_un_ticket_con_la_serie_en_blanco(client, admin, make_user, make_ticket):
    h, _ = make_user()
    for serie in ("", "   "):
        r = client.post("/tickets/", headers=h, json={"numero_serie": serie, "fecha_compra": "2026-01-01T00:00:00",
                                                      "descripcion": "no enciende", "producto": "Notebook X"})
        assert r.status_code == 400 and "serie" in r.json()["detail"]
    t = make_ticket(h, serie="SER-3")
    r = client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"numero_serie": "  ", "prioridad": "Alta"})
    assert r.status_code == 400
    actual = client.get(f"/tickets/{t['id']}", headers=admin).json()
    assert actual["numero_serie"] == "SER-3" and actual["prioridad"] == "Normal"        # no se guardó a medias


def test_un_ticket_viejo_sin_serie_se_edita_y_se_clona(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0], serie="SER-4")
    _sin_serie(t["id"], None)
    r = client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"numero_serie": "", "descripcion": "otra"})
    assert r.status_code == 200 and r.json()["descripcion"] == "otra"
    clon = client.post(f"/tickets/{t['id']}/clone", headers=admin, json={"relacionar": True})
    assert clon.status_code == 200, clon.text
    assert _consulta(client, clon.json()["numero_rma"], " ").status_code == 404


def test_un_ticket_con_la_serie_nula_no_rompe_la_lista(client, admin, make_user, make_ticket):
    """Hasta esta versión se podía guardar así por la API: la lista entera daba error 500."""
    h, _ = make_user()
    t = make_ticket(h, serie="SER-5")
    _sin_serie(t["id"], None)
    for quien in (admin, h):
        r = client.get("/tickets/", headers=quien)
        assert r.status_code == 200 and t["id"] in [x["id"] for x in r.json()]
        assert client.get(f"/tickets/{t['id']}", headers=quien).json()["numero_serie"] is None
