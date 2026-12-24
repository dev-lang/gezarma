"""Antes de actualizar la base queda una copia, para poder volver atrás."""
import sqlite3
from collections import namedtuple

import pytest
from alembic import command
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from backend.app import database
from backend.app.services import copia_previa
from test_migrations import ULTIMA, _cfg, _filas, _todo, _version


@pytest.fixture
def taller(tmp_path):
    """Una base en 0025 (le falta la última) con datos."""
    db = tmp_path / "rma_system.db"
    command.upgrade(_cfg(f"sqlite:///{db}"), "0025")
    _cargar(db, "RMA-1")
    return db


def _cargar(db, rma):
    c = sqlite3.connect(db)
    c.execute("insert into tickets (numero_rma, numero_serie, usuario_id, estado) values (?, 'S1', 1, 'Nuevo')", (rma,))
    c.commit()
    c.close()


def _abrir(db):
    eng = create_engine(f"sqlite:///{db}")
    try:
        return database.run_migrations(eng)
    finally:
        eng.dispose()


def _copias(db):
    return sorted((db.parent / "antes-de-actualizar").glob("*.db"))


@pytest.fixture
def rota():
    """La actualización falla mientras el interruptor está prendido."""
    estado = {"falla": True}

    def cortar(conn, cursor, sentencia, *_):
        if estado["falla"] and sentencia.startswith("ALTER TABLE presupuestos"):
            raise RuntimeError("migración rota")
    event.listen(Engine, "before_cursor_execute", cortar)
    yield estado
    event.remove(Engine, "before_cursor_execute", cortar)


def test_queda_una_copia_con_lo_de_antes(taller):
    antes, filas = _todo(taller), _filas(taller)
    assert _abrir(taller) == [] and _version(taller) == ULTIMA
    (copia,) = _copias(taller)
    assert _version(copia) == "0025" and _todo(copia) == antes and _filas(copia) == filas
    assert copia.name.startswith(f"base-0025-a-{ULTIMA}-")
    _abrir(taller)                                      # nada pendiente: ninguna nueva
    assert _copias(taller) == [copia] and not list(copia.parent.glob("*.en-curso"))


def test_una_base_nueva_no_se_copia(tmp_path):
    _abrir(tmp_path / "nueva.db")
    assert not (tmp_path / "antes-de-actualizar").exists()


def test_una_base_sin_historial_de_migraciones_se_copia_igual(taller):
    c = sqlite3.connect(taller)
    c.execute("drop table alembic_version")
    c.commit()
    c.close()
    # Se marca como 0002 y falla al volver a crear lo que ya está: importa que antes quedó la copia
    with pytest.raises(Exception):
        _abrir(taller)
    (copia,) = _copias(taller)
    assert "alembic_version" not in _filas(copia) and _filas(copia)["tickets"] == 1


def test_tres_arranques_fallidos_dejan_una_sola_copia(taller, rota, caplog):
    for _ in range(3):
        with pytest.raises(RuntimeError, match="migración rota"):
            _abrir(taller)
    (copia,) = _copias(taller)
    assert str(copia) in caplog.text and "adjuntos" in caplog.text
    rota["falla"] = False
    _abrir(taller)
    assert _copias(taller) == [copia] and _version(taller) == ULTIMA and not list(copia.parent.glob("*.en-curso"))


def test_si_se_trabajo_despues_de_fallar_la_copia_es_nueva(taller, rota):
    with pytest.raises(RuntimeError):
        _abrir(taller)
    (primera,) = _copias(taller)
    _cargar(taller, "RMA-2")            # con el programa anterior, que no conoce estas copias
    rota["falla"] = False
    _abrir(taller)
    copias = _copias(taller)
    assert primera in copias and len(copias) == 2
    assert {_filas(c)["tickets"] for c in copias} == {1, 2}


def test_volver_al_programa_anterior_cierra_la_copia_en_curso(taller, rota, monkeypatch):
    with pytest.raises(RuntimeError):
        _abrir(taller)
    assert list(taller.parent.glob("antes-de-actualizar/*.en-curso"))
    copia_previa.cerrar(taller)         # lo que hace un arranque sin nada pendiente
    rota["falla"] = False
    _abrir(taller)
    assert len(_copias(taller)) == 2


def test_un_corte_de_luz_no_deja_reutilizar_la_copia(taller, rota, monkeypatch):
    monkeypatch.setattr(copia_previa, "fallo", lambda *a: None)     # no llegó a anotar tamaño y fecha
    for n in (1, 2, 3):
        with pytest.raises(RuntimeError, match="migración rota"):
            _abrir(taller)
        assert len(_copias(taller)) == n
    with pytest.raises(copia_previa.NoSeActualiza, match="antes-de-actualizar"):   # ya hay tres en curso
        _abrir(taller)
    assert len(_copias(taller)) == 3 and _version(taller) == "0025"


def test_quedan_las_tres_ultimas(taller):
    carpeta = taller.parent / "antes-de-actualizar"
    carpeta.mkdir()
    for d in range(1, 6):
        (carpeta / f"base-0020-a-0021-2026010{d}-100000.db").write_bytes(b"x")
    _abrir(taller)
    nombres = [c.name for c in _copias(taller)]
    assert nombres[:2] == ["base-0020-a-0021-20260104-100000.db", "base-0020-a-0021-20260105-100000.db"] and len(nombres) == 3


def test_sin_espacio_no_se_actualiza(taller, monkeypatch):
    uso = namedtuple("uso", "total used free")
    monkeypatch.setattr(copia_previa.shutil, "disk_usage", lambda _: uso(10, 10, 1024))
    antes = _todo(taller)
    with pytest.raises(copia_previa.NoSeActualiza, match="espacio"):
        _abrir(taller)
    assert _todo(taller) == antes and _copias(taller) == []


def test_una_base_mas_nueva_que_el_programa_no_se_toca(taller):
    c = sqlite3.connect(taller)
    c.execute("update alembic_version set version_num = '9999'")
    c.commit()
    c.close()
    antes = _todo(taller)
    with pytest.raises(copia_previa.NoSeActualiza, match="versión más nueva de GEZARMA"):
        _abrir(taller)
    assert _todo(taller) == antes and not (taller.parent / "antes-de-actualizar").exists()


def test_no_viaja_en_la_copia_diaria(tmp_path, monkeypatch):
    from backend.app import config
    from backend.app.services import backups
    (tmp_path / "antes-de-actualizar").mkdir()
    (tmp_path / "antes-de-actualizar" / "base-0025-a-0026-20260101-100000.db").write_bytes(b"lleva la clave SMTP")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    assert backups._adjuntos(tmp_path / "rma_system.db") == []
