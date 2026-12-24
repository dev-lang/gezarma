"""La versión sale de NOVEDADES.md y es la misma en la pantalla, el registro y la copia."""
import re
import zipfile

from backend.app import config, version
from backend.app.services import backups, registro


def test_el_primer_titulo_se_entiende():
    texto = (config.ROOT_DIR / "NOVEDADES.md").read_text(encoding="utf-8")
    assert re.fullmatch(r"\d{4}\.\d{2}\.\d{2}(\.\d+)?", version.VERSION)
    titulos = re.findall(r"^## (.+)$", texto, re.M)
    assert titulos[0] == version.VERSION and titulos == sorted(titulos, reverse=True)
    for parte in texto.split("\n## ")[1:]:
        assert len(re.findall(r"^- ", parte, re.M)) <= 5


def test_sin_el_archivo_arranca_igual(tmp_path):
    assert version.leer(tmp_path / "no-esta.md") == "desconocida"
    (tmp_path / "x.md").write_text("# Hola\n")
    assert version.leer(tmp_path / "x.md") == "desconocida"


def test_la_misma_en_todos_lados(client, admin, make_user, tmp_path, monkeypatch, caplog):
    assert client.get("/config/version", headers=admin).json() == {"version": version.VERSION}
    assert client.get("/config/version", headers=make_user()[0]).status_code == 403
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "b")
    nombre = backups.crear()["nombre"]
    with zipfile.ZipFile(tmp_path / "b" / nombre) as z:
        assert f"Versión de GEZARMA: {version.VERSION}\n" in z.read("LEEME.txt").decode()
    with caplog.at_level("INFO", "uvicorn.error"):
        registro.anotar_arranque()
    assert f"GEZARMA {version.VERSION} " in caplog.text


def test_docker_lleva_el_archivo():
    assert "NOVEDADES.md" in (config.ROOT_DIR / "Dockerfile").read_text()
    assert "NOVEDADES" not in (config.ROOT_DIR / ".dockerignore").read_text() and "*.md" not in (config.ROOT_DIR / ".dockerignore").read_text()
