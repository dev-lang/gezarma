"""Rendimiento: las consultas no crecen con la cantidad de tickets."""
import contextlib
import uuid

import pytest
from sqlalchemy import event

from backend.app import ajustes, database
from test_recepcion import firma_png


@contextlib.contextmanager
def contar_consultas():
    ajustes.invalidar_cache()
    with database.SessionLocal() as db:
        ajustes.get(db, "empresa_nombre")       # los ajustes se releen cada 5 segundos: que no caiga en el medio
    n = {"total": 0}

    def contar(*_a, **_k):
        n["total"] += 1
    event.listen(database.engine, "before_cursor_execute", contar)
    try:
        yield n
    finally:
        event.remove(database.engine, "before_cursor_execute", contar)


@pytest.fixture
def tickets_completos(client, admin, make_user):
    """Tickets con todo lo que se serializa: técnico, cliente, etiqueta, repuesto, firma y favorito."""
    _, tec = make_user(rol="tecnico")
    cod = f"Q-{uuid.uuid4().hex[:5]}"
    part = client.post("/parts/", headers=admin, json={"nombre": cod, "codigo": cod, "stock": 999, "proveedor": "x", "precio": 1}).json()
    marca = f"PERF{uuid.uuid4().hex[:5]}"

    def crear(n):
        for i in range(n):
            t = client.post("/mostrador/ingreso", headers=admin, json={
                "cliente_nuevo": {"nombre": f"Cliente {i}", "telefono": f"11{uuid.uuid4().int % 10**8:08d}"},
                "ticket": {"producto": marca, "numero_serie": f"{marca}-{i}", "fecha_compra": "2026-01-01T00:00:00",
                           "descripcion": "No enciende"},
                "firma": {"imagen": firma_png()}}).json()
            client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tec["id"]})
            client.post(f"/tickets/{t['id']}/tags", headers=admin, json={"tag_nombre": "Garantía"})
            client.post(f"/tickets/{t['id']}/parts", headers=admin, json={"part_id": part["id"], "cantidad": 1})
            client.post(f"/favorites/{t['id']}", headers=admin)
    return crear, marca


def test_consultas_constantes_al_listar_y_buscar(client, admin, tickets_completos):
    crear, marca = tickets_completos
    crear(3)
    with contar_consultas() as pocos:
        assert len(client.get("/tickets/search/global", params={"q": marca}, headers=admin).json()) == 3
    crear(12)
    with contar_consultas() as muchos:
        r = client.get("/tickets/search/global", params={"q": marca.lower()}, headers=admin)   # sin distinguir mayúsculas
    assert len(r.json()) == 15
    assert muchos["total"] == pocos["total"] <= 12, (pocos, muchos)
    with contar_consultas() as lista:
        client.get("/tickets/", params={"limit": 15}, headers=admin)
    assert lista["total"] <= 12, lista


def test_busqueda_toma_comodines_como_texto_y_tiene_limite(client, admin, make_user, make_ticket):
    h, _ = make_user()
    make_ticket(h, serie="LIKE_100%")
    make_ticket(h, serie="LIKEX100Y")
    r = client.get("/tickets/search/global", params={"q": "LIKE_100%"}, headers=admin).json()
    assert [t["numero_serie"] for t in r] == ["LIKE_100%"]
    assert client.get("/tickets/search/global", params={"q": "ab", "limit": 500}, headers=admin).status_code == 422
    assert client.get("/tickets/", params={"limit": 5000}, headers=admin).status_code == 422


def test_cache_de_ajustes_se_actualiza_al_guardar(client, admin):
    from backend.app import ajustes
    db = database.SessionLocal()
    try:
        ajustes.get(db, "retiro_dias_guarda")                       # carga el caché
        client.put("/config/ajustes", headers=admin, json={"retiro_dias_guarda": 45})
        assert ajustes.get(db, "retiro_dias_guarda") == 45           # sin esperar los 5 s
        client.put("/config/ajustes", headers=admin, json={"retiro_dias_guarda": 90})
        assert ajustes.get(db, "retiro_dias_guarda") == 90
    finally:
        db.close()


def test_claves_foraneas_activas(client, admin, make_user, make_ticket):
    from sqlalchemy import text
    with database.engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    # Borrar un usuario con actividad: mensaje claro, no un error 500 ni registros huérfanos
    h, cli = make_user()
    make_ticket(h)
    r = client.delete(f"/users/{cli['id']}", headers=admin)
    assert r.status_code == 400 and "Deshabilitalo" in r.json()["detail"]
    _, nuevo = make_user()
    assert client.delete(f"/users/{nuevo['id']}", headers=admin).status_code == 204   # sin actividad, sí
    r = client.post("/tickets/", headers=h, json={"producto_id": 999999, "producto": "X", "numero_serie": "FK",
                                                  "fecha_compra": "2026-01-01T00:00:00", "descripcion": "x"})
    assert r.status_code == 400


def test_etiqueta_repetida_no_duplica(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    for _ in range(2):
        assert client.post(f"/tickets/{t['id']}/tags", headers=admin, json={"tag_nombre": "Garantía"}).status_code in (200, 400)
    assert [x["nombre"] for x in client.get(f"/tickets/{t['id']}", headers=admin).json()["tags"]].count("Garantía") == 1


def test_resumen_cuenta_todo_y_respeta_al_cliente(client, admin, make_user, make_ticket):
    """Las tarjetas del listado: totales reales (no los 50 cargados) y el cliente ve solo lo suyo."""
    h, _ = make_user()
    otro, _ = make_user()
    antes = client.get("/tickets/stats/resumen", headers=admin).json()
    tickets = [make_ticket(h, serie=f"RES-{i}") for i in range(3)]
    make_ticket(otro, serie="RES-otro")
    client.put(f"/tickets/{tickets[0]['id']}/status", headers=admin, json={"estado": "Cerrado"})
    despues = client.get("/tickets/stats/resumen", headers=admin).json()
    assert despues["total"] - antes["total"] == 4
    assert despues["cerrados"] - antes["cerrados"] == 1
    assert client.get("/tickets/stats/resumen", headers=h).json() == {"total": 3, "nuevos": 2, "en_proceso": 0, "cerrados": 1,
                                                                         "por_estado": {"Nuevo": 2, "Cerrado": 1}}


def test_presupuestos_pendientes_sin_una_consulta_por_presupuesto(client, admin, make_user, make_ticket):
    h, _ = make_user()

    def crear(n):
        ids = []
        for i in range(n):
            t = make_ticket(h, serie=f"PRE-{i}")
            r = client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin, json={"items": [
                {"descripcion": "Pantalla", "cantidad": 2, "costo_interno": 1, "precio_cliente": 1000},
                {"descripcion": "Mano de obra", "cantidad": 1, "costo_interno": 0, "precio_cliente": 500 + i}]})
            assert r.status_code == 200, r.text
            r = client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "enviado"})
            assert r.status_code == 200, r.text
            ids.append(t["id"])
        return ids

    def totales():
        with contar_consultas() as c:
            filas = client.get("/tickets/presupuestos/pendientes", headers=admin).json()
        return c["total"], {f["id"]: f["total"] for f in filas}

    crear(2)
    pocos, _ = totales()
    nuevos = crear(8)
    muchos, por_id = totales()
    assert muchos == pocos, (pocos, muchos)
    assert [por_id[i] for i in nuevos] == [2500 + i for i in range(8)]


def test_panel_cuenta_en_una_consulta_y_coincide_con_el_resumen(client, admin, make_user, make_ticket):
    h, _ = make_user()
    for i, estado in enumerate(["Cerrado", "Cancelado", "En reparación", None]):
        t = make_ticket(h, serie=f"PAN-{i}")
        if estado:
            r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": estado})
            assert r.status_code == 200, r.text
    with contar_consultas() as c:
        d = client.get("/tickets/stats/dashboard", headers=admin).json()
    assert c["total"] <= 7, c        # usuario, estados finales, conteos, promedio y los tres gráficos
    r = client.get("/tickets/stats/resumen", headers=admin).json()
    assert d["total_tickets"] == r["total"] == sum(d["tickets_por_estado"].values())
    assert d["abiertos"] == r["nuevos"] + r["en_proceso"]
    assert d["cerrados"] == r["cerrados"]
    assert d["en_reparacion"] == r["por_estado"]["En reparación"]
    assert d["tickets_por_estado"] == r["por_estado"]


def test_panel_muestra_los_diez_productos_con_mas_tickets(client, admin, make_user):
    h, _ = make_user()
    marca = f"TOP{uuid.uuid4().hex[:5]}"
    # 12 productos nuevos: seguro hay más de 10, sin importar lo que dejaron otros tests
    for i in range(12):
        for j in range(2 if i == 0 else 1):
            r = client.post("/tickets/", headers=h, json={
                "producto": f"{marca}-{i}", "numero_serie": f"{marca}-{i}-{j}",
                "fecha_compra": "2026-01-01T00:00:00", "descripcion": "x"})
            assert r.status_code == 200, r.text
    d = client.get("/tickets/stats/dashboard", headers=admin).json()
    nombres, cantidades = list(d["fallas_por_producto"]), list(d["fallas_por_producto"].values())
    assert len(nombres) == 11 and nombres[-1] == "Otros"
    assert cantidades[:-1] == sorted(cantidades[:-1], reverse=True)
    assert sum(cantidades) <= d["total_tickets"]                    # solo los últimos 90 días


def test_otros_solo_si_hay_mas_de_diez_productos():
    from backend.app.routers.tickets import _fallas_por_producto
    diez = [(f"P{i}", 20 - i) for i in range(10)]
    assert _fallas_por_producto([]) == {}
    assert list(_fallas_por_producto(diez).items()) == diez
    assert list(_fallas_por_producto(diez + [("A", 2), ("B", 1)]).items()) == diez + [("Otros", 3)]
    # Un producto que se llama "Otros" entre los primeros no se pisa
    con_otros = [("Otros", 50)] + diez
    assert list(_fallas_por_producto(con_otros).items()) == diez[:9] + [("Otros", 50 + 11)]


def test_panel_no_junta_tecnicos_con_el_mismo_nombre(client, admin, make_user, make_ticket):
    h, _ = make_user()
    nombre = f"Homónimo {uuid.uuid4().hex[:6]}"
    tecnicos = []
    for _i in range(2):
        u = f"tec_{uuid.uuid4().hex[:8]}"
        r = client.post("/register", headers=admin, json={"username": u, "nombre": nombre, "email": f"{u}@test.com",
                                                         "password": "secret1", "rol": "tecnico"})
        assert r.status_code == 200, r.text
        tecnicos.append(r.json())
    _, unico = make_user(rol="tecnico")
    for tec, n in ((tecnicos[0], 1), (tecnicos[1], 2), (unico, 1)):
        for i in range(n):
            t = make_ticket(h, serie=f"HOM-{i}")
            assert client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tec["id"]}).status_code == 200
    d = client.get("/tickets/stats/dashboard", headers=admin).json()["tickets_por_tecnico"]
    assert d[f"{nombre} ({tecnicos[0]['username']})"] == 1
    assert d[f"{nombre} ({tecnicos[1]['username']})"] == 2
    assert nombre not in d
    assert d[unico["nombre"]] == 1                                  # sin homónimo, queda solo el nombre


def test_panel_con_tickets_sin_producto(client, admin, make_user):
    """Un ticket sin nombre de producto (la API lo permite) no rompe las estadísticas."""
    from backend.app.routers.tickets import _fallas_por_producto
    assert _fallas_por_producto([("A", 3), (None, 2), ("", 1), ("  ", 1)]) == {"Sin producto": 4, "A": 3}
    h, _ = make_user()
    r = client.post("/tickets/", headers=h, json={"numero_serie": f"SINPROD-{uuid.uuid4().hex[:6]}",
                                                   "fecha_compra": "2026-01-01T00:00:00", "descripcion": "no enciende"})
    assert r.status_code == 200, r.text
    assert r.json()["producto"] is None
    r = client.get("/tickets/stats/dashboard", headers=admin)
    assert r.status_code == 200, r.text
    assert all(isinstance(k, str) and k for k in r.json()["fallas_por_producto"])
