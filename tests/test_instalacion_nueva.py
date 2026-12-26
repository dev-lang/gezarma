"""Una instalación nueva nace cerrada: clave de admin propia y sin registro abierto. Y el mostrador
pide confirmar de quién es una cuenta con clave que nunca terminó una reparación."""
import re
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app import ajustes, auth, config, database, models, recuperar_acceso
from backend.app.database import run_migrations
from backend.app.services import semilla
from conftest import ADMIN_PASSWORD, login
from test_recepcion import EQUIPO


# ── La clave inicial ─────────────────────────────────────────────────────────
@pytest.fixture
def arrancar(tmp_path, monkeypatch, capsys):
    """arrancar("a") es un arranque del programa con esa base; devuelve (clave que mostró, admin)."""
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    motores = {}

    def _arrancar(base):
        if base not in motores:
            motores[base] = create_engine(f"sqlite:///{tmp_path / base}.db")
            run_migrations(motores[base])
        ajustes.invalidar_cache()
        capsys.readouterr()
        with sessionmaker(autoflush=False, expire_on_commit=False, bind=motores[base])() as db:
            semilla.sembrar(db)
            ajustes.invalidar_cache()
            visto = re.search(r"Contraseña: +(\S+)", capsys.readouterr().out)
            guardado = {f.clave: f.valor for f in db.query(models.ConfigSistema)}
            return visto and visto[1], db.query(models.Usuario).filter_by(username="admin").one(), guardado
    yield _arrancar
    ajustes.invalidar_cache()
    for m in motores.values():
        m.dispose()


def test_cada_instalacion_tiene_su_clave(arrancar, caplog):
    with caplog.at_level("DEBUG"):
        (una, admin, guardado), (otra, *_) = arrancar("a"), arrancar("b")
    assert una and otra and una != otra
    assert auth.verify_password(una, admin.password_hash) and admin.must_change_password
    assert not auth.verify_password("admin123", admin.password_hash)
    # Solo en la ventana: ni en el registro, que el taller puede mandar para pedir ayuda, ni en la base
    assert una not in caplog.text and una not in str(guardado)


def test_la_clave_se_puede_leer_y_escribir_sin_confundirse(arrancar):
    claves = "".join(arrancar(str(i))[0] for i in range(6))
    assert not set(claves) & set("0O1lI") and len(claves) == 60


def test_reiniciar_antes_del_primer_ingreso_muestra_otra(arrancar):
    primera, _, _ = arrancar("a")
    segunda, admin, _ = arrancar("a")
    assert segunda and segunda != primera
    assert auth.verify_password(segunda, admin.password_hash) and not auth.verify_password(primera, admin.password_hash)
    assert admin.must_change_password


def test_despues_del_primer_ingreso_no_cambia_mas(client, admin):
    with database.SessionLocal() as db:
        ajustes.set(db, "admin_clave_generada", True)
        db.commit()
    ajustes.invalidar_cache()

    def marca():
        ajustes.invalidar_cache()
        with database.SessionLocal() as db:
            return ajustes.get(db, "admin_clave_generada")
    try:
        assert login(client, "admin", "otra-clave") is None and marca() is True       # equivocarse no cuenta
        assert login(client, "admin", ADMIN_PASSWORD) and marca() is False
        with database.SessionLocal() as db:
            antes = db.query(models.Usuario.password_hash).filter_by(username="admin").scalar()
            semilla.sembrar(db)
            assert db.query(models.Usuario.password_hash).filter_by(username="admin").scalar() == antes
    finally:
        with database.SessionLocal() as db:
            ajustes.set(db, "admin_clave_generada", False)
            db.commit()
        ajustes.invalidar_cache()


def test_recuperar_el_acceso_tambien_la_deja_fija(arrancar, tmp_path):
    arrancar("a")
    motor = create_engine(f"sqlite:///{tmp_path / 'a'}.db")
    with sessionmaker(autoflush=False, bind=motor)() as db:
        clave = recuperar_acceso.recuperar(db, "admin")
    motor.dispose()
    mostrada, admin, _ = arrancar("a")
    assert mostrada is None and auth.verify_password(clave, admin.password_hash)


def test_con_ADMIN_PASSWORD_es_la_elegida_y_no_se_muestra(arrancar, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "La-elegida-1")
    for _ in range(2):
        mostrada, admin, _ = arrancar("a")
        assert mostrada is None and auth.verify_password("La-elegida-1", admin.password_hash)
        assert not admin.must_change_password
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "admin123")          # la que publicaba el README: se cambia al entrar
    assert arrancar("b")[1].must_change_password


def test_si_la_define_antes_de_entrar_vale_esa(arrancar, monkeypatch):
    """Arrancó, no encontró la clave y la puso en el .env: nadie entró todavía, así que es como empezar."""
    arrancar("a")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "La-elegida-1")
    mostrada, admin, _ = arrancar("a")
    assert mostrada is None and auth.verify_password("La-elegida-1", admin.password_hash) and not admin.must_change_password


def test_una_base_en_uso_no_se_toca(arrancar, monkeypatch):
    """La que ya venía de antes, con la clave que sea y el registro sin tocar."""
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "admin123")
    arrancar("a")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    mostrada, admin, _ = arrancar("a")
    assert mostrada is None and auth.verify_password("admin123", admin.password_hash)


# ── El registro de clientes ──────────────────────────────────────────────────
def test_nace_sin_registro_abierto(arrancar, tmp_path):
    assert arrancar("a")[2]["registro_publico"] == "0"
    motor = create_engine(f"sqlite:///{tmp_path / 'a'}.db")
    with sessionmaker(bind=motor)() as db:                             # lo prende el dueño: reiniciar no lo apaga
        ajustes.set(db, "registro_publico", True)
        db.commit()
    motor.dispose()
    assert arrancar("a")[2]["registro_publico"] == "1"


def test_en_una_base_en_uso_sigue_como_estaba(arrancar, tmp_path):
    arrancar("a")
    motor = create_engine(f"sqlite:///{tmp_path / 'a'}.db")
    with sessionmaker(bind=motor)() as db:                             # el ajuste nunca se tocó
        db.query(models.ConfigSistema).filter_by(clave="registro_publico").delete()
        db.commit()
    motor.dispose()
    assert "registro_publico" not in arrancar("a")[2] and ajustes.DEFS["registro_publico"]["default"] is True


# ── Confirmar de quién es la cuenta ──────────────────────────────────────────
def _ficha(client, tecnico, u):
    lista = client.get("/mostrador/clientes", params={"q": u["username"]}, headers=tecnico).json()
    ficha, = [c for c in lista if c["id"] == u["id"]]
    assert client.get(f"/mostrador/clientes/{u['id']}", headers=tecnico).json() == ficha    # desde «Elegir a…», lo mismo
    return ficha


def test_confirmar_nombre_y_telefono(client, admin, make_user, make_ticket):
    tecnico, _ = make_user("tecnico")
    nombre = f"web_{uuid.uuid4().hex[:6]}"
    u = client.post("/register", json={"username": nombre, "nombre": "Desde Internet", "email": f"{nombre}@t.com",
                                       "password": "secret1"}).json()
    assert _ficha(client, tecnico, u)["confirmar"] is True
    h = login(client, nombre, "secret1")
    t1, t2 = make_ticket(h), make_ticket(h)
    client.put(f"/tickets/{t1['id']}/status", headers=admin, json={"estado": "Cancelado"})
    assert _ficha(client, tecnico, u)["confirmar"] is True             # abierto o cancelado no alcanza
    client.put(f"/tickets/{t2['id']}/status", headers=admin, json={"estado": "Cerrado"})
    assert _ficha(client, tecnico, u)["confirmar"] is False


def test_un_cliente_cargado_en_el_mostrador_no_se_confirma(client, make_user):
    tecnico, _ = make_user("tecnico")
    t = client.post("/mostrador/ingreso", headers=tecnico, json={"ticket": EQUIPO, "cliente_nuevo": {
        "nombre": f"Mostrador {uuid.uuid4().hex[:6]}", "telefono": f"11{uuid.uuid4().int % 10**8:08d}"}}).json()
    assert client.get(f"/mostrador/clientes/{t['usuario_id']}", headers=tecnico).json()["confirmar"] is False


def test_la_ficha_es_solo_de_clientes_y_para_el_taller(client, make_user):
    (cli, u), (tecnico, t) = make_user(), make_user("tecnico")
    assert client.get(f"/mostrador/clientes/{u['id']}", headers=cli).status_code == 403
    assert client.get(f"/mostrador/clientes/{t['id']}", headers=tecnico).status_code == 404
    assert client.get("/mostrador/clientes/999999", headers=tecnico).status_code == 404


# ── El mail ya es de otra cuenta ─────────────────────────────────────────────
def test_mail_repetido_deja_cargarlo_sin_el_mail(client, admin, make_user):
    tecnico, _ = make_user("tecnico")
    _, u = make_user()
    nuevo = {"nombre": "Otra Persona", "telefono": f"11{uuid.uuid4().int % 10**8:08d}", "email": u["email"].upper()}
    r = client.post("/mostrador/ingreso", headers=tecnico, json={"cliente_nuevo": nuevo, "ticket": EQUIPO})
    assert r.status_code == 409 and r.json()["detail"]["email_repetido"] is True
    assert "email" in r.json()["detail"]["mensaje"] and u["nombre"] not in r.text      # qué chocó, no de quién es
    r = client.post("/mostrador/ingreso", headers=tecnico, json={"cliente_nuevo": {**nuevo, "email": ""}, "ticket": EQUIPO})
    assert r.status_code == 200, r.text

    client.patch(f"/users/{u['id']}", headers=admin, json={"activo": False})            # deshabilitado: sí se dice quién es
    r = client.post("/mostrador/ingreso", headers=tecnico, json={"ticket": EQUIPO, "cliente_nuevo": {
        **nuevo, "telefono": f"11{uuid.uuid4().int % 10**8:08d}"}})
    assert r.status_code == 409 and u["nombre"] in r.json()["detail"]["mensaje"] and r.json()["detail"]["email_repetido"]
