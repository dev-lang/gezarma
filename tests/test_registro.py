"""El registro en archivo (registros/gezarma.log): queda lo que falló, sin datos de clientes."""
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from backend.app import config, database, models
from backend.app.services import registro

RAIZ = Path(__file__).resolve().parents[1]
log = logging.getLogger("uvicorn.error")


@pytest.fixture
def archivo(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REGISTROS_DIR", tmp_path / "registros")
    nivel = log.level
    log.setLevel(logging.INFO)
    antes = registro._handler
    registro._handler = None
    registro.iniciar()
    yield tmp_path / "registros" / "gezarma.log"
    registro.cerrar()
    registro._handler = antes
    log.setLevel(nivel)


def test_queda_escrito_despues_de_cerrar_y_abrir(archivo):
    log.error("se rompió algo ayer")
    registro.cerrar()
    registro.iniciar()
    log.info("arranque de hoy")
    texto = archivo.read_text(encoding="utf-8")
    assert "ERROR se rompió algo ayer" in texto and "arranque de hoy" in texto


def test_no_guarda_los_pedidos_que_llevan_rma_y_serie(archivo, client):
    client.get("/public/seguimiento", params={"rma": "RMA-SECRETO", "serie": "SERIE-SECRETA"})
    logging.getLogger("uvicorn.access").error("GET /public/seguimiento?rma=RMA-SECRETO")
    assert "SECRET" not in archivo.read_text(encoding="utf-8")


def test_un_error_de_la_base_no_deja_datos(archivo, client, make_user):
    _, u = make_user()
    with database.SessionLocal() as db:
        db.add(models.Usuario(username=u["username"], nombre="Juana Secreta", email="juana.secreta@mail.com",
                              telefono="1155550199", rol="cliente"))
        try:
            db.commit()
            pytest.fail("tenía que chocar")
        except IntegrityError:
            log.exception("Error guardando")
    texto = archivo.read_text(encoding="utf-8")
    assert "IntegrityError" in texto and "test_registro.py" in texto
    for dato in ("juana.secreta", "Juana Secreta", "1155550199"):
        assert dato not in texto


def test_una_respuesta_mal_formada_dice_el_campo_y_no_el_valor(archivo):
    from fastapi.exceptions import ResponseValidationError
    from pydantic import BaseModel, ValidationError

    class M(BaseModel):
        telefono: int
    quien = "Juana Secreta"
    try:
        M(telefono=quien)
    except ValidationError as e:
        log.exception("pydantic")
        try:
            raise ResponseValidationError(e.errors(), body={"nombre": quien}) from e
        except ResponseValidationError:
            log.exception("fastapi")
    texto = archivo.read_text(encoding="utf-8")
    assert quien not in texto
    assert "telefono" in texto and "int_parsing" in texto


def test_si_no_se_puede_escribir_la_app_arranca_igual(tmp_path, monkeypatch, caplog):
    (tmp_path / "ocupado").write_text("es un archivo, no una carpeta")
    monkeypatch.setattr(config, "REGISTROS_DIR", tmp_path / "ocupado" / "registros")
    antes, registro._handler = registro._handler, None
    try:
        with caplog.at_level(logging.WARNING, "uvicorn.error"):
            assert registro.iniciar() is False
        assert "No se pudo abrir el registro" in caplog.text
    finally:
        registro._handler = antes


def test_no_viaja_en_la_copia_de_seguridad(tmp_path, monkeypatch):
    from backend.app.services import backups
    (tmp_path / "registros").mkdir()
    (tmp_path / "registros" / "gezarma.log").write_text("x")
    (tmp_path / "foto.png").write_bytes(b"x")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(config, "REGISTROS_DIR", tmp_path / "registros")
    assert [adentro for _, adentro in backups._adjuntos(tmp_path / "base.db")] == ["uploads/foto.png"]


def _servidor(tmp_path, codigo="", segundos=25):
    """Arranca la app de verdad (con uvicorn) en una carpeta propia y devuelve el registro."""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'b.db'}", "UPLOAD_DIR": str(tmp_path / "up"),
           "TAREAS_PERIODICAS": "0", "SECRET_KEY": "x" * 40, "BACKUP_DIR": ""}
    programa = ("import threading, uvicorn, backend.app.main as m\n" + codigo +
                "\ns = uvicorn.Server(uvicorn.Config(m.app, port=0))\n"
                "threading.Timer(4, lambda: setattr(s, 'should_exit', True)).start()\ns.run()\n")
    subprocess.run([sys.executable, "-c", programa], cwd=RAIZ, env=env, capture_output=True, timeout=segundos)
    return (tmp_path / "registros" / "gezarma.log").read_text(encoding="utf-8")


def test_al_arrancar_anota_con_que_se_esta_corriendo(tmp_path):
    texto = _servidor(tmp_path)
    assert "Arranca GEZARMA" in texto and f"Python {sys.version_info.major}.{sys.version_info.minor}" in texto
    assert "base: nueva" in texto and "libres" in texto and "última copia: ninguna" in texto


def test_una_actualizacion_que_falla_queda_escrita(tmp_path):
    texto = _servidor(tmp_path, "def mal(*a, **k): raise RuntimeError('migración rota a propósito')\nm.run_migrations = mal\n")
    assert "migración rota a propósito" in texto
