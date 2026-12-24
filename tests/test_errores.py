"""Un error 500 trae un código corto que está en el registro; y un mail que falla deja con qué buscarlo."""
import logging
import re
import smtplib

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routers import tags
from backend.app.services import documentos, email


@pytest.fixture
def roto(client, monkeypatch):
    """La app con una ruta que se rompe (los adentros de GET /tags/) y un cliente que ve la respuesta."""
    class Rota:
        def __getattr__(self, _):
            raise KeyError("dato de Juana Secreta")
    monkeypatch.setattr(tags, "models", Rota())
    return TestClient(app, raise_server_exceptions=False)


def _linea(caplog):
    return next(r.getMessage() for r in caplog.records if "código" in r.getMessage())


def test_el_codigo_de_la_respuesta_esta_en_el_registro(roto, admin, caplog):
    with caplog.at_level(logging.ERROR, "uvicorn.error"):
        r = roto.get("/tags/?q=RMA-SECRETO", headers=admin)
    assert r.status_code == 500
    codigo = re.search(r": ([A-Z0-9]{6})$", r.json()["detail"]).group(1)
    linea = _linea(caplog)
    assert codigo in linea and "GET /tags/" in linea and "admin" in linea and "KeyError" in linea
    assert re.search(r"tags\.py:\d+|test_errores\.py:\d+", linea)
    assert "SECRETO" not in linea and "Juana" not in linea and admin["Authorization"][10:40] not in linea


def test_del_cliente_no_queda_el_nombre_de_usuario(client, make_user, caplog, monkeypatch):
    h, u = make_user()
    from backend.app.routers import portal
    monkeypatch.setattr(portal.retiro, "estado_retiro", lambda db: 1 / 0)
    monkeypatch.setattr(portal.estados_service, "finales", lambda db: 1 / 0)
    c = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, "uvicorn.error"):
        assert c.get("/portal/equipos", headers=h).status_code == 500
    linea = _linea(caplog)
    assert "usuario: cliente" in linea and u["username"] not in linea and "ZeroDivisionError" in linea


def test_la_ruta_va_en_una_linea_y_con_largo_maximo():
    from backend.app.services.errores import ruta_segura
    assert ruta_segura("/a\r\nERROR inventado\x1b[31m") == "/aERROR inventado[31m"
    assert len(ruta_segura("/" + "x" * 5000)) <= 201


def test_los_demas_errores_salen_como_siempre(client, admin):
    r = client.get("/tickets/999999", headers=admin)
    assert r.status_code == 404 and r.json() == {"detail": "Ticket no encontrado"}


def test_el_error_se_traduce(roto, admin):
    r = roto.get("/tags/", headers={**admin, "Accept-Language": "en"})
    assert r.json()["detail"].startswith("Something went wrong")


def test_un_mail_con_un_error_nuestro_deja_archivo_y_linea(client, caplog):
    def trabajo(db):
        documentos.algo_que_no_existe
    with caplog.at_level(logging.WARNING, "uvicorn.error"):
        email._ejecutar(trabajo)
    assert "test_errores.py" in caplog.text and "AttributeError" in caplog.text


def test_un_destinatario_rechazado_no_deja_su_direccion(client, caplog):
    def rechazar(db):
        try:
            raise smtplib.SMTPRecipientsRefused({"juana.secreta@mail.com": (550, b"no such user juana.secreta@mail.com")})
        except smtplib.SMTPException as e:
            raise email.ErrorEmail(f"No se pudo enviar: {e}")
    with caplog.at_level(logging.WARNING, "uvicorn.error"):
        email._ejecutar(rechazar)
    assert "SMTPRecipientsRefused 550" in caplog.text and "juana" not in caplog.text
