"""Migraciones: base nueva, base creada antes de Alembic, y coherencia con los modelos."""
import logging
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine

from backend.app.config import ROOT_DIR
from backend.app.database import run_migrations


DATOS = Path(__file__).parent / "datos" / "base_0026.sql"
ULTIMA = ScriptDirectory.from_config(Config(str(ROOT_DIR / "alembic.ini"))).get_current_head()   # la del programa


def _cfg(url):
    cfg = Config(str(ROOT_DIR / "alembic.ini"))
    cfg.attributes["configure_logger"] = False
    cfg.attributes["url"] = url
    return cfg


def _version(path):
    return sqlite3.connect(path).execute("select version_num from alembic_version").fetchone()[0]


def test_base_nueva_queda_igual_a_los_modelos(tmp_path):
    db = tmp_path / "nueva.db"
    eng = create_engine(f"sqlite:///{db}")
    assert run_migrations(eng) == []          # sin diferencias con models.py
    assert _version(db) == ULTIMA


def test_base_previa_a_alembic_se_marca_y_migra_sin_perder_datos(tmp_path):
    db = tmp_path / "vieja.db"
    url = f"sqlite:///{db}"
    # Simula una base creada por el código original: esquema 0001 sin tabla alembic_version
    command.upgrade(_cfg(url), "0001")
    con = sqlite3.connect(db)
    con.execute("drop table alembic_version")
    con.execute("insert into usuarios (username, password_hash, nombre, email, rol, activo, "
                "temp_password_plain) values ('viejo', 'h', 'V', 'v@x', 'cliente', 1, 'Clave123')")
    con.commit(); con.close()

    eng = create_engine(url)
    assert run_migrations(eng) == []
    assert _version(db) == ULTIMA
    cols = {c["name"] for c in inspect(eng).get_columns("usuarios")}
    assert "temp_password_plain" not in cols   # la clave en texto plano desaparece
    assert sqlite3.connect(db).execute("select username from usuarios").fetchall() == [("viejo",)]


def test_base_intermedia_sin_la_columna_se_marca_en_0002(tmp_path):
    db = tmp_path / "intermedia.db"
    url = f"sqlite:///{db}"
    # Simula una base creada antes de Alembic pero sin temp_password_plain: esquema 0002
    command.upgrade(_cfg(url), "0002")
    sqlite3.connect(db).execute("drop table alembic_version").connection.commit()
    assert run_migrations(create_engine(url)) == []
    assert _version(db) == ULTIMA


def test_downgrade_y_upgrade(tmp_path):
    url = f"sqlite:///{tmp_path / 'ida_vuelta.db'}"
    cfg = _cfg(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    assert run_migrations(create_engine(url)) == []


def test_0018_un_taller_con_tickets_no_ve_el_asistente(tmp_path):
    con_tickets, vacia = tmp_path / "con.db", tmp_path / "vacia.db"
    for db, hay in ((con_tickets, True), (vacia, False)):
        url = f"sqlite:///{db}"
        command.upgrade(_cfg(url), "0017")
        if hay:
            c = sqlite3.connect(db)
            c.execute("insert into usuarios (username, nombre, rol, activo, token_version) values ('u', 'U', 'cliente', 1, 0)")
            c.execute("insert into tickets (numero_rma, numero_serie, usuario_id, estado) values ('RMA-1', 'S1', 1, 'Nuevo')")
            c.commit(); c.close()
        command.upgrade(_cfg(url), "0018")
    q = "select valor from config_sistema where clave = 'setup_terminado'"
    assert sqlite3.connect(con_tickets).execute(q).fetchone() == ("1",)
    assert sqlite3.connect(vacia).execute(q).fetchone() is None
    assert sqlite3.connect(con_tickets).execute("select demo from tickets").fetchone() == (0,)


# ── Actualizar con datos, y que se corte en el medio ─────────────────────────
def _con_datos(ruta):
    """Una base 0026 con una fila por tabla."""
    c = sqlite3.connect(ruta)
    c.executescript(DATOS.read_text(encoding="utf-8"))
    c.close()
    return f"sqlite:///{ruta}"


def _filas(ruta) -> dict:
    c = sqlite3.connect(ruta)
    try:
        tablas = [t for (t,) in c.execute("select name from sqlite_master where type = 'table' and name not like 'sqlite_%'")]
        return {t: c.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tablas}
    finally:
        c.close()


def _perdidas(antes, despues) -> list:
    return sorted(t for t, n in antes.items() if despues.get(t, 0) < n)


def _todo(ruta) -> list:
    c = sqlite3.connect(ruta)
    try:
        return list(c.iterdump())
    finally:
        c.close()


def test_actualizar_una_base_con_datos_no_pierde_filas(tmp_path):
    db = tmp_path / "taller.db"
    url = _con_datos(db)
    antes = _filas(db)
    assert all(n == 1 for n in antes.values()) and {"presupuesto_versiones", "stock_diario", "firmas"} <= set(antes)
    assert run_migrations(create_engine(url)) == []
    assert _version(db) == ULTIMA and _perdidas(antes, _filas(db)) == []
    assert sqlite3.connect(db).execute("pragma foreign_key_check").fetchall() == []


def test_el_control_detecta_una_migracion_que_pierde_filas(tmp_path):
    db = tmp_path / "taller.db"
    cfg = _cfg(_con_datos(db))
    antes = _filas(db)
    otras = tmp_path / "versiones"
    otras.mkdir()
    (otras / "9999_mala.py").write_text(
        f'from alembic import op\nrevision = "9999"\ndown_revision = "{ULTIMA}"\n'
        'def upgrade():\n    op.execute("DELETE FROM firmas")\n    op.create_table("nueva")\ndef downgrade(): pass\n'
        .replace('op.create_table("nueva")', 'op.execute("CREATE TABLE nueva (id INTEGER)")'))
    cfg.set_main_option("path_separator", "newline")
    cfg.set_main_option("version_locations", f"{ROOT_DIR / 'backend' / 'migrations' / 'versions'}\n{otras}")
    command.upgrade(cfg, "9999")
    assert _perdidas(antes, _filas(db)) == ["firmas"]


@pytest.mark.parametrize("desde, corte", [
    ("0016", "CREATE TABLE envios_externos"),        # la 0017 al medio: ya creó «ubicaciones»
    ("0016", "DROP TABLE tickets"),                  # adentro de un batch_alter_table: la tabla vieja está por irse
    ("0025", "ALTER TABLE presupuestos ADD COLUMN recordatorio_ultimo"),
])
def test_una_actualizacion_cortada_deja_la_base_como_estaba(tmp_path, desde, corte):
    db = tmp_path / "taller.db"
    url = f"sqlite:///{db}"
    command.upgrade(_cfg(url), desde)
    c = sqlite3.connect(db)
    c.execute("insert into usuarios (username, nombre, rol, activo, token_version) values ('u', 'U', 'cliente', 1, 0)")
    c.execute("insert into tickets (numero_rma, numero_serie, usuario_id, estado) values ('RMA-1', 'S1', 1, 'Nuevo')")
    c.commit()
    c.close()
    antes = _todo(db)

    cortes = []

    def cortar(conn, cursor, sentencia, *_):
        if sentencia.strip().startswith(corte) and not cortes:
            cortes.append(sentencia)
            raise RuntimeError("se cortó")
    event.listen(Engine, "before_cursor_execute", cortar)
    try:
        with pytest.raises(RuntimeError):
            run_migrations(create_engine(url))
    finally:
        event.remove(Engine, "before_cursor_execute", cortar)
    assert _todo(db) == antes
    assert run_migrations(create_engine(url)) == []          # el reintento llega al final
    assert _version(db) == ULTIMA
    assert sqlite3.connect(db).execute("select numero_rma from tickets").fetchall() == [("RMA-1",)]


def test_una_referencia_rota_avisa_y_no_frena_el_arranque(tmp_path, caplog):
    db = tmp_path / "taller.db"
    url = f"sqlite:///{db}"
    command.upgrade(_cfg(url), "0025")
    c = sqlite3.connect(db)
    c.execute("insert into tickets (numero_rma, numero_serie, usuario_id, estado) values ('RMA-1', 'S1', 77, 'Nuevo')")
    c.commit()
    c.close()
    with caplog.at_level(logging.WARNING, "uvicorn.error"):
        run_migrations(create_engine(url))
    assert _version(db) == ULTIMA and "tickets" in caplog.text and "referencia" in caplog.text
