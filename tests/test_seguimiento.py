"""Seguimiento público de reparaciones (sin login)."""
from types import SimpleNamespace

import pytest

from backend.app.routers import public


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
    assert d["presupuesto_pendiente"] is True and "1234" not in str(d)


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
