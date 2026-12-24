"""Cabeceras de seguridad, y nada abierto a otros sitios sin pedirlo."""
import mimetypes
import re
import subprocess
import sys

from backend.app import config
from backend.app.main import _tipos_de_archivo, app


def test_estan_en_las_paginas_y_en_la_api(client, admin):
    for ruta in ("/", "/seguimiento", "/js/app.js", "/tickets/", "/public/seguimiento?rma=x&serie=y", "/no-existe"):
        r = client.get(ruta, headers=admin)
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "same-origin", ruta
        politica = r.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in politica and "base-uri 'self'" in politica and "form-action 'self'" in politica
        assert ("script-src 'self'" in politica) == (ruta == "/seguimiento"), ruta


def test_lo_publico_no_queda_guardado(client):
    assert client.get("/public/seguimiento?rma=x&serie=y").headers["cache-control"] == "no-store"


def test_seguimiento_no_tiene_scripts_en_linea():
    html = (config.ROOT_DIR / "frontend" / "seguimiento.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html) and not re.search(r"\son[a-z]+=", html)
    js = (config.ROOT_DIR / "frontend" / "js" / "seguimiento.js").read_text(encoding="utf-8")
    assert not re.search(r"\son[a-z]+=\"", js)


def test_el_tipo_de_los_scripts_no_depende_de_la_pc(client):
    try:
        for ext in (".js", ".css"):
            mimetypes.add_type("text/plain", ext)
        assert client.get("/js/app.js").headers["content-type"].startswith("text/plain")
    finally:
        _tipos_de_archivo()
    assert client.get("/js/app.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/css/tailwind.css").headers["content-type"].startswith("text/css")


def test_sin_configurar_nada_no_hay_cors_ni_docs(client):
    r = client.get("/", headers={"Origin": "https://otro-sitio.com"})
    assert "access-control-allow-origin" not in r.headers
    assert [client.get(u).status_code for u in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    assert app.openapi()["paths"]            # lo usan los tests, aunque no se publique


def test_las_dos_cosas_se_prenden_desde_el_env(tmp_path):
    import os
    codigo = ("from backend.app import main; from fastapi.testclient import TestClient as T\n"
              "c = T(main.app); print(c.get('/docs').status_code, c.get('/', headers={'Origin': 'https://a.com'}).headers.get('access-control-allow-origin'))")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=config.ROOT_DIR, capture_output=True, text=True,
                       env={**os.environ, "API_DOCS": "1", "CORS_ORIGINS": "https://a.com", "DATABASE_URL": f"sqlite:///{tmp_path}/x.db"})
    assert r.stdout.split() == ["200", "https://a.com"], r.stderr
