"""Compresión gzip y diccionario de idioma con validador (ETag / 304)."""
import json
import os

from backend.app import idiomas

GZIP = {"Accept-Encoding": "gzip"}
SIN_GZIP = {"Accept-Encoding": "identity"}


def test_scripts_comprimidos(client):
    r = client.get("/js/ui.js", headers=GZIP)
    plano = client.get("/js/ui.js", headers=SIN_GZIP)
    assert r.status_code == plano.status_code == 200
    assert r.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in r.headers["vary"].lower()
    assert r.headers["cache-control"] == "no-cache"
    assert "content-encoding" not in plano.headers
    assert r.content == plano.content   # el cliente lo descomprime


def test_respuestas_chicas_sin_comprimir(client):
    r = client.get("/i18n/idiomas", headers=GZIP)
    assert r.status_code == 200 and "content-encoding" not in r.headers


def test_estaticos_siguen_dando_304(client):
    etag = client.get("/js/ui.js", headers=GZIP).headers["etag"]
    r = client.get("/js/ui.js", headers={**GZIP, "If-None-Match": etag})
    assert r.status_code == 304 and r.content == b""


def test_adjunto_descarga_igual(client, admin, make_ticket, upload):
    contenido = b"linea de log del equipo\n" * 10000   # varias partes de 64 KB
    t = make_ticket(admin, serie="GZIP-1")
    adj = upload(admin, t["id"], name="log.txt", content=contenido)
    assert adj.status_code == 200, adj.text
    url = f"/tickets/{t['id']}/attachments/{adj.json()['adjunto']['id']}/download"
    for h in (GZIP, SIN_GZIP):
        r = client.get(url, headers={**admin, **h})
        assert r.status_code == 200 and r.content == contenido


def test_exportar_excel_comprimido(client, admin):
    r = client.get("/export/tickets?formato=xlsx", headers={**admin, **GZIP})
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_diccionario_con_etag(client):
    r = client.get("/i18n/en.js", headers=GZIP)
    etag = r.headers["etag"]
    assert r.headers["content-encoding"] == "gzip" and r.headers["cache-control"] == "no-cache"
    for valor in (etag, f'"otro", {etag}', "*"):
        n = client.get("/i18n/en.js", headers={"If-None-Match": valor})
        assert n.status_code == 304 and n.content == b""
        assert n.headers["etag"] == etag and n.headers["cache-control"] == "no-cache"
    assert client.get("/i18n/en.js", headers={"If-None-Match": '"viejo"'}).status_code == 200
    # Cada idioma tiene el suyo
    assert client.get("/i18n/pt-BR.js", headers={"If-None-Match": etag}).status_code == 200


def test_editar_el_diccionario_se_ve_sin_reiniciar(client, monkeypatch, tmp_path):
    monkeypatch.setattr(idiomas, "_DIR", tmp_path)
    monkeypatch.setattr(idiomas, "_js_memoria", {})
    archivo = tmp_path / "en.json"
    archivo.write_text(json.dumps({"Hola": "Hi"}), encoding="utf-8")
    uno = client.get("/i18n/en.js")
    # Sin cambios sale de memoria: no se vuelve a armar
    assert idiomas.js_con_etag("en")[0] is idiomas.js_con_etag("en")[0]
    # Mismo tamaño, otra fecha: alcanza para darse cuenta
    archivo.write_text(json.dumps({"Hola": "Yo"}), encoding="utf-8")
    st = archivo.stat()
    os.utime(archivo, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
    dos = client.get("/i18n/en.js", headers={"If-None-Match": uno.headers["etag"]})
    assert dos.status_code == 200 and '"Yo"' in dos.text
    assert dos.headers["etag"] != uno.headers["etag"]
