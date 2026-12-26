"""Ingreso más rápido: avisos que no prometen de más y prioridad que sirva."""
import uuid

import pytest

from backend.app import database, models
from test_recepcion import CHECKLIST, EQUIPO, _nuevo


def _ingresar(client, h, cliente, **ticket):
    checklist = ticket.pop("checklist", {})
    return client.post("/mostrador/ingreso", headers=h, json={
        **cliente, "ticket": {**EQUIPO, "numero_serie": f"IR-{uuid.uuid4().hex[:8]}", **ticket}, "checklist": checklist})


@pytest.fixture
def cuenta(client, admin):
    """cuenta(activa=…, rol=…) → (datos, teléfono, mail)."""
    def crear(activa=True, rol="cliente", tipo="persona", telefono=None):
        n = f"ir_{uuid.uuid4().hex[:6]}"
        u = client.post("/register", headers=admin, json={"username": n, "nombre": f"Persona {n}", "email": f"{n}@test.com",
                                                          "password": "secret1", "rol": rol, "tipo_cliente": tipo}).json()
        tel = telefono or f"11{uuid.uuid4().int % 10**8:08d}"
        assert client.patch(f"/users/{u['id']}", headers=admin, json={"telefono": tel, "activo": activa, "otra_persona": True}).status_code == 200
        return {**u, "nombre": f"Persona {n}"}, tel, f"{n}@test.com"
    return crear


def test_una_cuenta_deshabilitada_se_nombra_y_no_manda_a_la_lista(client, admin, cuenta):
    u, tel, mail = cuenta(activa=False)
    for contacto in ({"telefono": tel}, {"telefono": "", "email": mail}):
        r = _ingresar(client, admin, {"cliente_nuevo": _nuevo(**contacto)})
        d = r.json()["detail"]
        assert r.status_code in (400, 409) and u["nombre"] in str(d) and "deshabilitada" in str(d) and "administrador" in str(d)
        assert "lista" not in str(d)
    db = database.SessionLocal()
    assert db.get(models.Usuario, u["id"]).activo is False          # no se habilita sola
    db.close()


def test_si_hay_una_activa_gana_su_mensaje(client, admin, cuenta):
    _, tel, _ = cuenta(activa=False)
    activa, _, _ = cuenta(telefono=tel)
    d = str(_ingresar(client, admin, {"cliente_nuevo": _nuevo(telefono=tel)}).json()["detail"])
    assert "deshabilitada" not in d and "Ese teléfono ya es de" in d


def test_el_mail_de_alguien_del_taller_no_manda_a_buscarlo_entre_los_clientes(client, admin, cuenta):
    u, _, mail = cuenta(rol="tecnico")
    r = _ingresar(client, admin, {"cliente_nuevo": _nuevo(email=mail)})
    assert r.status_code == 409 and r.json()["detail"]["mensaje"] == "Ese email ya está en uso."


# ── Prioridad ────────────────────────────────────────────────────────────────

VIEJA = "2015-01-01T00:00:00"             # fuera de garantía


@pytest.mark.parametrize("tipo, elegida, queda", [
    ("persona", None, "Normal"), ("persona", "", "Normal"), ("persona", "Baja", "Baja"), ("persona", "Normal", "Normal"),
    ("empresa", None, "Alta"), ("empresa", "", "Alta"), ("empresa", "Normal", "Normal"), ("empresa", "Urgente", "Urgente")])
def test_la_automatica_y_la_elegida(client, admin, cuenta, tipo, elegida, queda):
    u, _, _ = cuenta(tipo=tipo)
    extra = {} if elegida is None else {"prioridad": elegida}
    for fecha in (VIEJA, "2026-06-01T00:00:00"):
        t = _ingresar(client, admin, {"cliente_id": u["id"]}, fecha_compra=fecha, **extra).json()
        assert t["prioridad"] == queda


def test_la_del_cliente_sigue_siempre_automatica(client, make_user):
    h, _ = make_user()
    for p in ("Urgente", "Baja"):
        t = client.post("/tickets/", headers=h, json={**EQUIPO, "numero_serie": f"IR-{uuid.uuid4().hex[:8]}", "prioridad": p}).json()
        assert t["prioridad"] == "Normal"


def test_un_reingreso_en_garantia_sube_igual(client, admin, cuenta, make_user):
    u, _, _ = cuenta()
    _, tec = make_user(rol="tecnico")
    serie = f"RE-{uuid.uuid4().hex[:6]}"
    t = _ingresar(client, admin, {"cliente_id": u["id"]}, numero_serie=serie).json()
    client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tec["id"]})
    for e in ("En reparación", "Reparado", "Cerrado"):
        client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": e})
    r = _ingresar(client, admin, {"cliente_id": u["id"]}, numero_serie=serie, prioridad="Normal").json()
    assert r["reingreso_garantia"] is True and r["prioridad"] == "Alta"


@pytest.mark.parametrize("original, clon", [("Baja", "Baja"), ("Normal", "Alta"), ("Alta", "Alta"), ("Urgente", "Urgente")])
def test_el_clon_va_en_automatica_salvo_que_se_haya_elegido_otra(client, admin, cuenta, original, clon):
    u, _, _ = cuenta(tipo="empresa")                  # la automática de una empresa es Alta
    t = _ingresar(client, admin, {"cliente_id": u["id"]}, prioridad=original).json()
    c = client.post(f"/tickets/{t['id']}/clone", headers=admin, json={"relacionar": True}).json()
    assert c["prioridad"] == clon


# ── Papel ────────────────────────────────────────────────────────────────────

def test_la_linea_de_bloqueo_sale_solo_si_se_respondio(client, admin):
    def papel(respuesta):
        t = _ingresar(client, admin, {"cliente_nuevo": _nuevo()}, checklist={**CHECKLIST, "tiene_bloqueo": respuesta}).json()
        return client.get(f"/tickets/{t['id']}/documentos/ingreso?formato=html", headers=admin).text
    assert "Bloqueo" in papel(True) and "Bloqueo" in papel(False) and "Bloqueo" not in papel(None)
