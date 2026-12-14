"""Vistas guardadas de la lista (routers/vistas.py)."""


def test_vistas_personales_y_predeterminada(client, admin, make_user):
    tec_h, _ = make_user("tecnico")
    otro_h, _ = make_user("tecnico")
    r = client.post("/vistas", headers=tec_h, json={"nombre": "  Mis  abiertos ", "filtros": {"rapido": ["mios", "sla_vencido"], "prioridad": "Alta", "x": "1"},
                                                     "orden": "dias_desc", "predeterminada": True})
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["nombre"] == "Mis abiertos" and v["filtros"] == {"rapido": "mios,sla_vencido", "prioridad": "Alta"} and v["puede_editar"]
    l = client.get("/vistas", headers=tec_h).json()
    assert l["predeterminada"] == v["id"] and [x["id"] for x in l["vistas"]] == [v["id"]] and not l["puede_compartir"]
    # otro técnico no la ve ni la puede tocar
    assert client.get("/vistas", headers=otro_h).json()["vistas"] == []
    assert client.put(f"/vistas/{v['id']}", headers=otro_h, json={"nombre": "x"}).status_code == 404
    # editar y borrar (la predeterminada vuelve a ninguna)
    r = client.put(f"/vistas/{v['id']}", headers=tec_h, json={"nombre": "Mías", "orden": "fecha_asc"})
    assert r.json()["nombre"] == "Mías" and r.json()["orden"] == "fecha_asc"
    assert client.delete(f"/vistas/{v['id']}", headers=tec_h).status_code == 204
    assert client.get("/vistas", headers=tec_h).json()["predeterminada"] is None


def test_vistas_compartidas_solo_admin(client, admin, make_user):
    tec_h, _ = make_user("tecnico")
    assert client.post("/vistas", headers=tec_h, json={"nombre": "Del taller", "compartida": True}).status_code == 403
    r = client.post("/vistas", headers=admin, json={"nombre": "Urgentes del taller", "filtros": {"prioridad": ["Urgente", "Alta"]}, "compartida": True})
    assert r.status_code == 201
    v = r.json()
    vista_tec = next(x for x in client.get("/vistas", headers=tec_h).json()["vistas"] if x["id"] == v["id"])
    assert vista_tec["compartida"] and not vista_tec["propia"] and not vista_tec["puede_editar"]
    assert client.put(f"/vistas/{v['id']}", headers=tec_h, json={"nombre": "x"}).status_code == 403
    assert client.delete(f"/vistas/{v['id']}", headers=tec_h).status_code == 403
    # el técnico la puede elegir como predeterminada
    assert client.put("/vistas/predeterminada", headers=tec_h, json={"id": v["id"]}).status_code == 200
    assert client.get("/vistas", headers=tec_h).json()["predeterminada"] == v["id"]
    assert client.delete(f"/vistas/{v['id']}", headers=admin).status_code == 204
    assert client.get("/vistas", headers=tec_h).json()["predeterminada"] is None


def test_vistas_validaciones(client, admin, make_user):
    cli_h, _ = make_user("cliente")
    assert client.get("/vistas", headers=cli_h).status_code == 403
    for malo in ({"nombre": "a", "filtros": {"rapido": "no_existe"}}, {"nombre": "a", "orden": "x_y"},
                 {"nombre": "   "}, {"nombre": "a", "filtros": {"garantia": "quizas"}}):
        assert client.post("/vistas", headers=admin, json=malo).status_code in (400, 422), malo
