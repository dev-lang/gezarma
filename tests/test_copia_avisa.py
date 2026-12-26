"""Saber que no hay copia: el aviso en la campana, la base dañada y los adjuntos que faltan."""
import re
import shutil
import sqlite3
import zipfile
from collections import namedtuple
from datetime import datetime, timedelta

import pytest
from sqlalchemy.exc import DatabaseError

from backend.app import ajustes, config, database, idiomas, models
from backend.app.services import avisos, backups
from test_backups import _reloj, _simular, carpeta  # noqa: F401  (fixture)

SIN_COPIA, DANADA, FALTAN = ("No se están haciendo las copias de seguridad", "La base de datos está dañada",
                             "Faltan adjuntos en la copia de seguridad")


@pytest.fixture
def campana(client):
    """[(título, mensaje)] de lo que le llegó al administrador desde que empezó el test."""
    with database.SessionLocal() as db:
        desde = max((n for (n,) in db.query(models.Notificacion.id)), default=0)
        yo = db.query(models.Usuario.id).filter_by(username="admin").scalar()
        ajustes.set(db, "copias_estado", "")
        db.commit()

    def _leer():
        with database.SessionLocal() as db:
            return [(n.titulo, n.mensaje) for n in db.query(models.Notificacion).filter(
                models.Notificacion.id > desde, models.Notificacion.usuario_id == yo).order_by(models.Notificacion.id)]
    yield _leer
    with database.SessionLocal() as db:
        db.query(models.Notificacion).filter(models.Notificacion.id > desde).delete()
        ajustes.set(db, "copias_estado", "")
        db.commit()


@pytest.fixture
def vuelta(monkeypatch):
    """Una vuelta de la tarea periódica ese día a esa hora, como si GEZARMA recién se abriera."""
    def _vuelta(dia, hora=9):
        _reloj(monkeypatch, datetime(2026, 12, dia, hora, 0))
        backups._aviso.clear()
        ajustes.invalidar_cache()
        with database.SessionLocal() as db:
            return backups.tarea_diaria(db)
    return _vuelta


@pytest.fixture
def disco(monkeypatch):
    """disco(False): no queda lugar para la copia."""
    uso, real = namedtuple("usage", "total used free"), shutil.disk_usage

    def _disco(hay_lugar):
        monkeypatch.setattr(shutil, "disk_usage", real if hay_lugar else lambda _: uso(10**9, 10**9, 0))
    return _disco


def test_un_solo_aviso_a_los_tres_dias(client, admin, campana, vuelta, disco):
    assert vuelta(16) == 1
    disco(False)
    assert [vuelta(17), vuelta(18)] == [0, 0] and campana() == []
    fallo = client.get("/backups", headers=admin).json()["fallo"]      # en la pantalla se ve desde la primera
    assert "No hay espacio en disco" in fallo["motivo"] and fallo["fecha"].startswith("2026-12-18T12:00")
    vuelta(19)
    (titulo, mensaje), = campana()
    assert titulo == SIN_COPIA and "16/12/2026" in mensaje and "No hay espacio en disco" in mensaje
    for dia in (19, 20, 24):                    # cada vuelta es también un reinicio
        vuelta(dia)
    assert len(campana()) == 1

    disco(True)                                 # se arregló: el próximo problema vuelve a avisar
    assert vuelta(24, 10) == 1 and client.get("/backups", headers=admin).json()["fallo"] is None
    disco(False)
    vuelta(26)
    assert len(campana()) == 1
    vuelta(27)
    assert [t for t, _ in campana()] == [SIN_COPIA] * 2


def test_si_nunca_hubo_una_copia_avisa_enseguida(campana, vuelta, disco):
    disco(False)
    vuelta(16)
    (titulo, mensaje), = campana()
    assert titulo == SIN_COPIA and "Todavía no se pudo hacer ninguna" in mensaje


def test_la_pc_apagada_diez_dias_no_avisa(campana, vuelta):
    assert vuelta(10) == 1 and vuelta(20) == 1 and campana() == []


def test_apagadas_a_proposito_no_avisa(campana, vuelta, disco, monkeypatch):
    disco(False)
    monkeypatch.setattr(config, "BACKUP_AUTOMATICO", False)
    assert vuelta(16) == 0 and campana() == []
    monkeypatch.setattr(config, "BACKUP_AUTOMATICO", True)
    monkeypatch.setattr(backups, "es_sqlite", lambda: False)
    assert vuelta(17) == 0 and campana() == []


def test_mientras_alguien_hace_una_a_mano_no_es_una_falla(client, admin, campana, vuelta):
    vuelta(1)
    with backups._en_curso:
        assert vuelta(20) == 0
    assert campana() == [] and client.get("/backups", headers=admin).json()["fallo"] is None


def test_un_disco_desenchufado_un_dia_no_avisa(carpeta, campana, vuelta, monkeypatch, tmp_path):  # noqa: F811
    """Sin el disco la lista está vacía, pero la copia de ayer se hizo."""
    assert vuelta(16) == 1
    (tmp_path / "no-es-carpeta").write_text("")
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "no-es-carpeta" / "copias")
    vuelta(17)
    assert campana() == []
    vuelta(19)
    assert [t for t, _ in campana()] == [SIN_COPIA] and "16/12/2026" in campana()[0][1]


def _romper(tmp_path, monkeypatch, como):
    """La base que se copia pasa a ser una rota (la de los tests no se toca)."""
    rota = tmp_path / "rota.db"
    if como == "no es una base":
        rota.write_bytes(b"esto no es SQLite" * 1000)
    else:
        with sqlite3.connect(database.engine.url.database) as viva, sqlite3.connect(rota) as c:
            viva.backup(c)
        viva.close()
        pagina, = c.execute("SELECT rootpage FROM sqlite_master WHERE name = 'usuarios'").fetchone()
        tamano, = c.execute("PRAGMA page_size").fetchone()
        c.close()
        with open(rota, "r+b") as f:
            f.seek((pagina - 1) * tamano)
            f.write(b"\xff" * tamano)
    monkeypatch.setattr(backups, "_base", lambda: rota)


@pytest.mark.parametrize("como", ["una página rota", "no es una base"])
def test_base_danada(client, admin, carpeta, campana, vuelta, monkeypatch, tmp_path, como):  # noqa: F811
    viejas = {_simular(carpeta, datetime(2026, 12, 15, 9) - timedelta(days=i)) for i in range(20)}
    _romper(tmp_path, monkeypatch, como)
    assert vuelta(16) == 0
    (titulo, mensaje), = campana()              # a la primera, aunque la última copia sea de ayer
    assert titulo == DANADA and "15/12/2026" in mensaje and "no se borran" in mensaje
    assert {p.name for p in carpeta.glob("*.zip")} == viejas and not list(carpeta.glob(".tmp-*"))
    vuelta(16, 10), vuelta(20)
    assert len(campana()) == 1
    r = client.post("/backups", headers=admin)
    assert r.status_code == 500 and "está dañada" in r.json()["detail"]
    assert {p.name for p in carpeta.glob("*.zip")} == viejas


def test_se_dana_despues_de_avisar_que_no_habia_copia(campana, vuelta, disco, monkeypatch, tmp_path):
    disco(False)
    vuelta(16)
    disco(True)
    _romper(tmp_path, monkeypatch, "no es una base")
    vuelta(17), vuelta(18)
    assert [t for t, _ in campana()] == [SIN_COPIA, DANADA]


def test_si_no_se_puede_guardar_el_aviso_la_tarea_sigue(campana, vuelta, disco, monkeypatch, caplog):
    def _falla(*_, **__):
        raise DatabaseError("INSERT", {}, Exception("database disk image is malformed"))
    monkeypatch.setattr(avisos, "notificar", _falla)
    disco(False)
    assert vuelta(16) == 0
    assert "No hay espacio en disco" in caplog.text and "no se pudo avisar en la campana" in caplog.text


def _hacer(client, admin):
    r = client.post("/backups", headers=admin)
    assert r.status_code == 200, r.text
    ajustes.invalidar_cache()
    return r.json()


def test_adjuntos_que_faltan(client, admin, carpeta, campana, make_user, make_ticket, upload, tmp_path):  # noqa: F811
    from backend.app.routers.ticket_adjuntos import _adjunto_path
    cli, _ = make_user()
    t = make_ticket(cli)
    ids = [upload(cli, t["id"], name=f"foto{i}.png").json()["adjunto"]["id"] for i in range(2)]
    antes = _hacer(client, admin)["faltan"]     # otros tests pueden haber dejado alguno sin archivo
    avisados = len(campana())
    with database.SessionLocal() as db:
        archivo = _adjunto_path(db.get(models.Adjunto, ids[0]))
    shutil.move(archivo, tmp_path / "afuera.png")

    copia = _hacer(client, admin)               # no es una falla: la copia se hace igual
    assert copia["faltan"] == antes + 1
    d = client.get("/backups", headers=admin).json()
    assert d["faltan"] == antes + 1 and d["fallo"] is None and len(d["backups"]) == 2
    with zipfile.ZipFile(backups.ruta(copia["nombre"])) as z:
        leeme = z.read("LEEME.txt").decode()
        assert len([n for n in z.namelist() if n.startswith(f"uploads/ticket_{t['id']}/")]) == 1
    assert re.search(rf"Falta[n]? {antes + 1} adjunto", leeme) and t["numero_rma"] in leeme
    titulo, mensaje = campana()[-1]
    assert titulo == FALTAN and str(antes + 1) in mensaje and len(campana()) == avisados + 1
    _hacer(client, admin)                       # el mismo número: no se repite
    assert len(campana()) == avisados + 1

    shutil.move(tmp_path / "afuera.png", archivo)
    assert _hacer(client, admin)["faltan"] == antes
    assert client.get("/backups", headers=admin).json()["faltan"] == antes
    with zipfile.ZipFile(backups.ruta(_hacer(client, admin)["nombre"])) as z:
        assert t["numero_rma"] not in z.read("LEEME.txt").decode()


def test_un_adjunto_que_no_se_puede_leer_tambien_falta(client, admin, carpeta, campana, make_user, make_ticket,  # noqa: F811
                                                       upload, monkeypatch):
    cli, _ = make_user()
    t = make_ticket(cli)
    upload(cli, t["id"], name="foto.png")
    antes, real = _hacer(client, admin)["faltan"], zipfile.ZipFile.write

    def _bloqueado(z, ruta, adentro=None, **k):
        if f"ticket_{t['id']}/" in str(adentro):
            raise PermissionError(13, "lo tiene abierto otro programa")
        return real(z, ruta, adentro, **k)
    monkeypatch.setattr(zipfile.ZipFile, "write", _bloqueado)
    assert _hacer(client, admin)["faltan"] == antes + 1


def test_la_carpeta_de_adjuntos_vaciada(client, admin, carpeta, campana, make_user, make_ticket, upload,  # noqa: F811
                                        monkeypatch, tmp_path):
    cli, _ = make_user()
    upload(cli, make_ticket(cli)["id"])
    _hacer(client, admin)
    (tmp_path / "vacia").mkdir()
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path / "vacia"))
    with database.SessionLocal() as db:
        todos = db.query(models.Adjunto).count()
    assert _hacer(client, admin)["faltan"] == todos
    assert campana()[-1][0] == FALTAN and str(todos) in campana()[-1][1]


def test_borrar_la_ultima_copia_borra_lo_que_decia(client, admin, carpeta, campana, make_user, make_ticket,  # noqa: F811
                                                   upload, monkeypatch, tmp_path):
    cli, _ = make_user()
    upload(cli, make_ticket(cli)["id"])
    (tmp_path / "vacia").mkdir()
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path / "vacia"))
    copia = _hacer(client, admin)
    assert client.get("/backups", headers=admin).json()["faltan"] > 0
    client.delete(f"/backups/{copia['nombre']}", headers=admin)
    assert client.get("/backups", headers=admin).json()["faltan"] == 0


@pytest.mark.parametrize("idioma", ["en", "pt-BR"])
def test_los_avisos_se_leen_en_el_idioma_de_cada_uno(campana, vuelta, disco, monkeypatch, tmp_path, idioma):
    vuelta(1)
    disco(False)
    vuelta(16)
    disco(True)
    _romper(tmp_path, monkeypatch, "no es una base")
    vuelta(17)
    with database.SessionLocal() as db:
        backups.anotar(db, {"nombre": "x.zip", "faltan": 10**6, "motivo": backups.MANUAL})
        backups.anotar(db, {"nombre": "x.zip", "faltan": 0, "motivo": backups.MANUAL})
        backups.anotar(db, {"nombre": "x.zip", "faltan": 1, "motivo": backups.MANUAL})
    lista = campana()
    assert [t for t, _ in lista] == [SIN_COPIA, DANADA, FALTAN, FALTAN]
    for texto in (x for par in lista for x in par):
        assert not re.search(r"copia|dañada|adjunto|hacen falta", idiomas.tr(texto, idioma)), texto
