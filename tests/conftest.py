"""Configuración común de los tests.

Cada corrida usa una base SQLite y una carpeta de adjuntos temporales, así que
no toca la base local (rma_system.db) ni uploads/. Las variables de entorno se
fijan ANTES de importar la app, porque la config se lee al importarla.
"""
import os
import re
import tempfile
import time
import uuid

# El reloj del proceso en hora argentina (UTC-3): si el servidor corriera en UTC,
# los errores de mezclar hora local con UTC no se notarían en los tests.
os.environ["TZ"] = "America/Argentina/Buenos_Aires"
if hasattr(time, "tzset"):
    time.tzset()

_TMP = tempfile.mkdtemp(prefix="gezarma-tests-")
# Todas las variables que lee la app: la que falte acá la puede traer el .env de la PC
# (tests/test_convenciones.py avisa si aparece una nueva).
ENTORNO = {
    "DATABASE_URL": f"sqlite:///{os.path.join(_TMP, 'test.db')}",
    "UPLOAD_DIR": os.path.join(_TMP, "uploads"),
    "SECRET_KEY": "clave-de-test", "SECRET_KEY_FILE": "",
    "ADMIN_PASSWORD": "admin-test-123", "ADMIN_EMAIL": "admin@gezarma.local",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "1440",
    "CORS_ORIGINS": "", "API_DOCS": "", "PUBLIC_URL": "https://rma.pruebas.com",
    "TIMEZONE": "America/Argentina/Buenos_Aires",
    "TAREAS_PERIODICAS": "0",           # la revisión de SLA se prueba llamándola directo
    "BACKUP_DIR": os.path.join(_TMP, "backups"), "BACKUP_DIARIOS": "7", "BACKUP_SEMANALES": "4", "BACKUP_AUTOMATICO": "1",
    "SMTP_HOST": "", "SMTP_PORT": "587", "SMTP_SECURITY": "starttls", "SMTP_USER": "", "SMTP_PASSWORD": "", "SMTP_FROM": "",
}
os.environ.update(ENTORNO)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.app import ajustes, database  # noqa: E402
from backend.app.main import app  # noqa: E402

ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
DB_PATH = os.path.join(_TMP, "test.db")


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        with database.SessionLocal() as db:         # una instalación nueva nace con el registro cerrado
            ajustes.set(db, "registro_publico", True)
            db.commit()
        ajustes.invalidar_cache()
        yield c


def login(client, username, password):
    """Headers de autorización, o None si el login falla."""
    r = client.post("/login", data={"username": username, "password": password})
    if r.status_code != 200:
        return None
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def sin_fechas(d) -> str:
    """Para buscar un importe que no tiene que estar: los microsegundos de una fecha traen cualquier número."""
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "", str(d))


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin", ADMIN_PASSWORD)


@pytest.fixture
def make_user(client, admin):
    """Crea un usuario con nombre único y devuelve (headers, datos)."""
    def _make(rol="cliente", password="secret1"):
        name = f"{rol[:3]}_{uuid.uuid4().hex[:8]}"
        body = {"username": name, "nombre": name, "email": f"{name}@test.com",
                "password": password, "rol": rol}
        r = client.post("/register", headers=admin, json=body)
        assert r.status_code == 200, r.text
        return login(client, name, password), r.json()
    return _make


@pytest.fixture
def make_ticket(client):
    def _make(headers, serie="SN1"):
        r = client.post("/tickets/", headers=headers, json={
            "numero_serie": serie, "fecha_compra": "2026-01-01T00:00:00",
            "descripcion": "no enciende", "producto": "Notebook X"})
        assert r.status_code == 200, r.text
        return r.json()
    return _make


@pytest.fixture
def make_part(client, admin):
    def _make(stock=5, minimo=0, precio=40.0):
        codigo = f"R-{uuid.uuid4().hex[:6]}"
        r = client.post("/parts/", headers=admin, json={
            "nombre": f"Repuesto {codigo}", "codigo": codigo, "stock": stock, "proveedor": "Prov",
            "precio": precio, "stock_minimo": minimo})
        assert r.status_code == 201, r.text
        return r.json()
    return _make


@pytest.fixture
def upload(client):
    def _upload(headers, ticket_id, name="nota.txt", content=b"hola"):
        return client.post(f"/tickets/{ticket_id}/attachments", headers=headers,
                           files={"file": (name, content, "text/plain")})
    return _upload


@pytest.fixture(autouse=True)
def _limite_de_registros():
    """El límite de altas públicas por IP es en memoria: se reinicia en cada test."""
    from backend.app.routers import auth as auth_router
    auth_router.reiniciar_limites()
    yield


@pytest.fixture(autouse=True)
def _sin_internet(monkeypatch):
    """Los tests nunca salen a internet: la API del BCRA responde "sin conexión"
    salvo en los tests que la simulan (fixture `bcra` de test_cotizaciones)."""
    from backend.app.services import cotizaciones

    def _pedir(url):
        raise cotizaciones.ErrorCotizacion("sin conexión (tests)")
    monkeypatch.setattr(cotizaciones, "_pedir", _pedir)
    yield
