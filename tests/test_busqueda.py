"""Encontrar el equipo por cliente, teléfono o serie: la búsqueda de arriba y el lector."""
import uuid

import pytest


def _buscar(client, h, q, **k):
    r = client.get("/tickets/search/global", params={"q": q, **k}, headers=h)
    assert r.status_code == 200, r.text
    return [t["id"] for t in r.json()]


@pytest.fixture
def ingreso(client, admin):
    """ingreso(nombre, telefono, serie) → el ticket, cargado en el mostrador."""
    def cargar(nombre, telefono, serie=None):
        r = client.post("/mostrador/ingreso", headers=admin, json={
            "cliente_nuevo": {"nombre": nombre, "telefono": telefono},
            "ticket": {"producto": "Notebook B", "numero_serie": serie or f"BUS-{uuid.uuid4().hex[:8]}",
                       "fecha_compra": "2026-01-10T00:00:00", "descripcion": "No enciende"}})
        assert r.status_code == 200, r.text
        return r.json()
    return cargar


def _telefono():
    n = f"{uuid.uuid4().int % 10**8:08d}"
    return n, f"11{n}"


def test_por_apellido_y_por_telefono_escrito_de_cualquier_forma(client, admin, make_user, ingreso):
    n, tel = _telefono()
    apellido = f"Zuviría{uuid.uuid4().hex[:5]}"
    t = ingreso(f"Marta {apellido}", tel)
    tec, _ = make_user(rol="tecnico")
    for q in (apellido, apellido[:6] + apellido[6:].upper(), f"11 {n[:4]}-{n[4:]}", tel, f"({n[:4]}) {n[4:]}", n[4:] + ""):
        for h in (admin, tec):
            assert t["id"] in _buscar(client, h, q), q
    # El guardado también puede tener signos (cuentas viejas o editadas a mano)
    client.patch(f"/users/{t['usuario_id']}", headers=admin, json={"telefono": f"+54 9 (11) {n[:4]}.{n[4:]}"})
    assert t["id"] in _buscar(client, admin, tel)
    assert client.get("/mostrador/clientes", params={"q": tel}, headers=admin).json()[0]["id"] == t["usuario_id"]


def test_menos_de_cuatro_digitos_o_un_texto_con_numeros_no_buscan_telefonos(client, admin, ingreso):
    n, tel = _telefono()
    t = ingreso("Pocos Dígitos", tel)
    assert t["id"] not in _buscar(client, admin, tel[2:5])
    assert t["id"] not in _buscar(client, admin, f"SN-{n}")          # es una serie, no un teléfono


def test_el_cliente_sigue_buscando_solo_en_lo_suyo(client, admin, make_user, make_ticket, ingreso):
    n, tel = _telefono()
    ajeno = ingreso(f"Ajeno {n}", tel)
    h, u = make_user()
    client.patch(f"/users/{u['id']}", headers=admin, json={"telefono": tel})
    propio = make_ticket(h, serie=f"PROPIO-{n}")
    for q in (f"Ajeno {n}", tel, f"11 {n[:4]}-{n[4:]}", ajeno["numero_rma"], u["nombre"]):
        assert _buscar(client, h, q) == [], q                         # ni por sus propios datos: no cambia nada
    assert _buscar(client, h, f"PROPIO-{n}") == [propio["id"]]


def test_el_rma_o_la_serie_exactos_salen_primero(client, admin, make_user, make_ticket):
    h, _ = make_user()
    serie = f"EXA-{uuid.uuid4().hex[:6]}".upper()
    exacto = make_ticket(h, serie=serie)
    otros = [make_ticket(h, serie=f"{serie}-{i}") for i in range(3)]
    mencion = make_ticket(h, serie=f"M-{uuid.uuid4().hex[:6]}")
    client.post(f"/tickets/{mencion['id']}/comments", headers=admin, json={"comentario": f"viene del {exacto['numero_rma']}"})
    assert _buscar(client, admin, f" {serie.lower()} ")[0] == exacto["id"]
    assert _buscar(client, admin, exacto["numero_rma"].lower())[0] == exacto["id"]
    assert set(_buscar(client, admin, serie)) == {exacto["id"], *(t["id"] for t in otros)}
    assert _buscar(client, admin, serie, limit=1) == [exacto["id"]]   # se resuelve antes de cortar


def test_la_serie_trae_primero_el_ticket_abierto(client, admin, make_user, make_ticket):
    """El lector abre el único ticket abierto: no puede quedar afuera del corte por ser viejo."""
    h, _ = make_user()
    serie = f"VIEJO-{uuid.uuid4().hex[:6]}".upper()
    abierto = make_ticket(h, serie=serie)
    for _ in range(5):
        t = make_ticket(h, serie=serie)
        client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Cancelado"})
    lista = client.get("/mostrador/serie", params={"numero": serie}, headers=admin).json()
    assert len(lista) == 5 and lista[0]["id"] == abierto["id"] and [x["abierto"] for x in lista] == [True] + [False] * 4
