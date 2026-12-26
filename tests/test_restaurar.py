"""Restaurar una copia con el comando de verdad, en una instalación aparte."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest

from backend.app.config import ROOT_DIR
from backend.app.timeutils import now_local

_ANIO = now_local().year

# Lo que hace cada proceso de la instalación de prueba (con su base, como en la vida real)
_CARGAR = """
import sys, json
from fastapi.testclient import TestClient
from backend.app.main import app
orden = json.loads(sys.argv[1])
salida = {}
with TestClient(app) as c:
    h = {"Authorization": "Bearer " + c.post("/login", data={"username": "admin", "password": "admin-test-123"}).json()["access_token"]}
    for n in range(orden.get("cargar", 0)):
        t = c.post("/tickets/", headers=h, json={"numero_serie": f"S{n}", "fecha_compra": "2026-01-01T00:00:00",
                                                 "descripcion": "x", "producto": "Notebook"}).json()
        c.post(f"/tickets/{t['id']}/attachments", headers=h, files={"file": (f"{t['numero_rma']}.txt", b"foto " + t["numero_rma"].encode(), "text/plain")})
    if orden.get("copiar"):
        salida["copia"] = c.post("/backups", headers=h).json()["nombre"]
    salida["tickets"] = sorted(t["numero_rma"] for t in c.get("/tickets/?limit=100", headers=h).json())
    if orden.get("revisar"):
        from backend.app.database import SessionLocal
        from backend.app.services import retiro
        with SessionLocal() as db:
            salida["avisos"] = retiro.revisar(db)
print("SALIDA" + json.dumps(salida))
"""


class Taller:
    def __init__(self, carpeta: Path):
        self.dir = carpeta
        self.base = carpeta / "rma_system.db"
        self.uploads = carpeta / "uploads"
        carpeta.mkdir(parents=True, exist_ok=True)
        self.env = {**os.environ, "DATABASE_URL": f"sqlite:///{self.base}", "UPLOAD_DIR": str(self.uploads),
                    "ADMIN_PASSWORD": "admin-test-123", "PYTHONIOENCODING": "utf-8"}
        self.env.pop("BACKUP_DIR", None)

    def app(self, **orden):
        r = subprocess.run([sys.executable, "-c", _CARGAR, json.dumps(orden)], cwd=ROOT_DIR, env=self.env,
                           capture_output=True, text=True, timeout=120)
        linea = [x for x in r.stdout.splitlines() if x.startswith("SALIDA")]
        assert linea, r.stderr[-2000:]
        return json.loads(linea[0][6:])

    def restaurar(self, archivo, escribe="RESTAURAR\n", codigo=None, env=None):
        orden = [sys.executable, "-m", "backend.app.restaurar", str(archivo)] if codigo is None else \
            [sys.executable, "-c", codigo, str(archivo)]
        return subprocess.run(orden, cwd=ROOT_DIR, env={**self.env, **(env or {})}, input=escribe,
                              capture_output=True, text=True, timeout=120)

    def foto(self) -> dict:
        """Todo lo que hay, sin el candado ni el registro."""
        return {str(r.relative_to(self.dir)): r.read_bytes() for r in sorted(self.dir.rglob("*"))
                if r.is_file() and not r.name.endswith(".en-uso") and r.parent.name != "registros"}

    def sql(self, *orden):
        c = sqlite3.connect(self.base)
        try:
            filas = c.execute(*orden).fetchall()
            c.commit()
            return filas
        finally:
            c.close()


@pytest.fixture(scope="module")
def modelo(tmp_path_factory):
    """Dos tickets, una copia, y dos tickets más después de la copia. Se clona en cada test."""
    t = Taller(tmp_path_factory.mktemp("modelo") / "mi taller ñ")
    primero = t.app(cargar=2, copiar=True)
    t.copia, t.antes = primero["copia"], primero["tickets"]
    t.despues = t.app(cargar=2)["tickets"]
    return t


@pytest.fixture
def taller(modelo, tmp_path):
    t = Taller(tmp_path / "mi taller ñ")
    shutil.copytree(modelo.dir, t.dir, dirs_exist_ok=True)
    t.copia, t.antes, t.despues = t.dir / "backups" / modelo.copia, modelo.antes, modelo.despues
    return t


def _rehacer(zip_, destino, cambiar):
    """Otra copia igual con la base modificada."""
    with zipfile.ZipFile(zip_) as z:
        z.extractall(destino)
    c = sqlite3.connect(destino / "rma_system.db")
    cambiar(c)
    c.commit()
    c.close()
    nuevo = destino / "otra.zip"
    with zipfile.ZipFile(nuevo, "w") as z:
        for r in destino.rglob("*"):
            if r.is_file() and r != nuevo:
                z.write(r, r.relative_to(destino).as_posix())
    return nuevo


def test_restaura_y_no_repite_numeros(taller):
    assert len(taller.despues) == 4
    r = taller.restaurar(taller.copia)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "2 tickets" in r.stdout and f"RMA-{_ANIO}-ADAA103" in r.stdout
    assert len([f for f in taller.uploads.rglob("*") if f.is_file()]) == 2
    (aparte,) = taller.dir.glob("antes-de-restaurar-*")
    assert (aparte / "rma_system.db").is_file() and not (aparte / "nuevo").exists()
    assert len([f for f in (aparte / "uploads").rglob("*") if f.is_file()]) == 4
    ahora = taller.app(cargar=1, copiar=True)
    nuevo, = set(ahora["tickets"]) - set(taller.antes)
    assert set(taller.antes) < set(ahora["tickets"]) and nuevo not in taller.despues
    with zipfile.ZipFile(taller.dir / "backups" / ahora["copia"]) as z:
        assert not [n for n in z.namelist() if "antes-de" in n]


_SIN_PERMISO = """
import pathlib, sys
from backend.app import restaurar
real = pathlib.Path.open
def abrir(self, *a, **k):
    if self.suffix == ".zip":
        raise PermissionError(13, "Permission denied")
    return real(self, *a, **k)
pathlib.Path.open = abrir
sys.exit(restaurar.main(sys.argv[1:]))
"""


def test_un_zip_sin_permiso_no_parece_danado(taller):
    """Pasó en Docker: el zip era de root y el contenedor corre con otro usuario."""
    antes = taller.foto()
    r = taller.restaurar(taller.copia, codigo=_SIN_PERMISO)
    assert r.returncode == 1 and "falta permiso" in r.stdout and "10001" in r.stdout and "dañada" not in r.stdout
    assert taller.foto() == antes


def test_cerca_del_999_y_en_otro_anio(taller, tmp_path):
    def cambiar(c):
        c.execute("update rma_counters set last_seq = 950")
        c.execute("insert into rma_counters (year, rol_prefix, serie, last_seq) values (?, 'CL', 'AA', 7)", (_ANIO - 1,))
    r = taller.restaurar(_rehacer(taller.copia, tmp_path / "z", cambiar))
    assert r.returncode == 0, r.stdout
    contadores = {(a, p): (s, n) for a, p, s, n in taller.sql("select year, rol_prefix, serie, last_seq from rma_counters")}
    assert contadores[_ANIO, "AD"] == ("AB", 51)
    assert contadores[_ANIO, "CL"] == contadores[_ANIO, "TC"] == contadores[_ANIO, "OT"] == ("AA", 100)
    assert contadores[_ANIO - 1, "CL"] == ("AA", 107)


def test_no_sale_un_recordatorio_de_retiro_apenas_abre(taller, tmp_path):
    hace = (now_local() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S.000000")

    def cambiar(c):
        c.execute("update tickets set estado = 'Reparado', fecha_listo = ?, retiro_ultimo_aviso = ?", (hace, hace))
    otra = _rehacer(taller.copia, tmp_path / "z", cambiar)
    assert taller.restaurar(otra).returncode == 0
    assert taller.app(revisar=True)["avisos"] == 0


def test_una_copia_vieja_sin_esas_columnas(taller):
    from alembic import command
    from test_migrations import _cfg
    vieja = taller.dir / "vieja.db"
    command.upgrade(_cfg(f"sqlite:///{vieja}"), "0006")
    r = taller.restaurar(vieja)
    assert r.returncode == 0, r.stdout + r.stderr
    assert taller.sql("select version_num from alembic_version") == [("0006",)]       # no la actualiza


def test_la_copia_de_antes_de_actualizar_no_toca_los_adjuntos(taller):
    antes = {r.name for r in taller.uploads.rglob("*") if r.is_file()}
    cruda = taller.dir / "base-0026-a-0027-20261224-101112.db"
    shutil.copy(taller.base, cruda)
    r = taller.restaurar(cruda)
    assert r.returncode == 0 and "24/12/2026 a las 10:11" in r.stdout and "contraseña del correo" not in r.stdout
    assert {f.name for f in taller.uploads.rglob("*") if f.is_file()} == antes


def test_en_una_pc_nueva(taller, tmp_path):
    nueva = Taller(tmp_path / "nueva")
    r = nueva.restaurar(taller.copia)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not list(nueva.dir.glob("antes-de-restaurar-*")) and "quedó en" not in r.stdout
    assert nueva.app()["tickets"] == taller.antes


@pytest.mark.parametrize("escribe", ["\n", "no\n", ""])
def test_sin_confirmar_no_cambia_nada(taller, escribe):
    antes = taller.foto()
    r = taller.restaurar(taller.copia, escribe)
    assert r.returncode == 1 and "No se cambió nada" in r.stdout and taller.foto() == antes


def _zip(ruta, **entradas):
    with zipfile.ZipFile(ruta, "w") as z:
        for nombre, datos in entradas.items():
            z.writestr(nombre, datos)
    return ruta


@pytest.mark.parametrize("caso", ["cortado", "alterado", "otro zip", "rutas", "más nueva", "no existe", "base dañada"])
def test_una_copia_mala_no_cambia_nada(taller, tmp_path, caso):
    bytes_ = taller.copia.read_bytes()
    mala = tmp_path / "mala.zip"
    if caso == "cortado":
        mala.write_bytes(bytes_[:len(bytes_) // 2])
    elif caso == "alterado":
        medio = bytearray(bytes_)
        medio[len(bytes_) // 2] ^= 0xFF
        medio[len(bytes_) // 2 + 1] ^= 0xFF
        mala.write_bytes(medio)
    elif caso == "otro zip":
        _zip(mala, **{"fotos/a.jpg": b"x", "b.txt": b"y"})
    elif caso == "rutas":
        _zip(mala, **{"rma_system.db": taller.base.read_bytes(), "uploads/../../afuera.txt": b"x"})
    elif caso == "más nueva":
        mala = _rehacer(taller.copia, tmp_path / "z", lambda c: c.execute("update alembic_version set version_num = '9999'"))
    elif caso == "base dañada":
        _zip(mala, **{"rma_system.db": taller.base.read_bytes()[:20000]})
    antes = taller.foto()
    r = taller.restaurar(mala)
    assert r.returncode == 1 and "No se restauró" in r.stdout and "Traceback" not in r.stderr, r.stdout + r.stderr
    assert "quedó igual" in r.stdout and taller.foto() == antes
    if caso == "más nueva":
        assert "más nueva" in r.stdout


def test_con_gezarma_abierto_no_se_puede(taller):
    abierto = subprocess.Popen([sys.executable, "-c",
                                "import sys, time; from backend.app.services import candado; "
                                "candado.tomar(sys.argv[1]); print('ok', flush=True); time.sleep(60)", str(taller.base)],
                               cwd=ROOT_DIR, env=taller.env, stdout=subprocess.PIPE, text=True)
    try:
        assert abierto.stdout.readline() == "ok\n"
        antes = taller.foto()
        r = taller.restaurar(taller.copia)
        assert r.returncode == 1 and "GEZARMA está abierto" in r.stdout and taller.foto() == antes
        # Y otro GEZARMA con la misma base tampoco arranca
        r = subprocess.run([sys.executable, "-c", _CARGAR, "{}"], cwd=ROOT_DIR, env=taller.env, capture_output=True, text=True)
        assert r.returncode != 0 and "Ya hay un GEZARMA abierto" in r.stderr
    finally:
        abierto.kill()
        abierto.wait()
    assert taller.app()["tickets"] == taller.despues      # el candado se suelta aunque lo maten


_CORTAR = """
import os, sys
from backend.app import restaurar
n, muere, mover = int(os.environ["CORTE"]), os.environ["MUERE"] == "1", restaurar._mover
hechos = []
def cortado(a, b):
    hechos.append(a)
    if len(hechos) == n:
        if muere:
            os._exit(9)
        raise OSError(28, "No queda espacio")
    mover(a, b)
restaurar._mover = cortado
sys.exit(restaurar.main([sys.argv[1]]))
"""


@pytest.mark.parametrize("corte", [1, 3, 6, 8])          # apartando la base y los 4 adjuntos; poniendo los 2 y la base
def test_si_falla_a_mitad_devuelve_lo_que_habia(taller, corte):
    antes = taller.foto()
    r = taller.restaurar(taller.copia, codigo=_CORTAR, env={"CORTE": str(corte), "MUERE": "0"})
    assert r.returncode == 1 and "quedó igual" in r.stdout, r.stdout + r.stderr
    assert taller.foto() == antes


@pytest.mark.parametrize("corte", [1, 3, 6, 8])
def test_un_corte_de_luz_a_mitad(taller, corte):
    r = taller.restaurar(taller.copia, codigo=_CORTAR, env={"CORTE": str(corte), "MUERE": "1"})
    assert r.returncode == 9
    base = taller.base.exists()
    r = subprocess.run([sys.executable, "-c", _CARGAR, "{}"], cwd=ROOT_DIR, env=taller.env, capture_output=True, text=True)
    assert r.returncode != 0 and "restauración a medias" in r.stderr and taller.base.exists() == base
    r = taller.restaurar(taller.copia)
    assert r.returncode == 0 and "a medias" in r.stdout, r.stdout + r.stderr
    assert not taller.base.with_name("rma_system.db.restaurando").exists()
    (aparte,) = taller.dir.glob("antes-de-restaurar-*")
    assert len([f for f in (aparte / "uploads").rglob("*") if f.is_file()]) == 4
    assert taller.app()["tickets"] == taller.antes


def test_adjuntos_en_la_misma_carpeta_que_los_datos(modelo, tmp_path):
    """UPLOAD_DIR = la carpeta de la base: ni las copias ni la clave se mueven."""
    t = Taller(tmp_path / "todo junto")
    t.env["UPLOAD_DIR"] = str(t.dir)
    copia = t.app(cargar=1, copiar=True)["copia"]
    (t.dir / "secret_key").write_text("clave")
    assert t.app(cargar=1)["tickets"].__len__() == 2
    r = t.restaurar(t.dir / "backups" / copia)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (t.dir / "backups" / copia).is_file() and (t.dir / "secret_key").read_text() == "clave"
    assert len(list(t.dir.glob("ticket_*/*"))) == 1 and len(t.app()["tickets"]) == 1


def test_el_leeme_explica_el_comando(modelo):
    with zipfile.ZipFile(modelo.dir / "backups" / modelo.copia) as z:
        leeme = z.read("LEEME.txt").decode()
    assert "GEZARMA.bat" in leeme and "backend.app.restaurar" in leeme and "docker compose up -d" in leeme
    assert str(modelo.base) in leeme and str(modelo.uploads) in leeme
