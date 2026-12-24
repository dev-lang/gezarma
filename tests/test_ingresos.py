"""Límites de ingreso: frenan al que prueba claves y no al resto del taller."""
import uuid
from datetime import timedelta

import pytest

from backend.app import auth, database, models
from backend.app.services import ingresos
from backend.app.timeutils import utcnow as ahora_real


@pytest.fixture(autouse=True)
def reloj(monkeypatch):
    """Reloj que se mueve a mano, y sin fallos de otras pruebas."""
    def limpiar():
        db = database.SessionLocal()
        db.query(models.LoginAttempt).filter_by(exitoso=False).delete()
        db.commit()
        db.close()
    limpiar()
    base, corrido = ahora_real(), {"es": timedelta()}
    monkeypatch.setattr(ingresos, "utcnow", lambda: base + corrido["es"])

    def al_minuto(m):
        corrido["es"] = timedelta(minutes=m)
    yield al_minuto
    limpiar()


def _entrar(client, usuario, clave="mala", ip=None):
    return client.post("/login", data={"username": usuario, "password": clave}).status_code


def _fallos(client, usuario, n=5):
    return [_entrar(client, usuario) for _ in range(n)]


def _fila(usuario, ip, minutos=0, exitoso=False, dias=0):
    db = database.SessionLocal()
    db.add(models.LoginAttempt(ip_address=ip, username=usuario, exitoso=exitoso,
                               fecha=ingresos.utcnow() - timedelta(minutes=minutos, days=dias)))
    db.commit()
    db.close()


def _pantalla(client, admin):
    return client.get("/config/login-attempts/stats", headers=admin).json()


def test_uno_que_se_equivoca_no_deja_afuera_a_los_demas(client, make_user):
    (_, a), (_, b) = make_user(password="secret1"), make_user(password="secret1")
    assert _fallos(client, a["username"]) == [401] * 5
    assert _entrar(client, a["username"], "secret1") == 429
    assert _entrar(client, b["username"], "secret1") == 200          # misma conexión, otra persona


def test_el_bloqueo_dura_lo_que_promete(client, make_user, reloj):
    _, u = make_user(password="secret1")
    _fallos(client, u["username"])
    r = client.post("/login", data={"username": u["username"], "password": "secret1"})
    assert r.status_code == 429 and 590 <= int(r.headers["Retry-After"]) <= 600
    reloj(6)
    assert _entrar(client, u["username"], "secret1") == 429
    reloj(11)
    assert _entrar(client, u["username"]) == 401                      # un error suelto no vuelve a bloquear
    assert _entrar(client, u["username"], "secret1") == 200


def test_errores_repartidos_no_bloquean(client, make_user, reloj):
    _, u = make_user(password="secret1")
    for m in (0, 3.5, 7, 10.5, 14):
        reloj(m)
        assert _entrar(client, u["username"]) == 401
    assert _entrar(client, u["username"], "secret1") == 200


def test_insistir_durante_el_bloqueo_no_lo_alarga(client, make_user, reloj):
    _, u = make_user(password="secret1")
    _fallos(client, u["username"])
    reloj(9)
    assert _entrar(client, u["username"]) == 429
    reloj(10.1)
    assert _entrar(client, u["username"], "secret1") == 200


def test_entrar_bien_pone_la_cuenta_en_cero(client, make_user):
    _, u = make_user(password="secret1")
    _fallos(client, u["username"], 4)
    assert _entrar(client, u["username"], "secret1") == 200
    assert _fallos(client, u["username"], 4) == [401] * 4
    assert _entrar(client, u["username"], "secret1") == 200


def test_topes_por_cuenta_y_por_conexion(client, admin, make_user):
    (_, a), (_, b) = make_user(password="secret1"), make_user(password="secret1")
    for i in range(14):
        _fila(a["username"], f"10.0.0.{i}")
    assert _entrar(client, a["username"]) == 401                      # el 15.º
    assert _entrar(client, a["username"], "secret1") == 429
    for i in range(29):
        _fila(f"?{i}", "testclient")
    assert _entrar(client, b["username"], "secret1") == 429           # 30 desde la misma conexión


def test_un_usuario_inventado_responde_igual_que_uno_real(client, make_user, monkeypatch):
    _, u = make_user(password="secret1")
    _, sin = make_user()
    db = database.SessionLocal()
    db.query(models.Usuario).filter_by(username=sin["username"]).update({"password_hash": None})
    db.commit()
    db.close()
    comparados, verificar = [], auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda c, h: comparados.append(h) or verificar(c, h))
    inventado = "nadie-" + uuid.uuid4().hex
    respuestas = {}
    for quien in (u["username"], inventado, sin["username"]):
        respuestas[quien] = [(r.status_code, r.json()["detail"][:28]) for r in
                             (client.post("/login", data={"username": quien, "password": "mala"}) for _ in range(6))]
    assert respuestas[u["username"]] == respuestas[inventado] == respuestas[sin["username"]]
    assert len(comparados) == 15 and all(h and h.startswith("$2") for h in comparados)    # el mismo trabajo


def test_lo_escrito_en_usuario_no_se_guarda_si_no_existe(client):
    clave = "MiClaveSecreta-" + uuid.uuid4().hex
    assert _entrar(client, clave) == 401
    assert _entrar(client, "x" * 5000) == 401
    db = database.SessionLocal()
    nombres = [n for n, in db.query(models.LoginAttempt.username).filter_by(exitoso=False)]
    db.close()
    assert len(nombres) == 2 and all(n.startswith("?") and len(n) < 40 for n in nombres)


def test_la_pantalla_muestra_a_los_bloqueados_y_los_desbloquea(client, admin, make_user, reloj):
    _, u = make_user(password="secret1")
    _fallos(client, u["username"])
    reloj(6)
    fila = next(f for f in _pantalla(client, admin) if f["bloqueado"])
    assert fila["tipo"] == "ingreso" and fila["usuario"] == u["username"] and 230 <= fila["restante"] <= 240
    assert client.delete("/config/login-attempts", headers=admin, params={"ip": fila["ip"], "usuario": fila["clave"]}).status_code == 200
    assert _entrar(client, u["username"], "secret1") == 200
    # Por cuenta
    for i in range(15):
        _fila(u["username"], f"10.0.0.{i}")
    fila = next(f for f in _pantalla(client, admin) if f["tipo"] == "cuenta")
    assert fila["usuario"] == u["username"] and _entrar(client, u["username"], "secret1") == 429
    client.delete("/config/login-attempts", headers=admin, params={"usuario": fila["clave"]})
    assert _entrar(client, u["username"], "secret1") == 200
    # Por conexión, y con usuarios que no existen
    for i in range(30):
        _fila(f"?{i}", "testclient")
    filas = _pantalla(client, admin)
    fila = next(f for f in filas if f["tipo"] == "conexion")
    assert fila["ip"] == "testclient" and all(f["usuario"] is None for f in filas if f["clave"] and f["clave"][0] == "?")
    client.delete("/config/login-attempts", headers=admin, params={"ip": "testclient"})
    assert _entrar(client, u["username"], "secret1") == 200


def test_limpieza_diaria(client, make_user):
    _, u = make_user()
    propio = f"limpieza-{uuid.uuid4().hex[:6]}"
    _fila(u["username"], propio, dias=91)
    _fila(u["username"], propio, dias=100, exitoso=True)
    _fila(u["username"], propio, dias=95, exitoso=True)              # el último ingreso bueno: queda
    _fila(u["username"], propio, dias=89)
    _fila("cuenta-borrada", propio, dias=95, exitoso=True)
    _fila("lo que alguien escribió antes de esta versión", propio, dias=1)
    db = database.SessionLocal()
    ingresos.limpiar(db)
    dias = [(ingresos.utcnow() - f).days for f, in db.query(models.LoginAttempt.fecha).filter_by(ip_address=propio)
            .order_by(models.LoginAttempt.fecha)]
    db.query(models.LoginAttempt).filter_by(ip_address=propio).delete()
    db.commit()
    db.close()
    assert dias == [95, 89]


# ── Largos máximos ───────────────────────────────────────────────────────────
def test_registro_con_textos_larguisimos_no_crea_la_cuenta(client):
    n = uuid.uuid4().hex[:8]
    bien = {"username": n, "nombre": n, "email": f"{n}@t.com", "password": "secret1"}
    for mal in ({"username": "u" * 151}, {"email": "a" * 250 + "@t.com"}, {"nombre": "n" * 121}):
        r = client.post("/register", json={**bien, **mal})
        assert r.status_code == 422 and "hasta" in r.json()["detail"][0]["msg"]
    db = database.SessionLocal()
    assert not db.query(models.Usuario).filter_by(nombre=n).first()
    db.close()


def test_topes_al_escribir_y_no_al_leer(client, admin, make_user, make_ticket):
    h, u = make_user()
    t = make_ticket(h)
    base = {"producto": "X", "numero_serie": "LAR-1", "fecha_compra": "2026-01-01T00:00:00", "descripcion": "ok"}
    for mal in ({"numero_serie": "S" * 81}, {"producto": "P" * 201}, {"descripcion": "d" * 5001}):
        assert client.post("/tickets/", headers=h, json={**base, **mal}).status_code == 422, mal
    assert client.post(f"/tickets/{t['id']}/comments", headers=h, json={"comentario": "c" * 5001}).status_code == 422
    assert client.patch(f"/users/{u['id']}/profile", headers=h, json={"nombre": "n" * 121}).status_code == 422
    # Uno de antes, más largo que el tope: se abre, se edita lo demás y se clona
    db = database.SessionLocal()
    db.get(models.Ticket, t["id"]).descripcion = "v" * 6000
    db.commit()
    db.close()
    assert len(client.get(f"/tickets/{t['id']}", headers=h).json()["descripcion"]) == 6000
    campos = {"descripcion": "v" * 6000, "prioridad": "Alta"}
    assert client.patch(f"/tickets/{t['id']}/fields", headers=admin, json=campos).status_code == 200
    assert client.patch(f"/tickets/{t['id']}/fields", headers=admin, json={"descripcion": "w" * 6000}).status_code == 400
    assert client.post(f"/tickets/{t['id']}/clone", headers=admin, json={"relacionar": True}).status_code == 200


def test_tope_de_tickets_por_dia_de_un_cliente(client, admin, make_user, make_ticket):
    h, u = make_user()
    id_ = make_ticket(h)["id"]
    db = database.SessionLocal()
    t = db.get(models.Ticket, id_)
    db.add_all([models.Ticket(numero_rma=f"TOPE-{u['id']}-{i}", usuario_id=t.usuario_id, producto="X", numero_serie="S",
                              descripcion="d", estado="Nuevo", prioridad="Normal", fecha_compra=t.fecha_compra) for i in range(49)])
    db.commit()
    base = {"producto": "X", "numero_serie": "TOP-1", "fecha_compra": "2026-01-01T00:00:00", "descripcion": "ok"}
    try:
        r = client.post("/tickets/", headers=h, json=base)
        assert r.status_code == 429 and "50" in r.json()["detail"]
        assert client.post("/tickets/", headers=admin, json=base).status_code == 200       # el taller, sin tope
    finally:
        db.query(models.Ticket).filter(models.Ticket.numero_rma.like(f"TOPE-{u['id']}-%")).delete()
        db.commit()
        db.close()


def test_avisa_una_vez_si_el_proxy_no_esta_configurado(client, caplog):
    ingresos._aviso_proxy.clear()
    for _ in range(2):
        client.post("/login", data={"username": "nadie", "password": "x"}, headers={"X-Forwarded-For": "203.0.113.9"})
    avisos = [r for r in caplog.records if "FORWARDED_ALLOW_IPS" in r.getMessage()]
    assert len(avisos) == 1 and "seguimiento" in avisos[0].getMessage()
