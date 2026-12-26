"""Copias de seguridad: contenido del zip, permisos, rotación y tarea diaria."""
import io
import shutil
import sqlite3
import warnings
import zipfile
from collections import namedtuple
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.app import ajustes, config, database
from backend.app.services import backups


@pytest.fixture(autouse=True)
def carpeta(tmp_path, monkeypatch):
    """Cada test con su propia carpeta de copias."""
    destino = tmp_path / "backups"
    monkeypatch.setattr(config, "BACKUP_DIR", destino)
    backups._aviso.clear()
    return destino


def _simular(carpeta, fecha, motivo=backups.AUTOMATICO):
    carpeta.mkdir(exist_ok=True)
    ruta = carpeta / fecha.strftime(backups._FORMATO)
    with zipfile.ZipFile(ruta, "w") as z:
        z.comment = motivo.encode()
    return ruta.name


def _reloj(monkeypatch, fecha):
    monkeypatch.setattr(backups, "now_local", lambda: fecha)


def _tarea():
    with database.SessionLocal() as db:
        return backups.tarea_diaria(db)


def _abrir_base(z, tmp_path):
    nombre = Path(database.engine.url.database).name
    z.extract(nombre, tmp_path)
    return sqlite3.connect(tmp_path / nombre)


def test_crear_descargar_y_borrar(client, admin, make_user, make_ticket, upload, carpeta, tmp_path):
    cli, _ = make_user()
    t = make_ticket(cli)
    assert upload(cli, t["id"], name="foto.png", content=b"contenido-adjunto").status_code == 200

    r = client.post("/backups", headers=admin)
    assert r.status_code == 200, r.text
    copia = r.json()
    assert set(copia) == {"nombre", "fecha", "bytes", "motivo", "faltan", "segunda"} and copia["motivo"] == "manual"
    assert abs(datetime.fromisoformat(copia["fecha"].replace("Z", "+00:00")).timestamp()
               - datetime.now().timestamp()) < 60
    lista = client.get("/backups", headers=admin).json()
    assert lista.pop("segunda")["carpeta"] == ""         # tests/test_segunda_copia.py
    assert lista == {"backups": [{k: v for k, v in copia.items() if k not in ("faltan", "segunda")}], "carpeta": str(carpeta),
                     "automatico": False, "fallo": None, "faltan": copia["faltan"]}      # tareas apagadas en los tests
    assert not list(carpeta.glob(".tmp-*"))

    d = client.get(f"/backups/{copia['nombre']}/descargar", headers={**admin, "Accept-Encoding": "gzip"})
    assert d.status_code == 200 and d.headers["content-type"] == "application/zip"
    assert "content-encoding" not in d.headers and copia["nombre"] in d.headers["content-disposition"]
    assert len(d.content) == copia["bytes"]
    with zipfile.ZipFile(io.BytesIO(d.content)) as z:
        assert z.testzip() is None
        adjuntos = [n for n in z.namelist() if n.startswith(f"uploads/ticket_{t['id']}/")]
        assert len(adjuntos) == 1 and z.read(adjuntos[0]) == b"contenido-adjunto"
        con = _abrir_base(z, tmp_path)
        leeme = z.read("LEEME.txt").decode()
    try:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert con.execute("SELECT id FROM tickets WHERE numero_rma = ?", (t["numero_rma"],)).fetchone() == (t["id"],)
        version = con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    finally:
        con.close()
    assert version in leeme and "iniciar sesión" in leeme and "SMTP" in leeme

    assert client.delete(f"/backups/{copia['nombre']}", headers=admin).status_code == 204
    assert client.get("/backups", headers=admin).json()["backups"] == []
    assert client.delete(f"/backups/{copia['nombre']}", headers=admin).status_code == 404


def test_no_incluye_secretos(client, admin, carpeta, tmp_path, monkeypatch):
    """Ni con los adjuntos en la misma carpeta que la clave, la base y las copias."""
    datos = tmp_path / "datos"
    (datos / "marca").mkdir(parents=True)
    (datos / "marca" / "logo.png").write_bytes(b"logo")
    (datos / "secret_key").write_text("CLAVE-DEL-SISTEMA")
    (datos / "otra_clave").write_text("CLAVE-DEL-SISTEMA")
    (datos / ".env").write_text("SMTP_PASSWORD=x")
    try:
        (datos / "enlace.txt").symlink_to(datos / "secret_key")
    except OSError:              # Windows sin permiso para crearlos: el resto se prueba igual
        warnings.warn("no se pudo crear un enlace simbólico: esa parte quedó sin probar")
    (datos / "backups").mkdir()
    (datos / "backups" / "gezarma-20200101-000000.zip").write_bytes(b"vieja")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(datos))
    monkeypatch.setattr(config, "BACKUP_DIR", datos / "backups")
    monkeypatch.setattr(config, "SECRET_KEY_ARCHIVO", datos / "otra_clave")
    assert client.put("/config/ajustes", headers=admin, json={"smtp_password": "clave-smtp"}).status_code == 200
    try:
        with sqlite3.connect(database.engine.url.database) as viva:
            cifrada = viva.execute("SELECT valor FROM config_sistema WHERE clave = 'smtp_password'").fetchone()[0]
        viva.close()
        assert cifrada
        copia = backups.crear()
        with zipfile.ZipFile(backups.ruta(copia["nombre"])) as z:
            base = Path(database.engine.url.database).name
            assert set(z.namelist()) == {"LEEME.txt", base, "uploads/marca/logo.png"}
            assert cifrada.encode() not in z.read(base)
        # La base en uso no se toca
        db = database.SessionLocal()
        try:
            assert ajustes.get(db, "smtp_password") == "clave-smtp"
        finally:
            db.close()
    finally:
        client.put("/config/ajustes", headers=admin, json={"smtp_password": ""})


def test_solo_administradores(client, make_user, carpeta):
    nombre = _simular(carpeta, datetime(2026, 1, 5, 3, 0))
    pedidos = [("GET", "/backups"), ("POST", "/backups"), ("GET", f"/backups/{nombre}/descargar"),
               ("DELETE", f"/backups/{nombre}")]
    for rol in ("tecnico", "cliente"):
        h, _ = make_user(rol)
        assert [client.request(m, u, headers=h).status_code for m, u in pedidos] == [403] * 4
    assert [client.request(m, u).status_code for m, u in pedidos] == [401] * 4
    assert [p.name for p in carpeta.glob("*.zip")] == [nombre]


@pytest.mark.parametrize("nombre", ["..%2F..%2Ftest.db", "%2e%2e%2ftest.db", "..%5Ctest.db", "test.db", "secret_key",
                                    "gezarma-20260105-030000.zip%0A", "gezarma-20260105-030000.zip.bak",
                                    "gezarma-20260105-030001.zip"])
def test_nombres_invalidos(client, admin, carpeta, nombre):
    _simular(carpeta, datetime(2026, 1, 5, 3, 0))
    (carpeta.parent / "test.db").write_text("no se toca")
    assert client.get(f"/backups/{nombre}/descargar", headers=admin).status_code in (400, 404)
    assert client.delete(f"/backups/{nombre}", headers=admin).status_code in (400, 404, 405)
    assert (carpeta.parent / "test.db").exists() and len(backups.listar()) == 1


def test_sin_espacio_en_disco(client, admin, carpeta, monkeypatch):
    uso = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: uso(10**9, 10**9 - 5 * 1024 * 1024, 5 * 1024 * 1024))
    r = client.post("/backups", headers=admin)
    assert r.status_code == 507
    assert "No hay espacio en disco" in r.json()["detail"] and "quedan 5 MB libres" in r.json()["detail"]
    assert backups.listar() == [] and not list(carpeta.glob(".tmp-*"))
    assert _tarea() == 0        # la automática avisa en el log y no rompe la vuelta


def test_un_error_a_mitad_no_deja_restos(client, admin, carpeta, monkeypatch):
    def _falla(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(backups, "_copiar_base", _falla)
    r = client.post("/backups", headers=admin)
    assert r.status_code == 500 and "No se pudo hacer la copia de seguridad" in r.json()["detail"]
    assert backups.listar() == [] and not list(carpeta.glob(".tmp-*"))
    monkeypatch.undo()
    assert not backups._en_curso.locked()


def test_una_copia_a_la_vez(client, admin):
    with backups._en_curso:
        assert client.post("/backups", headers=admin).status_code == 409


def test_sin_sqlite_avisa(client, admin, monkeypatch):
    monkeypatch.setattr(backups, "es_sqlite", lambda: False)
    r = client.post("/backups", headers=admin)
    assert r.status_code == 400 and r.json()["detail"] == "Los backups automáticos solo funcionan con SQLite"
    assert client.get("/backups", headers=admin).json()["automatico"] is False


def test_rotacion(carpeta, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_DIARIOS", 7)
    monkeypatch.setattr(config, "BACKUP_SEMANALES", 4)
    hoy = datetime(2026, 12, 16, 3, 0)      # miércoles
    for i in range(60):
        _simular(carpeta, hoy - timedelta(days=i))
    _simular(carpeta, hoy - timedelta(hours=2))                       # otra del mismo día: queda la última
    vieja = _simular(carpeta, datetime(2025, 1, 1), backups.MANUAL)   # las manuales no se tocan
    (carpeta / "gezarma-20261399-000000.zip").write_text("no es una fecha")
    (carpeta / "otra cosa.zip").write_text("ajena")
    assert len(backups.rotar()) == 60 + 1 - 9
    esperadas = [hoy - timedelta(days=i) for i in range(7)]           # 16 al 10 de diciembre
    esperadas += [datetime(2026, 12, 6, 3, 0), datetime(2026, 11, 29, 3, 0)]   # domingos (las otras 2 semanas ya están)
    assert [b["nombre"] for b in backups.listar()] == [f.strftime(backups._FORMATO) for f in esperadas] + [vieja]
    assert (carpeta / "otra cosa.zip").exists() and (carpeta / "gezarma-20261399-000000.zip").exists()
    assert backups.rotar() == []


def test_tarea_diaria_una_por_dia(client, carpeta, monkeypatch):
    _reloj(monkeypatch, datetime(2026, 12, 16, 0, 5))
    _simular(carpeta, datetime(2026, 12, 16, 0, 1), backups.MANUAL)   # una manual no reemplaza a la del día
    assert _tarea() == 1
    assert _tarea() == 0
    _reloj(monkeypatch, datetime(2026, 12, 17, 0, 5))
    assert _tarea() == 1
    assert [b["motivo"] for b in backups.listar()] == ["automatico", "automatico", "manual"]
    _reloj(monkeypatch, datetime(2026, 12, 18, 0, 5))
    monkeypatch.setattr(config, "BACKUP_AUTOMATICO", False)
    assert _tarea() == 0


def test_dos_copias_en_el_mismo_segundo(client, monkeypatch):
    _reloj(monkeypatch, datetime(2026, 12, 16, 10, 0, 59))
    assert backups.crear()["nombre"] == "gezarma-20261216-100059.zip"
    assert backups.crear()["nombre"] == "gezarma-20261216-100100.zip"
