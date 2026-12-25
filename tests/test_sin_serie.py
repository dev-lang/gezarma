"""Equipos sin N° de serie: un código propio y único, y «S/N» no junta equipos de gente distinta."""
import uuid

import pytest

from backend.app import database, models
from backend.app.services import series
from test_recepcion import EQUIPO, _nuevo

ELEGIR = "marcá «No tiene / no se lee»"


@pytest.mark.parametrize("texto, comodin", [
    ("S/N", True), ("sn", True), ("s.n.", True), ("Sin serie", True), ("SIN-SERIE", True), ("no tiene", True), ("0000000", True),
    ("0", True), ("sin número", True), ("SIN NUMERO", True), ("No se lee", True), ("ilegible", True), ("n/a", True), ("N/D", False),
    ("S/Nº", True), ("#", True), ("-", True), ("", True), (None, True),
    ("SN-0123456789", False), ("0001", False), ("000A", False), ("SNA", False), ("NA-12", False), ("GZ-ACDEFGHJ", False)])
def test_que_cuenta_como_sin_serie(texto, comodin):
    assert series.es_comodin(texto) is comodin


def _ingresar(client, h, serie=None, cliente=None, **extra):
    quien = {"cliente_id": cliente} if cliente else {"cliente_nuevo": _nuevo()}
    return client.post("/mostrador/ingreso", headers=h, json={**quien, "ticket": {**EQUIPO, "numero_serie": serie or ""}, **extra})


def _guardar_serie(tid, valor):
    db = database.SessionLocal()
    db.query(models.Ticket).filter_by(id=tid).update({"numero_serie": valor})
    db.commit()
    db.close()


def _reparado_y_cerrado(client, admin, tec_id, t):
    client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tec_id})
    for e in ("En reparación", "Reparado", "Cerrado"):
        assert client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": e}).status_code == 200


def _publico(client, rma, serie):
    return client.get("/public/seguimiento", params={"rma": rma, "serie": serie}).status_code


def test_sin_serie_se_genera_un_codigo_que_va_a_la_etiqueta_y_al_qr(client, admin):
    a, b = (_ingresar(client, admin, sin_serie=True).json() for _ in range(2))
    assert a["numero_serie"] != b["numero_serie"]
    for t in (a, b):
        assert series.es_propia(t["numero_serie"]) and len(t["numero_serie"]) == 11
        for doc in ("etiqueta", "ingreso"):
            assert t["numero_serie"] in client.get(f"/tickets/{t['id']}/documentos/{doc}?formato=html", headers=admin).text
        assert _publico(client, t["numero_rma"], t["numero_serie"]) == 200
    # Cuando vuelve con la etiqueta puesta, el código lo encuentra
    assert [x["id"] for x in client.get("/mostrador/serie", headers=admin, params={"numero": a["numero_serie"].lower()}).json()] == [a["id"]]


@pytest.mark.parametrize("serie", ["S/N", "sin serie", "000000", "sn"])
def test_el_mostrador_no_acepta_un_comodin_y_ofrece_la_casilla(client, admin, serie):
    antes = len(client.get("/users/", headers=admin).json())
    r = _ingresar(client, admin, serie)
    assert r.status_code == 400 and "N° de serie" in r.json()["detail"] and ELEGIR in r.json()["detail"]
    assert len(client.get("/users/", headers=admin).json()) == antes


def test_dos_sin_serie_del_mismo_cliente_no_son_un_reingreso(client, admin, make_user):
    h, cli = make_user()
    _, tec = make_user(rol="tecnico")
    t1 = _ingresar(client, admin, "REAL-1", cli["id"]).json()
    _reparado_y_cerrado(client, admin, tec["id"], t1)
    _guardar_serie(t1["id"], "S/N")                               # uno cargado antes de esta versión
    t2 = client.post("/tickets/", headers=h, json={**EQUIPO, "numero_serie": "s/n"}).json()       # desde el portal se sigue pudiendo
    assert t2["numero_serie"] == "s/n" and t2["reingreso_garantia"] is False and t2["ticket_relacionado"] is None
    # y en el portal son dos equipos
    equipos = client.get("/portal/equipos", headers=h).json()["equipos"]
    assert len(equipos) == 2 and all(len(e["reparaciones"]) == 1 for e in equipos)


def test_un_comodin_no_encuentra_tickets(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0], serie=f"COM-{uuid.uuid4().hex[:5]}")
    _guardar_serie(t["id"], "S/N")
    assert client.get("/mostrador/serie", headers=admin, params={"numero": "S/N"}).json() == []
    assert _publico(client, t["numero_rma"], "S/N") == 200        # el que ya tenía ese papel lo sigue abriendo


def test_el_seguimiento_abre_con_la_serie_anterior_de_ese_ticket(client, admin, make_user, make_ticket):
    h, _ = make_user()
    vieja, nueva = (f"SEG-{uuid.uuid4().hex[:6]}".upper() for _ in range(2))
    t, otro = make_ticket(h, serie=vieja), make_ticket(h, serie="SEG-OTRO")
    assert client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"numero_serie": nueva}).status_code == 200
    assert _publico(client, t["numero_rma"], nueva) == _publico(client, t["numero_rma"], f" {vieja.lower()} ") == 200
    assert _publico(client, otro["numero_rma"], vieja) == 404 and _publico(client, t["numero_rma"], "SEG-OTRO") == 404
    # Si la anterior era un comodín, no sirve de credencial
    c = make_ticket(h, serie="S/N")
    client.patch(f"/tickets/{c['id']}/fields", headers=admin, json={"numero_serie": f"{nueva}B"})
    assert _publico(client, c["numero_rma"], "S/N") == 404 and _publico(client, c["numero_rma"], f"{nueva}B") == 200


def test_al_corregir_tampoco_se_acepta_un_comodin(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0], serie="COR-1")
    r = client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"numero_serie": "sin serie"})
    assert r.status_code == 400 and "N° de serie" in r.json()["detail"] and ELEGIR not in r.json()["detail"]
    _guardar_serie(t["id"], "S/N")                                # uno viejo: lo demás se puede editar
    assert client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"numero_serie": "S/N", "descripcion": "Otra falla"}).status_code == 200


def test_al_volver_del_fabricante_tampoco(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0], serie="FAB-1")
    e = client.post(f"/tickets/{t['id']}/envios", headers=admin, json={"destino": "Lenovo"}).json()
    r = client.post(f"/envios/{e['id']}/recepcion", headers=admin, json={"resultado": "reemplazado", "serie_nueva": "N/A"})
    assert r.status_code == 400 and "N° de serie" in r.json()["detail"]
    r = client.post(f"/envios/{e['id']}/recepcion", headers=admin, json={"resultado": "reemplazado", "serie_nueva": "FAB-2"})
    assert r.status_code == 200 and client.get(f"/tickets/{t['id']}", headers=admin).json()["numero_serie"] == "FAB-2"
