"""Lo que se lee en la ventana de GEZARMA: la primera vez, la dirección para el celular y GEZARMA.bat."""
import os
import re
import socket
import subprocess
import sys

import pytest

from backend.app import config
from backend.app.services import ventana
from test_instalacion_nueva import arrancar  # noqa: F401  (fixture)

BAT = config.ROOT_DIR / "GEZARMA.bat"


def _servidor(tmp_path, **extra):
    """La app de verdad, unos segundos. Devuelve lo que salió por la ventana."""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'b.db'}", "UPLOAD_DIR": str(tmp_path / "up"),
           "ADMIN_PASSWORD": "", "PYTHONIOENCODING": "utf-8", **extra}
    programa = ("import threading, uvicorn, backend.app.main as m\ns = uvicorn.Server(uvicorn.Config(m.app, port=0))\n"
                "threading.Timer(3, lambda: setattr(s, 'should_exit', True)).start()\ns.run()\n")
    return subprocess.run([sys.executable, "-c", programa], cwd=config.ROOT_DIR, env=env, capture_output=True,
                          timeout=30, encoding="utf-8").stdout


def test_la_primera_vez_explica_como_entrar_y_que_la_base_es_nueva(tmp_path):
    primera, segunda = _servidor(tmp_path), _servidor(tmp_path)
    clave = re.search(r"Contraseña: +(\S+)", primera)[1]
    assert f"Se creó una base nueva en {tmp_path / 'b.db'}" in primera
    assert "¿Ya usabas GEZARMA?" in primera and "LEEME.txt" in primera
    assert "Contraseña:" in segunda and "base nueva" not in segunda        # nadie entró: otra clave, la misma base
    assert clave not in (tmp_path / "registros" / "gezarma.log").read_text(encoding="utf-8")


def test_dice_la_ruta_entera_aunque_en_el_env_sea_relativa(tmp_path):
    (tmp_path / "gezarma").mkdir()
    env = {**os.environ, "DATABASE_URL": "sqlite:///./datos.db", "UPLOAD_DIR": "up", "PYTHONPATH": str(config.ROOT_DIR), "PYTHONIOENCODING": "utf-8"}
    programa = "from backend.app.services import semilla\nfrom backend.app import database\ndatabase.run_migrations()\nsemilla.sembrar(database.SessionLocal())"
    r = subprocess.run([sys.executable, "-c", programa], cwd=tmp_path / "gezarma", env=env, capture_output=True, timeout=30, encoding="utf-8")
    assert f"Se creó una base nueva en {tmp_path / 'gezarma' / 'datos.db'}" in r.stdout, r.stderr[-500:]


def test_con_ADMIN_PASSWORD_dice_donde_esta_y_no_cual_es(arrancar, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "La-elegida-1")
    vistos = []
    monkeypatch.setattr(ventana, "print", lambda t, **_: vistos.append(t), raising=False)
    arrancar("a"), arrancar("a")
    texto, = vistos                                                        # la segunda vez no dice nada
    assert "base nueva" in texto and "ADMIN_PASSWORD" in texto and "La-elegida-1" not in texto


# ── La dirección para el celular ─────────────────────────────────────────────
@pytest.mark.parametrize("ip,se_muestra", [("192.168.0.15", True), ("10.1.2.3", True), ("127.0.0.1", False),
                                           ("169.254.3.4", False), ("8.8.8.8", False)])
def test_direccion_en_la_red(monkeypatch, ip, se_muestra):
    class Placa:
        def __init__(self, *_): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def connect(self, _): pass
        def getsockname(self): return (ip, 5555)
    monkeypatch.setattr(socket, "socket", Placa)
    monkeypatch.setattr(ventana, "EN_DOCKER", False)
    assert ventana.direccion_en_la_red(8080) == (f"http://{ip}:8080" if se_muestra else None)
    monkeypatch.setattr(ventana, "EN_DOCKER", True)          # ahí se ve la del contenedor, que no abre nadie
    assert ventana.direccion_en_la_red(8080) is None


def test_sin_red_no_se_muestra_ni_frena(monkeypatch):
    def _falla(*_, **__):
        raise OSError("Network is unreachable")
    monkeypatch.setattr(socket.socket, "connect", _falla)
    monkeypatch.setattr(socket, "gethostbyname", _falla)
    assert ventana.direccion_en_la_red(8000) is None


def test_sin_internet_sale_del_nombre_de_la_pc(monkeypatch):
    def _falla(*_, **__):
        raise OSError("Network is unreachable")
    monkeypatch.setattr(socket.socket, "connect", _falla)
    monkeypatch.setattr(socket, "gethostbyname", lambda _: "192.168.1.20")
    monkeypatch.setattr(ventana, "EN_DOCKER", False)
    assert ventana.direccion_en_la_red(8000) == "http://192.168.1.20:8000"


def test_el_comando_del_bat_no_lee_la_configuracion():
    """Corre antes que el servidor: con un .env mal escrito, el error lo tiene que mostrar el servidor."""
    r = subprocess.run([sys.executable, "-m", "backend.app.services.ventana", "8123"], cwd=config.ROOT_DIR,
                       env={**os.environ, "TIMEZONE": "No/Existe", "PYTHONIOENCODING": "utf-8"}, capture_output=True, encoding="utf-8", timeout=20)
    assert r.returncode == 0 and not r.stderr
    assert r.stdout == "" or re.fullmatch(r"  Desde otra PC .+: http://[\d.]+:8123\n", r.stdout)


# ── GEZARMA.bat ──────────────────────────────────────────────────────────────
def test_el_bat_se_puede_correr():
    """Lo que se rompe sin avisar en un .bat: un goto sin etiqueta, un acento o un fin de línea de Linux."""
    crudo = BAT.read_bytes()
    assert crudo.isascii() and crudo.count(b"\n") == crudo.count(b"\r\n")
    lineas = crudo.decode("ascii").splitlines()
    etiquetas = {x[1:].strip().lower() for x in lineas if re.match(r":[a-z]", x)}
    saltos = {m.lower() for x in lineas if not x.startswith("rem") for m in re.findall(r"\bgoto (\w+)", x)}
    assert saltos and saltos <= etiquetas and etiquetas - saltos <= {"dependencias", "arrancar", "entorno"}


def test_la_guia_dice_que_hacer_con_lo_que_de_verdad_sale():
    """La tabla de docs/guia-del-taller.md cita la ventana: lo citado tiene que estar en el .bat o en el programa."""
    citas = re.findall(r"^\| «(.+?)» \|", (config.ROOT_DIR / "docs" / "guia-del-taller.md").read_text(encoding="utf-8"), re.M)
    sale = BAT.read_text(encoding="ascii") + "".join(a.read_text(encoding="utf-8") for a in (config.ROOT_DIR / "backend").rglob("*.py"))
    assert len(citas) > 10 and not [c for c in citas if c.replace("8000", "%PUERTO%") not in sale]


def test_el_bat_dice_que_hacer_si_no_arranca():
    texto = BAT.read_text(encoding="ascii")
    arranque = texto[texto.index(" -m uvicorn "):]
    assert arranque.splitlines()[1] == "if errorlevel 1 goto con_error"
    fallo = texto[texto.index("\n:con_error"):]
    assert "No borres nada" in fallo and "foto" in fallo and r"registros\gezarma.log" in fallo
    assert "GEZARMA - NO CERRAR" in texto and "backend.app.services.ventana %PUERTO%" in texto
