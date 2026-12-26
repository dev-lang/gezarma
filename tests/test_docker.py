"""Lo que se puede controlar de Docker sin levantarlo: el control de salud, los puertos y las variables."""
import json
import os
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from backend.app import ajustes, config
from backend.app.main import app

COMPOSE = (config.ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8")


def _pide_el_healthcheck():
    texto = (config.ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")
    return re.search(r"HEALTHCHECK.*?http://127\.0\.0\.1:8000(/[\w/]*)", texto, re.S)[1]


def test_con_la_base_rota_el_contenedor_figura_enfermo(client, monkeypatch):
    ruta = _pide_el_healthcheck()
    assert client.get(ruta).status_code == 200                       # sin sesión: es lo que ve el control

    def _falla(*_):
        raise OperationalError("SELECT", {}, Exception("unable to open database file"))
    monkeypatch.setattr(ajustes, "_guardados", _falla)
    assert TestClient(app, raise_server_exceptions=False).get(ruta).status_code == 500


def test_cada_variable_del_compose_esta_explicada():
    ejemplo = (config.ROOT_DIR / ".env.example").read_text(encoding="utf-8")
    variables = set(re.findall(r"\$\{([A-Z_]+)", COMPOSE))
    assert variables >= {"PORT", "ESCUCHA", "FORWARDED_ALLOW_IPS"}
    assert not [v for v in variables if not re.search(rf"^#? ?{v}=", ejemplo, re.M)]


@pytest.mark.skipif(not shutil.which("docker"), reason="no está Docker")
@pytest.mark.parametrize("env,host,puerto", [({}, None, "8000"), ({"PORT": "8080"}, None, "8080"),
                                             ({"ESCUCHA": "127.0.0.1"}, "127.0.0.1", "8000"), ({"ESCUCHA": ""}, None, "8000")])
def test_puertos_publicados(tmp_path, env, host, puerto):
    """Sin variables nuevas tiene que quedar igual que antes: publicado en toda la red."""
    (tmp_path / "docker-compose.yml").write_text(COMPOSE, encoding="utf-8")
    limpio = {k: v for k, v in os.environ.items() if k not in ("PORT", "ESCUCHA", "FORWARDED_ALLOW_IPS")}
    r = subprocess.run(["docker", "compose", "config", "--format", "json"], cwd=tmp_path, env={**limpio, **env},
                       capture_output=True, text=True, timeout=30)
    if "is not a docker command" in r.stderr or "unknown" in r.stderr:
        pytest.skip("no está docker compose")
    servicio = json.loads(r.stdout)["services"]["gezarma"]
    publicado, = servicio["ports"]
    assert publicado.get("host_ip") == host and publicado["published"] == puerto and publicado["target"] == 8000
    assert servicio["logging"] == {"driver": "json-file", "options": {"max-file": "5", "max-size": "10m"}}
