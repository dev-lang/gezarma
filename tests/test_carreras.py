"""Dos pedidos a la vez sobre lo mismo: gana uno y el otro recibe un error claro.

Los dos hilos leen el dato y se esperan (barrera) antes de escribir: es el doble clic,
o dos personas con la misma pantalla abierta. Sin candado, los dos descontaban stock."""
import threading

import pytest
from sqlalchemy import event

from backend.app import database


@pytest.fixture
def a_la_vez(client):
    """Corre dos pedidos y los hace coincidir justo antes de la primera escritura de cada uno."""
    def correr(*pedidos):
        barrera, listos, res = threading.Barrier(2), set(), [None, None]

        def antes(conn, cursor, sentencia, *_):
            yo = threading.get_ident()
            if yo not in listos and sentencia.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE")):
                listos.add(yo)
                try:
                    barrera.wait(timeout=1)
                except threading.BrokenBarrierError:
                    pass

        def hilo(i):
            res[i] = pedidos[i]()

        event.listen(database.engine, "before_cursor_execute", antes)
        try:
            hilos = [threading.Thread(target=hilo, args=(i,)) for i in range(2)]
            [h.start() for h in hilos]
            [h.join() for h in hilos]
        finally:
            event.remove(database.engine, "before_cursor_execute", antes)
        assert None not in res, "un pedido terminó con una excepción"
        return res
    return correr


def _stock(client, admin, pid):
    return next(p for p in client.get("/parts/", headers=admin).json() if p["id"] == pid)["stock"]


def _movs(client, admin, pid):
    return client.get(f"/stock/history?repuesto_id={pid}", headers=admin).json()


def _codigos(res):
    return sorted(r.status_code for r in res)


@pytest.fixture
def presupuestado(client, admin, make_user, make_ticket, make_part):
    p = make_part(stock=10)
    cli, _ = make_user()
    t = make_ticket(cli)
    url = f"/budget/tickets/{t['id']}/presupuesto"
    items = [{"descripcion": "Pieza", "cantidad": 3, "costo_interno": 10, "precio_cliente": 20, "repuesto_id": p["id"]}]
    assert client.post(url, headers=admin, json={"items": items}).status_code == 200
    assert client.patch(url + "/estado", headers=admin, json={"estado": "enviado"}).status_code == 200
    return url, p["id"], items, t["id"]


def test_aprobar_dos_veces(client, admin, presupuestado, a_la_vez):
    url, pid, _, _ = presupuestado
    res = a_la_vez(*[lambda: client.patch(url + "/estado", headers=admin, json={"estado": "aprobado"})] * 2)
    assert _codigos(res) == [200, 400]
    assert _stock(client, admin, pid) == 7 and len([m for m in _movs(client, admin, pid) if m["tipo"] == "consumo"]) == 1


def test_editar_y_aprobar(client, admin, presupuestado, a_la_vez):
    url, pid, items, _ = presupuestado
    items[0]["cantidad"] = 5
    editar, aprobar = a_la_vez(lambda: client.patch(url, headers=admin, json={"items": items}),
                               lambda: client.patch(url + "/estado", headers=admin, json={"estado": "aprobado"}))
    assert _codigos([editar, aprobar]) == [200, 400]
    final = client.get(url, headers=admin).json()
    if aprobar.status_code == 200:
        assert final["estado"] == "aprobado" and final["items"][0]["cantidad"] == 3
        assert _stock(client, admin, pid) == 7
    else:
        assert final["estado"] == "borrador" and final["items"][0]["cantidad"] == 5
        assert _stock(client, admin, pid) == 10


@pytest.fixture
def con_repuesto(client, admin, make_user, make_ticket, make_part):
    p = make_part(stock=10)
    cli, _ = make_user()
    t = make_ticket(cli)
    assert client.post(f"/tickets/{t['id']}/parts", headers=admin, json={"part_id": p["id"], "cantidad": 2}).status_code == 200
    return f"/tickets/{t['id']}/parts/{p['id']}", p["id"]


def test_quitar_un_repuesto_dos_veces(client, admin, con_repuesto, a_la_vez):
    url, pid = con_repuesto
    res = a_la_vez(*[lambda: client.delete(url, headers=admin)] * 2)
    assert _codigos(res) == [200, 404]
    assert _stock(client, admin, pid) == 10
    assert len([m for m in _movs(client, admin, pid) if m["tipo"] == "devolucion"]) == 1


def test_misma_cantidad_dos_veces(client, admin, con_repuesto, a_la_vez):
    url, pid = con_repuesto
    res = a_la_vez(*[lambda: client.patch(url, headers=admin, json={"cantidad": 5})] * 2)
    assert _codigos(res) == [200, 200]
    assert _stock(client, admin, pid) == 5
    assert len([m for m in _movs(client, admin, pid) if m["tipo"] == "ajuste"]) == 1


def test_recibir_un_pedido_dos_veces(client, admin, make_part, a_la_vez):
    p = make_part(stock=1)
    r = client.post("/pedidos", headers=admin, json={"proveedor": "Prov", "items": [{"repuesto_id": p["id"], "cantidad": 4}]})
    assert r.status_code in (200, 201), r.text
    ped = r.json()
    r = client.post(f"/pedidos/{ped['id']}/enviar", headers=admin, json={})
    assert r.status_code == 200, r.text
    cuerpo = {"items": [{"item_id": ped["items"][0]["id"], "cantidad": 4}]}
    res = a_la_vez(*[lambda: client.post(f"/pedidos/{ped['id']}/recibir", headers=admin, json=cuerpo)] * 2)
    assert _codigos(res) == [200, 400]
    assert _stock(client, admin, p["id"]) == 5


def test_anular_un_movimiento_dos_veces(client, admin, con_repuesto, a_la_vez):
    _, pid = con_repuesto
    mov = next(m for m in _movs(client, admin, pid) if m["tipo"] == "consumo")
    res = a_la_vez(*[lambda: client.post(f"/stock/history/{mov['id']}/anular", headers=admin)] * 2)
    assert _codigos(res) == [200, 400]
    assert _stock(client, admin, pid) == 10
