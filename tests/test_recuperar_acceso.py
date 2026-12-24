"""Se perdió la clave de admin: se genera una temporal desde la PC del servidor."""
import re

import pytest

from backend.app import database, models, recuperar_acceso
from backend.app.services import candado
from conftest import login


@pytest.fixture(autouse=True)
def _sin_bloquear_a_los_demas():
    """Los ingresos fallidos cuentan para la IP, que es una sola: se empieza y se termina sin ninguno."""
    def borrar():
        with database.SessionLocal() as db:
            db.query(models.LoginAttempt).filter_by(exitoso=False).delete()
            db.commit()
    borrar()
    yield
    borrar()


@pytest.fixture
def correr(monkeypatch, capsys):
    """Como con la app cerrada: el candado de los tests lo tiene este mismo proceso."""
    def _correr(*responde):
        respuestas = iter(responde)
        codigo = recuperar_acceso.main(preguntar=lambda _: next(respuestas))
        return codigo, capsys.readouterr().out
    return _correr


def _clave(texto):
    return re.search(r"Clave temporal: (\S+)", texto)[1]


@pytest.fixture
def otro_admin(make_user):
    h, u = make_user("administrador")
    yield h, u
    with database.SessionLocal() as db:             # que no quede: los avisos van a todos los administradores
        db.query(models.Usuario).filter_by(id=u["id"]).update({"activo": False})
        db.commit()


def test_se_entra_con_la_temporal_y_obliga_a_cambiarla(client, otro_admin, correr):
    viejo, u = otro_admin
    for _ in range(3):
        client.post("/login", data={"username": u["username"], "password": "mala"})
    codigo, texto = correr(u["username"])
    assert codigo == 0
    with database.SessionLocal() as db:
        assert db.query(models.LoginAttempt).filter_by(username=u["username"], exitoso=False).count() == 0
    assert client.get("/users/me/panel", headers=viejo).status_code == 401            # se cerraron sus sesiones
    assert login(client, u["username"], "secret1") is None
    h = login(client, u["username"], _clave(texto))
    assert client.get("/tickets/", headers=h).status_code == 403                # primero, cambiarla
    r = client.post("/users/change-password", headers=h, json={"current_password": _clave(texto), "new_password": "Nueva-clave-9"})
    assert r.status_code == 200, r.text
    assert client.get("/tickets/", headers=login(client, u["username"], "Nueva-clave-9")).status_code == 200
    with database.SessionLocal() as db:
        fila = db.query(models.Auditoria).order_by(models.Auditoria.id.desc()).first()
        assert fila.usuario_id is None and "desde la PC del servidor" in fila.detalle and u["username"] in fila.detalle
        assert _clave(texto) not in fila.detalle


def test_rechaza_lo_que_no_corresponde(client, make_user, correr):
    _, cliente = make_user()
    codigo, texto = correr("no-existe")
    assert codigo == 1 and "No hay" in texto and "Clave temporal" not in texto
    codigo, texto = correr(cliente["username"])
    assert codigo == 1 and "cliente" in texto and "Clave temporal" not in texto
    assert login(client, cliente["username"], "secret1")
    assert correr("")[0] == 1


def test_una_cuenta_deshabilitada_no_se_habilita_sola(make_user, correr):
    _, u = make_user("tecnico")
    with database.SessionLocal() as db:
        db.query(models.Usuario).filter_by(id=u["id"]).update({"activo": False})
        db.commit()
    codigo, texto = correr(u["username"])
    assert codigo == 1 and "deshabilitada" in texto
    with database.SessionLocal() as db:
        assert db.get(models.Usuario, u["id"]).activo is False


def test_con_la_app_abierta_no_corre(correr, monkeypatch):
    def ocupado(_):
        raise candado.EnUso("abierto")
    monkeypatch.setattr(candado, "tomar", ocupado)
    codigo, texto = correr("admin")
    assert codigo == 1 and "Cerralo" in texto
