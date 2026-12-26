"""La segunda copia, en otro disco: qué carpetas acepta, que llegue sola y que avise si deja de llegar."""
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from backend.app import ajustes, config, database, idiomas
from backend.app.services import backups, segunda_copia
from test_backups import _reloj, _simular, carpeta  # noqa: F401  (fixture)
from test_copia_avisa import campana, vuelta  # noqa: F401  (fixtures)

pytestmark = pytest.mark.usefixtures("carpeta")
NO_LLEGA = "La segunda copia no está llegando"


@pytest.fixture(autouse=True)
def _limpia(client):
    def _de_cero():
        segunda_copia.esperar(5)
        segunda_copia._ultimo.clear()
        with database.SessionLocal() as db:
            ajustes.set(db, "copia_segunda_carpeta", "")
            ajustes.set(db, "copia_segunda_estado", "")
            db.commit()
        ajustes.invalidar_cache()
    _de_cero()
    yield
    _de_cero()


@pytest.fixture
def elegir(client, admin):
    def _elegir(ruta):
        r = client.put("/backups/segunda", headers=admin, json={"carpeta": str(ruta)})
        segunda_copia.esperar(5)
        ajustes.invalidar_cache()
        return r
    return _elegir


@pytest.fixture
def pendrive(tmp_path, elegir):
    p = tmp_path / "pendrive"
    p.mkdir()
    assert elegir(p).status_code == 200
    return p


@pytest.fixture
def ronda(vuelta, monkeypatch):  # noqa: F811
    """Una vuelta entera de ese día: la copia local y después la segunda. Termina cuando el envío terminó."""
    def _ronda(dia, hora=9, reinicia=False, esperar=5):
        if reinicia:
            segunda_copia._ultimo.clear()
        vuelta(dia, hora)
        monkeypatch.setattr(segunda_copia, "now_local", lambda: datetime(2026, 12, dia, hora, 0))
        with database.SessionLocal() as db:
            segunda_copia.revisar(db)
        segunda_copia.esperar(esperar)
        ajustes.invalidar_cache()
    return _ronda


def _zips(donde):
    return sorted(p.name for p in Path(donde).glob("*.zip"))


def _pantalla(client, admin):
    ajustes.invalidar_cache()
    return client.get("/backups", headers=admin).json()["segunda"]


# ── Elegir la carpeta ────────────────────────────────────────────────────────
def test_que_carpetas_no_acepta(client, admin, carpeta, elegir, tmp_path):  # noqa: F811
    local = client.post("/backups", headers=admin).json()["nombre"]
    (tmp_path / "archivo").write_text("")
    (carpeta / "adentro").mkdir()
    (tmp_path / "atajo").symlink_to(carpeta)
    adjuntos = Path(config.UPLOAD_DIR)
    malas = {"copias": "ruta completa", tmp_path / "no-existe": "No existe", tmp_path / "archivo": "No existe",
             carpeta: "ya se guardan las copias", carpeta / "adentro": "ya se guardan las copias",
             tmp_path / "atajo": "ya se guardan las copias", adjuntos: "adjuntos",
             config.ROOT_DIR / "frontend" / "js": "sin iniciar sesión"}
    for ruta, motivo in malas.items():
        r = elegir(ruta)
        assert r.status_code == 400 and motivo in r.json()["detail"], (ruta, r.text)
        assert not list(Path(tmp_path).rglob(segunda_copia.MARCA)) and not (config.ROOT_DIR / "frontend/js" / segunda_copia.MARCA).exists()
    assert not (tmp_path / "no-existe").exists() and _zips(carpeta) == [local]
    assert _pantalla(client, admin)["carpeta"] == ""


def test_no_se_puede_escribir(elegir, tmp_path, monkeypatch):
    (tmp_path / "solo-lectura").mkdir()
    real = Path.write_text

    def _falla(self, *a, **k):
        if self.name == segunda_copia.MARCA:
            raise PermissionError(13, "Permission denied")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "write_text", _falla)
    r = elegir(tmp_path / "solo-lectura")
    assert r.status_code == 400 and "No se puede escribir" in r.json()["detail"]


def test_al_elegirla_deja_la_marca_y_lleva_la_ultima(client, admin, elegir, tmp_path, carpeta):  # noqa: F811
    nombre = client.post("/backups", headers=admin).json()["nombre"]
    (tmp_path / "disco").mkdir()
    assert elegir(f'"{tmp_path / "disco"}"').status_code == 200        # como la pega Windows, con comillas
    assert "GEZARMA" in (tmp_path / "disco" / segunda_copia.MARCA).read_text(encoding="utf-8")
    assert (tmp_path / "disco" / nombre).read_bytes() == (carpeta / nombre).read_bytes()
    s = _pantalla(client, admin)
    assert s["carpeta"] == str(tmp_path / "disco") and s["copia"] == nombre and s["ultima"] and not s["fallo"]
    assert s["mismo_disco"] is True                                    # los tests corren en uno solo: avisa y deja
    assert elegir("").status_code == 200 and _pantalla(client, admin)["carpeta"] == ""
    client.post("/backups", headers=admin)
    segunda_copia.esperar(5)
    assert _zips(tmp_path / "disco") == [nombre]                       # apagada: no lleva más y no borra nada


def test_la_de_otra_instalacion_no(client, admin, pendrive, elegir, tmp_path):
    """Dos GEZARMA en la misma carpeta del NAS se borrarían las copias uno al otro."""
    (tmp_path / "ajena").mkdir()
    texto = (pendrive / segunda_copia.MARCA).read_text(encoding="utf-8")
    codigo = segunda_copia._codigo_de(texto)
    (tmp_path / "ajena" / segunda_copia.MARCA).write_text(texto.replace(codigo, "otro1234"), encoding="utf-8")
    r = elegir(tmp_path / "ajena")
    assert r.status_code == 400 and "otra instalación" in r.json()["detail"]
    assert _pantalla(client, admin)["carpeta"] == str(pendrive) and elegir(pendrive).status_code == 200


def test_solo_administradores(client, make_user, pendrive):
    for rol in ("tecnico", "cliente"):
        h, _ = make_user(rol)
        assert client.put("/backups/segunda", headers=h, json={"carpeta": ""}).status_code == 403
        assert client.get("/backups", headers=h).status_code == 403


def test_un_nas_colgado_no_deja_la_pantalla_esperando(elegir, tmp_path, monkeypatch):
    soltar = threading.Event()
    monkeypatch.setattr(segunda_copia, "_preparar", lambda *_: soltar.wait(20))
    monkeypatch.setattr(segunda_copia, "ESPERA_AL_GUARDAR", 0.3)
    antes = time.monotonic()
    r = elegir(tmp_path)
    soltar.set()
    assert r.status_code == 400 and "no responde" in r.json()["detail"] and time.monotonic() - antes < 5


# ── Llevarla ─────────────────────────────────────────────────────────────────
def test_crear_copia_ahora_dice_si_llego(client, admin, pendrive, monkeypatch):
    r = client.post("/backups", headers=admin).json()
    assert r["segunda"] == {"estado": "llego"} and _zips(pendrive) == [r["nombre"]]
    assert os.name == "nt" or (pendrive / r["nombre"]).stat().st_mode & 0o077 == 0      # como la local: solo la lee el dueño
    assert not list(pendrive.glob(".tmp-*"))
    (pendrive / segunda_copia.MARCA).unlink()
    r = client.post("/backups", headers=admin).json()
    assert r["segunda"]["estado"] == "fallo" and segunda_copia.MARCA in r["segunda"]["motivo"]
    assert len(_zips(pendrive)) == 1
    soltar = threading.Event()
    monkeypatch.setattr(segunda_copia, "_llevar", lambda *_: soltar.wait(20))
    monkeypatch.setattr(segunda_copia, "ESPERA_AL_CREAR", 0.2)
    assert client.post("/backups", headers=admin).json()["segunda"] == {"estado": "en_camino"}
    assert _pantalla(client, admin)["en_camino"] is True
    soltar.set()


def test_sin_segunda_no_dice_nada(client, admin):
    assert client.post("/backups", headers=admin).json()["segunda"] is None


def test_sin_el_disco_la_local_se_hace_y_al_volver_llega_la_ultima(client, admin, carpeta, pendrive, ronda):  # noqa: F811
    ronda(10)
    lejos = pendrive.with_name("guardado")
    pendrive.rename(lejos)                                             # se llevaron el pendrive
    ronda(11), ronda(12)
    assert len(_zips(carpeta)) == 3 and not pendrive.exists()          # no se creó nada en su lugar
    fallo = _pantalla(client, admin)["fallo"]
    assert "No está la carpeta" in fallo["motivo"] and fallo["fecha"].startswith("2026-12-12")
    pendrive.mkdir()                                                   # un NAS sin montar: la carpeta está, vacía
    ronda(12, 10)
    assert os.listdir(pendrive) == [] and segunda_copia.MARCA in _pantalla(client, admin)["fallo"]["motivo"]
    pendrive.rmdir()
    lejos.rename(pendrive)                                             # volvió
    ronda(12, 11)
    assert _zips(pendrive) == ["gezarma-20261210-090000.zip", "gezarma-20261212-090000.zip"]
    assert _pantalla(client, admin)["fallo"] is None
    ronda(12, 12)
    assert len(_zips(pendrive)) == 2                                   # nada nuevo, nada que llevar


def test_borrar_la_ultima_no_lleva_una_mas_vieja(carpeta, pendrive, ronda):  # noqa: F811
    _simular(carpeta, datetime(2026, 12, 5, 9))
    ronda(10)
    (pendrive / "gezarma-20261210-090000.zip").unlink()
    (carpeta / "gezarma-20261210-090000.zip").unlink()
    with database.SessionLocal() as db:
        segunda_copia.revisar(db)
    segunda_copia.esperar(5)
    assert _zips(pendrive) == []


def test_quedan_las_tres_ultimas_automaticas(pendrive, ronda):
    a_mano = _simular(pendrive, datetime(2026, 11, 1, 9), backups.MANUAL)
    (pendrive / "fotos.zip").write_text("ajeno")
    (pendrive / "gezarma-notas.zip").write_text("ajeno")
    for dia in (10, 11, 12, 13):
        ronda(dia)
    assert _zips(pendrive) == sorted(["fotos.zip", "gezarma-notas.zip", a_mano,
                                      *(f"gezarma-202612{d}-090000.zip" for d in (11, 12, 13))])


def test_si_backup_dir_pasa_a_ser_la_misma_no_se_toca_nada(client, admin, pendrive, ronda, monkeypatch):
    """La carpeta se eligió bien, y después alguien apuntó BACKUP_DIR ahí: rotar dejaría tres copias en total."""
    for dia in range(1, 9):
        _simular(pendrive, datetime(2026, 12, dia, 9))
    monkeypatch.setattr(config, "BACKUP_DIR", pendrive)
    monkeypatch.setattr(config, "BACKUP_DIARIOS", 30)
    ronda(10)
    assert len(_zips(pendrive)) == 9 and "ya se guardan las copias" in _pantalla(client, admin)["fallo"]["motivo"]


def test_un_envio_cortado_no_deja_restos_ocupando_lugar(client, admin, pendrive):
    (pendrive / ".tmp-gezarma-20261201-090000.zip").write_bytes(b"a medias")
    nombre = client.post("/backups", headers=admin).json()["nombre"]
    assert sorted(os.listdir(pendrive)) == [nombre, segunda_copia.MARCA]


def test_sin_lugar_en_el_pendrive(client, admin, pendrive, monkeypatch):
    real = segunda_copia.shutil.disk_usage
    monkeypatch.setattr(segunda_copia.shutil, "disk_usage",
                        lambda r: real(r)._replace(free=0) if Path(r) == pendrive else real(r))
    r = client.post("/backups", headers=admin).json()["segunda"]
    assert r["estado"] == "fallo" and "No hay espacio" in r["motivo"] and _zips(pendrive) == []


# ── Avisar ───────────────────────────────────────────────────────────────────
def test_a_los_tres_dias_avisa_una_vez(pendrive, campana, ronda):  # noqa: F811
    ronda(10)
    lejos = pendrive.with_name("guardado")
    pendrive.rename(lejos)
    for dia in (11, 12, 13):
        ronda(dia, 9), ronda(dia, 10)
    assert campana() == []
    ronda(14, 9), ronda(14, 10)
    (titulo, mensaje), = campana()
    assert titulo == NO_LLEGA and str(pendrive) in mensaje and "reiniciá GEZARMA" in mensaje
    ronda(15, 9, reinicia=True), ronda(15, 10), ronda(20)
    assert len(campana()) == 1
    lejos.rename(pendrive)
    ronda(20, 11)                                                      # llegó: el próximo problema vuelve a avisar
    pendrive.rename(lejos)
    ronda(21), ronda(23, 9), ronda(23, 10)
    assert len(campana()) == 1
    ronda(24, 9), ronda(24, 10)
    assert len(campana()) == 2
    for idioma in ("en", "pt-BR"):
        assert idiomas.tr(titulo, idioma) != titulo and "reiniciá" not in idiomas.tr(mensaje, idioma)


def test_la_pc_apagada_diez_dias_no_avisa(pendrive, campana, ronda):  # noqa: F811
    ronda(1)
    ronda(12, reinicia=True), ronda(12, 10)
    assert campana() == [] and len(_zips(pendrive)) == 2
    lejos = pendrive.with_name("guardado")
    pendrive.rename(lejos)
    ronda(13)                                                          # falló un día, se apagó, y cuando prende ya está
    lejos.rename(pendrive)
    ronda(28, reinicia=True), ronda(28, 10)
    assert campana() == []


def test_un_envio_que_no_termina_nunca(carpeta, pendrive, campana, ronda, monkeypatch):  # noqa: F811
    soltar, veces = threading.Event(), []

    def _colgado(*_):
        veces.append(1)
        soltar.wait(30)
    monkeypatch.setattr(segunda_copia, "_llevar", _colgado)
    try:
        for dia in (10, 11, 12):
            ronda(dia, esperar=0)
        assert len(_zips(carpeta)) == 3 and len(veces) == 1 and campana() == []    # la local sale igual, y no se apilan hilos
        ronda(13, esperar=0)
        assert [t for t, _ in campana()] == [NO_LLEGA] and "no responde" in campana()[0][1]
    finally:
        soltar.set()
