"""Registro de tiempo de trabajo por técnico."""
from datetime import datetime, time, timedelta

import pytest

from backend.app import database, models
from backend.app.routers import tiempos
from backend.app.services import horas

# Reloj fijo: ayer a las 17 (hora del negocio). Así ninguna prueba depende de a qué hora corre
# la suite: cargar 90 minutos «hoy» fallaba a las 00:30.
DIA = horas.hoy() - timedelta(days=1)


@pytest.fixture(autouse=True)
def reloj(monkeypatch):
    ahora = {"es": horas.a_utc(datetime.combine(DIA, time(17, 0)))}
    for modulo in (horas, tiempos):
        monkeypatch.setattr(modulo, "utcnow", lambda: ahora["es"])

    def poner(hora, minuto=0, dias=0):
        ahora["es"] = horas.a_utc(datetime.combine(DIA + timedelta(days=dias), time(hora, minuto)))
    return poner


def utcnow():
    return horas.utcnow()


def _avisos(client, h):
    return [n for n in client.get("/notifications/", headers=h).json() if "corriendo" in n["titulo"]]


def _atrasar_en_curso(usuario_id, minutos):
    """Simula que el trabajo en curso empezó hace `minutos`."""
    db = database.SessionLocal()
    try:
        r = db.query(models.TiempoTrabajo).filter_by(usuario_id=usuario_id, fin=None).one()
        r.inicio = utcnow() - timedelta(minutes=minutos)
        db.commit()
    finally:
        db.close()


def test_iniciar_dice_que_trabajo_se_pauso(client, make_user, make_ticket):
    """Se pausa solo: si la pantalla no lo dice, el técnico cree que sigue corriendo el otro."""
    tec, u = make_user("tecnico")
    uno, otro = (make_ticket(make_user()[0]) for _ in range(2))
    iniciar = lambda t: client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=tec).json()["pausado"]
    assert iniciar(uno) is None
    assert iniciar(uno) is None                 # ya estaba corriendo acá
    assert iniciar(otro) == uno["numero_rma"]
    client.post(f"/tickets/{otro['id']}/tiempo/pausar", headers=tec)
    assert iniciar(uno) is None


def test_iniciar_pausar_y_total(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec, datos = make_user(rol="tecnico")
    t = make_ticket(cli)
    d = client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=tec).json()
    assert d["en_curso_mio"] and d["registros"][0]["en_curso"]
    assert client.get("/tiempo/actual", headers=tec).json()["ticket_id"] == t["id"]
    _atrasar_en_curso(datos["id"], 45)
    d = client.post(f"/tickets/{t['id']}/tiempo/pausar", headers=tec).json()
    assert d["en_curso_mio"] is None and 44.9 <= d["total_minutos"] <= 45.5
    assert client.get("/tiempo/actual", headers=tec).json() is None
    d = client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec, json={"minutos": 30, "nota": "Prueba de carga"}).json()
    assert 74.9 <= d["total_minutos"] <= 75.5
    # Va en el hueco de antes del cronómetro (que terminó recién): queda segundo en la lista
    assert [r["manual"] for r in d["registros"]] == [False, True]
    assert d["por_tecnico"][0]["nombre"] == datos["nombre"]


def test_un_solo_trabajo_en_curso_por_tecnico(client, make_user, make_ticket):
    cli, _ = make_user()
    tec, yo = make_user(rol="tecnico")
    t1, t2 = make_ticket(cli), make_ticket(cli)
    client.post(f"/tickets/{t1['id']}/tiempo/iniciar", headers=tec)
    client.post(f"/tickets/{t1['id']}/tiempo/iniciar", headers=tec)          # repetir no duplica
    assert len(client.get(f"/tickets/{t1['id']}/tiempo", headers=tec).json()["registros"]) == 1
    _atrasar_en_curso(yo["id"], 5)
    client.post(f"/tickets/{t2['id']}/tiempo/iniciar", headers=tec)          # pasa al otro ticket
    d1 = client.get(f"/tickets/{t1['id']}/tiempo", headers=tec).json()
    assert d1["en_curso_mio"] is None and not d1["registros"][0]["en_curso"]
    assert client.get("/tiempo/actual", headers=tec).json()["ticket_id"] == t2["id"]


def test_costo_de_mano_de_obra_y_resumen(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec, datos = make_user(rol="tecnico")
    t = make_ticket(cli)
    client.put("/config/ajustes", headers=admin, json={"tarifa_hora": 12000})
    try:
        d = client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec, json={"minutos": 90}).json()
        assert d["costo"] == 18000
        r = client.get("/tiempo/resumen", headers=admin).json()
        fila = next(x for x in r["tecnicos"] if x["nombre"] == datos["nombre"])
        assert fila["minutos"] == 90 and fila["tickets"] == 1 and fila["costo"] == 18000
        # Cambiar la tarifa no recalcula lo ya cargado; lo nuevo va con la nueva
        client.put("/config/ajustes", headers=admin, json={"tarifa_hora": 20000})
        assert client.get(f"/tickets/{t['id']}/tiempo", headers=tec).json()["costo"] == 18000
        d = client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec, json={"minutos": 30}).json()
        assert d["costo"] == 18000 + 10000
    finally:
        client.put("/config/ajustes", headers=admin, json={"tarifa_hora": 0})
    # Sin tarifa en Ajustes, lo cargado conserva la suya
    assert client.get(f"/tickets/{t['id']}/tiempo", headers=tec).json()["costo"] == 28000
    t2 = make_ticket(cli)
    client.post(f"/tickets/{t2['id']}/tiempo/manual", headers=tec, json={"minutos": 30})
    assert client.get(f"/tickets/{t2['id']}/tiempo", headers=tec).json()["costo"] is None
    assert client.get("/tiempo/resumen", headers=tec).status_code == 403


def test_permisos(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec1, _ = make_user(rol="tecnico")
    tec2, _ = make_user(rol="tecnico")
    t = make_ticket(cli)
    assert client.get(f"/tickets/{t['id']}/tiempo", headers=cli).status_code == 403
    assert client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=cli).status_code == 403
    rid = client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec1, json={"minutos": 10}).json()["registros"][0]["id"]
    assert client.delete(f"/tiempo/{rid}", headers=tec2).status_code == 403      # no es suyo
    assert client.delete(f"/tiempo/{rid}", headers=tec1).status_code == 204
    rid = client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec1, json={"minutos": 10}).json()["registros"][0]["id"]
    assert client.delete(f"/tiempo/{rid}", headers=admin).status_code == 204     # el admin sí puede
    for minutos in (0, 1441):
        assert client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec1, json={"minutos": minutos}).status_code == 422


def test_iniciar_y_pausar_enseguida_no_deja_tramos_de_0_min(client, make_user, make_ticket):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t1, t2 = make_ticket(cli), make_ticket(cli)
    client.post(f"/tickets/{t1['id']}/tiempo/iniciar", headers=tec)
    d = client.post(f"/tickets/{t1['id']}/tiempo/pausar", headers=tec).json()
    assert d["registros"] == []
    client.post(f"/tickets/{t1['id']}/tiempo/iniciar", headers=tec)
    client.post(f"/tickets/{t2['id']}/tiempo/iniciar", headers=tec)          # cambiar enseguida tampoco
    assert client.get(f"/tickets/{t1['id']}/tiempo", headers=tec).json()["registros"] == []
    client.post(f"/tickets/{t2['id']}/tiempo/pausar", headers=tec)


def test_cargar_a_mano_usa_las_reglas_de_horas(client, make_user, make_ticket):
    cli, _ = make_user()
    tec, yo = make_user(rol="tecnico")
    t = make_ticket(cli)
    url = f"/tickets/{t['id']}/tiempo/manual"
    assert client.post(url, headers=tec, json={"minutos": 1440}).status_code == 400
    a = client.post(url, headers=tec, json={"minutos": 60}).json()["registros"][0]
    b = client.post(url, headers=tec, json={"minutos": 60}).json()["registros"][0]
    assert b["inicio"] == a["fin"]                       # a continuación, no encima
    # Queda en el registro de cambios, como en Horas
    assert [c["accion"] for c in client.get(f"/tiempo/{b['id']}/cambios", headers=tec).json()] == ["alta"]


def test_a_la_madrugada_no_entra_lo_del_dia_anterior(client, reloj, make_user, make_ticket):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t = make_ticket(cli)
    reloj(0, 30)
    r = client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec, json={"minutos": 120})
    assert r.status_code == 400 and "desde / hasta" in r.json()["detail"]


@pytest.mark.parametrize("como", ["pausar", "iniciar otro"])
def test_cronometro_que_quedo_de_noche_avisa_una_vez(client, reloj, make_user, make_ticket, como):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t, otro = make_ticket(cli), make_ticket(cli)

    def cerrar():
        destino = f"{t['id']}/tiempo/pausar" if como == "pausar" else f"{otro['id']}/tiempo/iniciar"
        assert client.post(f"/tickets/{destino}", headers=tec).status_code == 200
    reloj(9)
    client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=tec)
    reloj(13)
    cerrar()
    assert _avisos(client, tec) == []                    # de 9 a 13 no avisa
    reloj(18)
    client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=tec)
    reloj(9, dias=1)
    cerrar()
    avisos = _avisos(client, tec)
    assert len(avisos) == 1 and t["numero_rma"] in avisos[0]["mensaje"] and "15 h" in avisos[0]["mensaje"]
    # No recorta nada: decide la persona
    assert max(r["minutos"] for r in client.get(f"/tickets/{t['id']}/tiempo", headers=tec).json()["registros"]) == 900


def test_mas_de_16_horas_el_mismo_dia_tambien_avisa(client, reloj, make_user, make_ticket):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t = make_ticket(cli)
    reloj(1)
    client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=tec)
    reloj(18)
    client.post(f"/tickets/{t['id']}/tiempo/pausar", headers=tec)
    assert len(_avisos(client, tec)) == 1


def test_en_un_ticket_cerrado_no_se_inicia_pero_se_carga_a_mano(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t = make_ticket(cli)
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Cerrado"})
    r = client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=tec)
    assert r.status_code == 400 and "a mano" in r.json()["detail"]
    assert client.post(f"/tickets/{t['id']}/tiempo/manual", headers=tec, json={"minutos": 20}).status_code == 200
