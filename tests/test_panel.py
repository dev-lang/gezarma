"""Panel de control personalizable: disposición por usuario y predeterminado del equipo."""

BASE = [{"id": "tickets", "visible": True, "ancho": "completo"}, {"id": "resumen_nuevos", "visible": False, "ancho": "mitad"}]


def test_cada_usuario_guarda_el_suyo(client, admin, make_user):
    tec, _ = make_user(rol="tecnico")
    cli, _ = make_user()
    for h in (tec, cli):
        r = client.get("/users/me/panel", headers=h).json()
        assert r["propio"] is False and "tickets" in r["bloques_conocidos"] and r["anchos"] == ["completo", "mitad", "cuarto"]
    r = client.put("/users/me/panel", headers=tec, json={"bloques": BASE})
    assert r.status_code == 200 and r.json()["propio"] is True and r.json()["bloques"][1] == BASE[1]
    assert client.get("/users/me/panel", headers=tec).json()["bloques"] == BASE
    assert client.get("/users/me/panel", headers=cli).json()["propio"] is False      # el de otro no cambia
    # Restablecer
    assert client.delete("/users/me/panel", headers=tec).json()["propio"] is False
    assert client.get("/users/me/panel").status_code == 401


def test_validacion(client, make_user):
    h, _ = make_user()
    malos = [[], [{"id": "nada"}], [{"id": "resumen", "ancho": "gigante"}], "x"]
    for b in malos:
        assert client.put("/users/me/panel", headers=h, json={"bloques": b}).status_code in (400, 422), b
    # Los tickets no se ocultan; los repetidos se descartan
    r = client.put("/users/me/panel", headers=h, json={"bloques": [{"id": "tickets", "visible": False},
                                                                     {"id": "guia"}, {"id": "guia", "ancho": "cuarto"}]}).json()
    assert r["bloques"] == [{"id": "tickets", "visible": True, "ancho": "completo"}, {"id": "guia", "visible": True, "ancho": "completo"}]


def test_predeterminado_del_equipo(client, admin, make_user):
    tec, _ = make_user(rol="tecnico")
    nuevo, _ = make_user(rol="tecnico")
    client.put("/users/me/panel", headers=tec, json={"bloques": BASE})
    equipo = [{"id": "alertas", "visible": True, "ancho": "completo"}, {"id": "tickets", "visible": True, "ancho": "completo"}]
    assert client.put("/users/me/panel/equipo", headers=tec, json={"bloques": equipo}).status_code == 403
    assert client.put("/users/me/panel/equipo", headers=admin, json={"bloques": equipo}).status_code == 200
    r = client.get("/users/me/panel", headers=nuevo).json()
    assert r["bloques"] == equipo and r["propio"] is False and r["equipo"] == equipo
    assert client.get("/users/me/panel", headers=tec).json()["bloques"] == BASE      # el que armó el suyo lo conserva
    # Restablecer el propio vuelve al del equipo
    assert client.delete("/users/me/panel", headers=tec).json()["bloques"] == equipo
    assert client.delete("/users/me/panel/equipo", headers=admin).json() == {"equipo": None}
    assert client.get("/users/me/panel", headers=nuevo).json()["bloques"] is None   # → el de fábrica (lo arma el frontend)


def test_resumen_viejo_se_parte_en_cuatro_tarjetas(client, make_user):
    """Quien guardó el panel cuando el resumen era un solo bloque lo sigue teniendo, ahora como 4 tarjetas."""
    h, _ = make_user()
    r = client.put("/users/me/panel", headers=h, json={"bloques": [
        {"id": "guia"}, {"id": "resumen", "visible": False, "ancho": "completo"}, {"id": "tickets"}]}).json()
    assert [b["id"] for b in r["bloques"]] == ["guia", "resumen_total", "resumen_nuevos", "resumen_proceso",
                                              "resumen_cerrados", "tickets"]
    assert all(b["ancho"] == "cuarto" and b["visible"] is False for b in r["bloques"][1:5])
    assert "resumen" not in r["bloques_conocidos"]


def test_no_se_expone_en_usuarios(client, admin, make_user):
    h, u = make_user()
    client.put("/users/me/panel", headers=h, json={"bloques": BASE})
    assert all("panel_config" not in x for x in client.get("/users/", headers=admin).json())


def test_accesos_del_panel(client, admin, make_user, make_ticket):
    tec, _ = make_user(rol="tecnico")
    cli, _ = make_user()
    t = make_ticket(cli)
    antes = client.get("/users/me/accesos", headers=tec).json()
    assert set(antes) == {"abiertos", "sla_vencidos", "favoritos", "horas_hoy_min", "afuera", "atrasados"}
    client.post(f"/favorites/{t['id']}", headers=tec)
    from backend.app.services import horas
    from backend.app.timeutils import utcnow
    # Lo que entra en el día hasta ahora (pasada la medianoche todavía no hay 45 minutos)
    desde_medianoche = int((utcnow() - horas.limites_dia(horas.hoy())[0]).total_seconds() // 60)
    cargar = min(45, desde_medianoche - 1)
    if cargar >= 1:
        r = client.post("/tiempo", headers=tec, json={"ticket_id": t["id"], "fecha": horas.hoy().isoformat(), "minutos": cargar})
        assert r.status_code == 201, r.text
    r = client.get("/users/me/accesos", headers=tec).json()
    assert r["favoritos"] == antes["favoritos"] + 1 and r["horas_hoy_min"] >= antes["horas_hoy_min"] + max(cargar, 0)
    assert client.get("/users/me/accesos", headers=cli).status_code == 403
    # el acceso a Tickets: abiertos y con el SLA vencido (los mismos que el rápido)
    from backend.app import database, models
    from backend.app.timeutils import utcnow
    from datetime import timedelta
    db = database.SessionLocal()
    try:
        db.get(models.Ticket, t["id"]).deadline_sla = utcnow() - timedelta(hours=1)
        db.commit()
    finally:
        db.close()
    r2 = client.get("/users/me/accesos", headers=tec).json()
    assert r2["abiertos"] >= 1 and r2["sla_vencidos"] == antes["sla_vencidos"] + 1
    rap = {x["id"]: x["n"] for x in client.get("/tickets/filtros/rapidos", headers=tec).json()}
    assert rap["sla_vencido"] == r2["sla_vencidos"]


# ── Los gráficos: apagados de fábrica ────────────────────────────────────────
GRAFICOS = ["grafico_estados", "grafico_productos", "grafico_tecnicos", "tiempo_promedio"]


def test_un_panel_guardado_antes_no_muestra_los_graficos_de_golpe(client, admin):
    """Entre el 11/11 y el 24/12 no se veían, pero se guardaban como visibles: esos paneles los tienen ocultos."""
    import json
    from backend.app import ajustes, database, models
    h = admin
    viejo = json.dumps([{"id": g, "visible": True, "ancho": "cuarto"} for g in GRAFICOS] + BASE)
    with database.SessionLocal() as db:
        db.query(models.Usuario).filter_by(username="admin").one().panel_config = viejo
        ajustes.set(db, "panel_predeterminado", viejo)
        db.commit()
    try:
        r = client.get("/users/me/panel", headers=h).json()
        for lista in (r["bloques"], r["equipo"]):
            v = {b["id"]: b["visible"] for b in lista}
            assert not any(v[g] for g in GRAFICOS) and v["tickets"] is True
        # El que los prende en Personalizar los conserva
        prendidos = [{**b, "visible": True} for b in r["bloques"]]
        client.put("/users/me/panel", headers=h, json={"bloques": prendidos})
        assert client.get("/users/me/panel", headers=h).json()["bloques"] == prendidos
        client.put("/users/me/panel/equipo", headers=h, json={"bloques": prendidos})
        assert client.get("/users/me/panel", headers=h).json()["equipo"] == prendidos
    finally:
        client.delete("/users/me/panel/equipo", headers=admin)
        client.delete("/users/me/panel", headers=admin)
