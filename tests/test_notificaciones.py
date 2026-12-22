"""Notificaciones: la campana no hace más consultas por tener más avisos, y cada uno ve solo los suyos."""
import contextlib
from datetime import datetime, timedelta

import pytest
from sqlalchemy import event

from backend.app import database, models


@contextlib.contextmanager
def contar_consultas():
    n = {"total": 0}

    def contar(*_a, **_k):
        n["total"] += 1
    event.listen(database.engine, "before_cursor_execute", contar)
    try:
        yield n
    finally:
        event.remove(database.engine, "before_cursor_execute", contar)


@pytest.fixture
def notificar(make_user, make_ticket):
    """Crea n avisos para un usuario, cada uno con su propio ticket y su propio origen."""
    h_cliente, _ = make_user()

    def _notificar(usuario_id, n, fecha=None):
        creadas = []
        for i in range(n):
            ticket = make_ticket(h_cliente, serie=f"NOTIF-{i}")
            with database.SessionLocal() as db:
                origen = models.Usuario(username=f"origen_{ticket['id']}", nombre=f"Origen {ticket['id']}",
                                        email=f"origen_{ticket['id']}@test.com", password_hash="x", rol="tecnico")
                db.add(origen)
                db.flush()
                aviso = models.Notificacion(
                    usuario_id=usuario_id, ticket_id=ticket["id"], origen_usuario_id=origen.id, tipo="comentario",
                    titulo=f"Aviso {i}", mensaje="Mensaje", fecha=fecha or datetime(2026, 1, 1) + timedelta(minutes=i))
                db.add(aviso)
                db.commit()
                creadas.append({"id": aviso.id, "ticket_id": ticket["id"], "ticket_rma": ticket["numero_rma"],
                                "origen_nombre": origen.nombre})
        return creadas
    return _notificar


def test_consultas_constantes_al_listar(client, make_user, notificar):
    h, yo = make_user(rol="tecnico")
    creadas = notificar(yo["id"], 3)
    with contar_consultas() as pocas:
        assert len(client.get("/notifications/", headers=h).json()) == 3
    creadas += notificar(yo["id"], 27)
    with contar_consultas() as muchas:
        lista = client.get("/notifications/", headers=h).json()
    assert muchas["total"] == pocas["total"], (pocas, muchas)
    # Mismos datos que antes: el RMA y el origen de cada una, sin mezclarse
    vistas = {n["id"]: {k: n[k] for k in ("id", "ticket_id", "ticket_rma", "origen_nombre")} for n in lista}
    assert vistas == {c["id"]: c for c in creadas}


def test_contar_y_marcar_no_dependen_de_la_cantidad(client, make_user, notificar):
    def medir(cantidad):
        h, yo = make_user(rol="tecnico")
        notificar(yo["id"], cantidad)
        with contar_consultas() as contar:
            assert client.get("/notifications/unread-count", headers=h).json() == {"count": cantidad}
        with contar_consultas() as marcar:
            assert client.post("/notifications/mark-read", headers=h, json={"ids": []}).json() == {"updated": cantidad}
        assert client.get("/notifications/unread-count", headers=h).json() == {"count": 0}
        return contar["total"], marcar["total"]
    assert medir(2) == medir(12)


def test_aviso_sin_ticket_ni_origen_y_orden_estable(client, make_user, notificar):
    h, yo = make_user(rol="tecnico")
    misma_fecha = datetime(2026, 1, 2)
    ids = [c["id"] for c in notificar(yo["id"], 3, fecha=misma_fecha)]
    with database.SessionLocal() as db:
        suelta = models.Notificacion(usuario_id=yo["id"], titulo="Suelta", mensaje="", fecha=misma_fecha)
        db.add(suelta)
        db.commit()
        ids.append(suelta.id)
    lista = client.get("/notifications/", headers=h).json()
    assert [n["id"] for n in lista] == ids[::-1]      # a igual fecha, primero la última creada
    assert (lista[0]["ticket_id"], lista[0]["ticket_rma"], lista[0]["origen_nombre"]) == (None, None, None)


def test_marcar_leidas_solo_las_propias(client, make_user, notificar):
    h, yo = make_user(rol="tecnico")
    h_otro, otro = make_user(rol="tecnico")
    mias, ajenas = notificar(yo["id"], 2), notificar(otro["id"], 1)
    r = client.post("/notifications/mark-read", headers=h, json={"ids": [mias[0]["id"], ajenas[0]["id"]]})
    assert r.json() == {"updated": 1}
    assert [n["id"] for n in client.get("/notifications/", headers=h).json()] == [mias[1]["id"]]
    assert len(client.get("/notifications/", params={"all": True}, headers=h).json()) == 2
    assert client.get("/notifications/unread-count", headers=h_otro).json() == {"count": 1}
