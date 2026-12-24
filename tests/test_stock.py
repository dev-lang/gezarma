"""Stock mínimo, alertas y descuento de repuestos al aprobar un presupuesto."""
import contextlib
import uuid
from datetime import timedelta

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


def _stock(client, admin, part_id):
    return next(p for p in client.get("/parts/", headers=admin).json() if p["id"] == part_id)["stock"]


def _notifs_admin(client, admin, texto):
    return [n for n in client.get("/notifications/", headers=admin).json() if texto in n["titulo"]]


def _presupuesto(client, tec, tid, items):
    r = client.post(f"/budget/tickets/{tid}/presupuesto", headers=tec, json={"notas": "", "items": items})
    assert r.status_code == 200, r.text
    assert client.patch(f"/budget/tickets/{tid}/presupuesto/estado", headers=tec,
                        json={"estado": "enviado"}).status_code == 200
    return r.json()


def test_stock_minimo_y_alertas(client, admin, make_part, make_user):
    p = make_part(stock=10, minimo=3)
    assert p["stock_minimo"] == 3
    assert all(a["id"] != p["id"] for a in client.get("/stock/alertas", headers=admin).json())
    p["stock"] = 2
    assert client.put(f"/parts/{p['id']}", headers=admin, json=p).status_code == 200
    assert any(a["id"] == p["id"] for a in client.get("/stock/alertas", headers=admin).json())
    assert _notifs_admin(client, admin, p["nombre"])           # aviso al cruzar el mínimo
    cli, _ = make_user()
    assert client.get("/stock/alertas", headers=cli).status_code == 403


def test_aviso_solo_al_cruzar_el_minimo(client, admin, make_part, make_user, make_ticket):
    p = make_part(stock=5, minimo=3)
    tec, _ = make_user("tecnico")
    cli, _ = make_user()
    t = make_ticket(cli)
    for _ in range(3):   # 5 → 4 → 3 (cruza) → 2 (ya estaba bajo)
        assert client.post(f"/tickets/{t['id']}/parts", headers=tec,
                           json={"part_id": p["id"], "cantidad": 1}).status_code == 200
    assert len(_notifs_admin(client, admin, p["nombre"])) == 1


def test_presupuesto_con_repuesto_descuenta_al_aprobar(client, admin, make_part, make_user, make_ticket):
    p = make_part(stock=5)
    tec, _ = make_user("tecnico")
    cli, _ = make_user()
    t = make_ticket(cli)
    pres = _presupuesto(client, tec, t["id"], [
        {"repuesto_id": p["id"], "cantidad": 2, "costo_interno": 40, "precio_cliente": 90},
        {"descripcion": "Mano de obra", "cantidad": 1, "costo_interno": 0, "precio_cliente": 50}])
    item = pres["items"][0]
    assert item["descripcion"] == p["nombre"]                    # toma el nombre del repuesto
    assert item["stock_disponible"] == 5 and item["repuesto_codigo"] == p["codigo"]
    assert _stock(client, admin, p["id"]) == 5                   # enviar no descuenta

    vista_cliente = client.get(f"/budget/tickets/{t['id']}/presupuesto", headers=cli).json()["items"][0]
    assert vista_cliente["stock_disponible"] is None and vista_cliente["repuesto_codigo"] is None

    assert client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=cli,
                        json={"estado": "aprobado", "version": 2}).status_code == 200
    assert _stock(client, admin, p["id"]) == 3
    usados = client.get(f"/tickets/{t['id']}", headers=tec).json()["repuestos_usados"]
    assert [(u["id"], u["cantidad"]) for u in usados] == [(p["id"], 2)]
    movs = client.get(f"/stock/history?repuesto_id={p['id']}", headers=tec).json()
    assert movs[0]["cantidad"] == -2 and "Presupuesto aprobado" in movs[0]["nota"]


def test_aprobar_sin_stock_suficiente_deja_negativo_y_avisa(client, admin, make_part, make_user, make_ticket):
    p = make_part(stock=1)
    tec, _ = make_user("tecnico")
    cli, _ = make_user()
    t = make_ticket(cli)
    _presupuesto(client, tec, t["id"], [{"repuesto_id": p["id"], "cantidad": 3, "precio_cliente": 10}])
    r = client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=cli, json={"estado": "aprobado", "version": 2})
    assert r.status_code == 200                                  # al cliente no se le rechaza
    assert _stock(client, admin, p["id"]) == -2
    assert _notifs_admin(client, admin, f"Faltan repuestos: {p['nombre']}")


def test_validaciones_de_items(client, make_part, make_user, make_ticket):
    p = make_part()
    tec, _ = make_user("tecnico")
    cli, _ = make_user()
    t = make_ticket(cli)
    url = f"/budget/tickets/{t['id']}/presupuesto"
    assert client.post(url, headers=tec, json={"items": [{"repuesto_id": p["id"], "cantidad": 1.5}]}).status_code == 400
    assert client.post(url, headers=tec, json={"items": [{"repuesto_id": 999999, "cantidad": 1}]}).status_code == 400
    assert client.post(url, headers=tec, json={"items": [{"descripcion": "  ", "cantidad": 1}]}).status_code == 400


def test_agregado_manual_sin_stock_sigue_rechazandose(client, make_part, make_user, make_ticket):
    p = make_part(stock=1)
    tec, _ = make_user("tecnico")
    cli, _ = make_user()
    t = make_ticket(cli)
    r = client.post(f"/tickets/{t['id']}/parts", headers=tec, json={"part_id": p["id"], "cantidad": 2})
    assert r.status_code == 400 and "insuficiente" in r.json()["detail"]


def test_historial_consultas_constantes(client, admin, make_part, make_user, make_ticket):
    """Cada movimiento con otro repuesto, ticket y técnico: las consultas no crecen."""
    cli, _ = make_user()
    esperados = {}

    def mover(n):
        for _ in range(n):
            p = make_part(stock=5)
            tec, u = make_user("tecnico")
            t = make_ticket(cli)
            assert client.post(f"/tickets/{t['id']}/parts", headers=tec,
                               json={"part_id": p["id"], "cantidad": 1}).status_code == 200
            esperados[p["id"]] = (p["nombre"], t["id"], t["numero_rma"], u["nombre"], -1, 5, 4)

    def pedir():
        with contar_consultas() as n:
            r = client.get("/stock/history", headers=admin)
        assert r.status_code == 200
        vistos = {m["repuesto_id"]: (m["repuesto_nombre"], m["ticket_id"], m["ticket_rma"], m["usuario_nombre"],
                                     m["cantidad"], m["stock_anterior"], m["stock_nuevo"])
                  for m in r.json() if m["ticket_id"] and m["repuesto_id"] in esperados}
        assert vistos == esperados
        return n["total"]

    mover(5)
    con_5 = pedir()
    mover(20)
    con_25 = pedir()
    assert con_5 == con_25, f"consultas con 5: {con_5}, con 25: {con_25}"


def test_historial_orden_estable_y_sin_ticket(client, admin, make_part):
    """Del más nuevo al más viejo; con la misma fecha, primero el último cargado."""
    p = make_part(stock=5)
    ids = [client.post("/stock/reposicion", headers=admin,
                       params={"repuesto_id": p["id"], "cantidad": 1}).json()["id"] for _ in range(4)]
    db = database.SessionLocal()
    try:
        movs = [db.get(models.StockMovimiento, i) for i in ids]
        misma = movs[0].fecha
        for m in movs:
            m.fecha = misma
        movs[1].fecha = misma + timedelta(minutes=5)      # el más nuevo, aunque no sea el último id
        db.commit()
    finally:
        db.close()
    lista = [m for m in client.get("/stock/history", headers=admin, params={"repuesto_id": p["id"]}).json()
             if m["id"] in ids]
    assert [m["id"] for m in lista] == [ids[1], ids[3], ids[2], ids[0]]
    assert all(m["ticket_id"] is None and m["ticket_rma"] is None for m in lista)
    assert all(m["repuesto_nombre"] == p["nombre"] and m["usuario_nombre"] for m in lista)


# ── Editar un repuesto ───────────────────────────────────────────────────────
def test_editar_sin_mandar_el_stock_no_lo_toca(client, admin, make_part, make_user, make_ticket):
    """El formulario mandaba siempre el stock de la lista: si mientras tanto se usó uno, volvía al número viejo."""
    p = make_part(stock=5)
    t = make_ticket(make_user()[0])
    client.post(f"/tickets/{t['id']}/parts", headers=admin, json={"part_id": p["id"], "cantidad": 1})
    antes = len(client.get(f"/stock/history?repuesto_id={p['id']}", headers=admin).json())
    r = client.put(f"/parts/{p['id']}", headers=admin, json={"nombre": p["nombre"], "codigo": p["codigo"], "precio": 99})
    assert r.status_code == 200 and r.json()["precio"] == 99 and r.json()["stock"] == 4
    assert len(client.get(f"/stock/history?repuesto_id={p['id']}", headers=admin).json()) == antes


def test_corregir_el_stock_partiendo_de_un_numero_viejo(client, admin, make_part, make_user, make_ticket):
    p = make_part(stock=5)
    t = make_ticket(make_user()[0])
    client.post(f"/tickets/{t['id']}/parts", headers=admin, json={"part_id": p["id"], "cantidad": 1})
    base = {"nombre": p["nombre"], "codigo": p["codigo"], "precio": 77}
    movs = lambda: client.get(f"/stock/history?repuesto_id={p['id']}", headers=admin).json()   # noqa: E731
    antes = len(movs())
    r = client.put(f"/parts/{p['id']}", headers=admin, json={**base, "stock": 6, "stock_visto": 5})
    assert r.status_code == 409 and r.json()["detail"] == "El stock cambió mientras editabas: ahora hay 4"
    actual = next(x for x in client.get("/parts/", headers=admin).json() if x["id"] == p["id"])
    assert actual["stock"] == 4 and actual["precio"] == 40 and len(movs()) == antes      # no se guardó nada
    r = client.put(f"/parts/{p['id']}", headers=admin, json={**base, "stock": 3, "stock_visto": 4, "motivo_stock": " Rotura "})
    assert r.status_code == 200 and r.json()["stock"] == 3
    assert movs()[0]["nota"].startswith("Ajuste manual de stock por ") and movs()[0]["nota"].endswith(" · Rotura")
    # Quien usa la API sin mandar el que vio, como siempre
    assert client.put(f"/parts/{p['id']}", headers=admin, json={**base, "stock": 9}).json()["stock"] == 9
