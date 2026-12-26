"""Quién puede usar cada ruta. Una ruta nueva sin permiso, o sin anotar acá, hace fallar la prueba.

- Las que se usan sin cuenta van en PUBLICAS.
- Las que puede usar un cliente van en DE_CLIENTE: que la ruta mire de quién es el ticket.
- Las demás son del taller: sin sesión, 401; con la sesión de un cliente, 403.

Se piden con ids que no existen y sin datos, para no modificar nada.
"""
import re

import pytest
from fastapi.routing import APIRoute

from backend.app.main import app

PUBLICAS = {
    "GET /", "GET /favicon.svg", "GET /seguimiento",
    "GET /i18n/idiomas", "GET /i18n/{codigo}.js",
    "POST /login", "POST /register",
    "GET /config/marca", "GET /config/logo",
    "GET /public/seguimiento", "POST /public/encuesta",
}
CON_SU_PROPIO_TOKEN = {"GET /bi/v1", "GET /bi/v1/", "GET /bi/v1/$metadata", "GET /bi/v1/{tabla}"}
DE_CLIENTE = {
    "GET /tickets/", "POST /tickets/", "GET /tickets/stats/resumen", "GET /tickets/search/global",
    "GET /tickets/rma/{rma}", "GET /tickets/{ticket_id}", "GET /tickets/{ticket_id}/history",
    "GET /tickets/{ticket_id}/attachments", "POST /tickets/{ticket_id}/attachments",
    "GET /tickets/{ticket_id}/attachments/{adj_id}/download",
    "GET /tickets/{ticket_id}/comments/", "POST /tickets/{ticket_id}/comments/",
    "GET /tickets/{ticket_id}/documentos/{tipo}", "GET /tickets/{ticket_id}/firmas/{momento}/imagen",
    "POST /tickets/{ticket_id}/encuesta",
    "GET /budget/tickets/{ticket_id}/presupuesto", "PATCH /budget/tickets/{ticket_id}/presupuesto/estado",
    "GET /notifications/", "GET /notifications/unread-count", "POST /notifications/mark-read", "DELETE /notifications/{nid}",
    "GET /users/tecnicos", "PATCH /users/{user_id}/profile", "PUT /users/me/idioma", "POST /users/change-password", "POST /users/me/cerrar-sesiones",
    "GET /users/me/panel", "PUT /users/me/panel", "DELETE /users/me/panel",
    "GET /products/", "GET /config/estados", "GET /config/ajustes/publicos", "GET /portal/equipos",
}
ARCHIVOS = {"/css", "/js", "/partials"}      # carpetas que se sirven tal cual


def _rutas(router=app):
    for r in router.routes:
        if hasattr(r, "original_router"):        # las de include_router
            assert not getattr(r.include_context, "prefix", ""), "include_router con prefijo: sumarlo a la ruta"
            yield from _rutas(r.original_router)
        else:
            yield r


def _pedidos() -> list:
    """[("GET /tickets/{ticket_id}", "GET", "/tickets/999999999")]. Al final, la que cierra la sesión del que la pide."""
    lista = []
    for r in _rutas():
        if isinstance(r, APIRoute):
            for metodo in sorted(r.methods):
                lista.append((f"{metodo} {r.path}", metodo, re.sub(r"\{[^}]+\}", "999999999", r.path)))
    return sorted(lista, key=lambda p: p[0] == "POST /users/me/cerrar-sesiones")


def test_las_rutas_que_no_son_de_la_api():
    assert {getattr(r, "path", type(r).__name__) for r in _rutas() if not isinstance(r, APIRoute)} == ARCHIVOS


def test_cada_ruta_pide_permiso(client, make_user):
    cliente, _ = make_user()
    pedidos = _pedidos()
    assert len(pedidos) > 200
    mal = []
    for nombre, metodo, url in pedidos:
        if nombre in PUBLICAS:
            continue
        sin_sesion = client.request(metodo, url).status_code
        if sin_sesion != 401:
            mal.append(f"{nombre}: sin sesión responde {sin_sesion}. Si es a propósito, anotala en PUBLICAS")
        elif nombre not in CON_SU_PROPIO_TOKEN:
            codigo = client.request(metodo, url, headers=cliente).status_code
            if nombre in DE_CLIENTE and codigo in (401, 403):
                mal.append(f"{nombre}: está en DE_CLIENTE y a un cliente le responde {codigo}")
            elif nombre not in DE_CLIENTE and codigo != 403:
                mal.append(f"{nombre}: a un cliente le responde {codigo}. Si es a propósito, anotala en DE_CLIENTE")
    assert not mal, "\n" + "\n".join(mal)


def test_las_listas_no_tienen_rutas_que_ya_no_existen():
    assert not (PUBLICAS | CON_SU_PROPIO_TOKEN | DE_CLIENTE) - {n for n, _, _ in _pedidos()}


# ── El ticket de otro cliente ────────────────────────────────────────────────
@pytest.fixture
def ajeno(client, admin, make_user, make_ticket):
    """(headers de un cliente, id de un ticket de otro, con presupuesto enviado y un comentario)."""
    duenio, _ = make_user()
    t = make_ticket(duenio)["id"]
    assert client.post(f"/budget/tickets/{t}/presupuesto", headers=admin, json={
        "items": [{"descripcion": "Pantalla", "cantidad": 1, "precio_cliente": 150}]}).status_code == 200
    assert client.patch(f"/budget/tickets/{t}/presupuesto/estado", headers=admin, json={"estado": "enviado"}).status_code == 200
    assert client.post(f"/tickets/{t}/comments/", headers=duenio, json={"comentario": "¿Cómo va?"}).status_code == 200
    return make_user()[0], t


def test_un_cliente_no_llega_al_presupuesto_de_otro(client, admin, ajeno):
    otro, t = ajeno
    assert client.get(f"/budget/tickets/{t}/presupuesto", headers=otro).status_code == 403
    r = client.patch(f"/budget/tickets/{t}/presupuesto/estado", headers=otro, json={"estado": "aprobado", "version": 1})
    assert r.status_code == 403
    assert client.get(f"/budget/tickets/{t}/presupuesto", headers=admin).json()["estado"] == "enviado"


def test_un_cliente_no_llega_a_los_comentarios_de_otro(client, admin, ajeno):
    otro, t = ajeno
    r = client.get(f"/tickets/{t}/comments/", headers=otro)
    assert r.status_code == 403 and "Cómo va" not in r.text
    assert client.post(f"/tickets/{t}/comments/", headers=otro, json={"comentario": "hola"}).status_code == 403
    assert len(client.get(f"/tickets/{t}/comments/", headers=admin).json()) == 1


# ── Lo que se usa todos los días y no tenía prueba ───────────────────────────
def test_editar_un_presupuesto(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0])["id"]
    url = f"/budget/tickets/{t}/presupuesto"
    client.post(url, headers=admin, json={"notas": "a", "items": [{"descripcion": "Pantalla", "cantidad": 1, "precio_cliente": 100}]})
    r = client.patch(url, headers=admin, json={"notas": "b", "items": [
        {"descripcion": "Pantalla", "cantidad": 2, "precio_cliente": 120}, {"descripcion": "Mano de obra", "cantidad": 1, "precio_cliente": 60}]})
    assert r.status_code == 200, r.text
    p = client.get(url, headers=admin).json()
    assert p["notas"] == "b" and p["precio_total"] == 300 and len(p["items"]) == 2


def test_editar_un_producto(client, admin):
    datos = {"marca": "Zeta", "modelo": "M1", "categoria": "Notebook", "periodo_garantia_meses": 12, "numero_parte": "ZP-RUTAS-1"}
    p = client.post("/products/", headers=admin, json=datos).json()
    otro = client.post("/products/", headers=admin, json={**datos, "modelo": "M9", "numero_parte": "ZP-RUTAS-2"}).json()
    r = client.put(f"/products/{p['id']}", headers=admin, json={**datos, "modelo": "M2", "periodo_garantia_meses": 6})
    assert r.status_code == 200 and (r.json()["modelo"], r.json()["periodo_garantia_meses"]) == ("M2", 6)
    r = client.put(f"/products/{p['id']}", headers=admin, json={**datos, "numero_parte": "ZP-RUTAS-2"})
    assert r.status_code == 400 and "número de parte" in r.json()["detail"]
    for x in (p, otro):
        assert client.delete(f"/products/{x['id']}", headers=admin).status_code == 204


def test_borrar_un_repuesto(client, admin, make_part, make_user, make_ticket):
    libre, usado = make_part(), make_part()
    t = make_ticket(make_user()[0])["id"]
    r = client.post(f"/tickets/{t}/parts", headers=admin, json={"part_id": usado["id"], "cantidad": 1})
    assert r.status_code == 200, r.text
    assert client.delete(f"/parts/{libre['id']}", headers=admin).status_code == 204
    assert client.delete(f"/parts/{usado['id']}", headers=admin).status_code == 400
    ids = {p["id"] for p in client.get("/parts/", headers=admin).json()}
    assert libre["id"] not in ids and usado["id"] in ids


def test_borrar_un_adjunto(client, admin, make_user, make_ticket, upload):
    cli, _ = make_user()
    t = make_ticket(cli)["id"]
    adj = upload(cli, t).json()["adjunto"]["id"]
    otro = make_ticket(cli)["id"]
    assert client.delete(f"/tickets/{t}/attachments/{adj}", headers=cli).status_code == 403
    assert client.delete(f"/tickets/{otro}/attachments/{adj}", headers=admin).status_code == 404    # el de otro ticket
    assert client.delete(f"/tickets/{t}/attachments/{adj}", headers=admin).status_code == 204
    assert client.get(f"/tickets/{t}/attachments/{adj}/download", headers=admin).status_code == 404


def test_etiquetas(client, admin, make_user, make_ticket):
    e = client.post("/tags/", headers=admin, json={"nombre": "Rutas uno", "color": "#112233"}).json()
    f = client.post("/tags/", headers=admin, json={"nombre": "Rutas dos", "color": "#445566"}).json()
    assert client.post("/tags/", headers=admin, json={"nombre": "Rutas uno", "color": "#000000"}).status_code == 400
    t = make_ticket(make_user()[0])["id"]
    assert client.post(f"/tickets/{t}/tags", headers=admin, json={"tag_nombre": "Rutas uno"}).status_code == 200
    r = client.patch(f"/tags/{e['id']}", headers=admin, json={"nombre": "Rutas tres", "color": "#778899"})
    assert r.status_code == 200 and r.json() == {**e, "nombre": "Rutas tres", "color": "#778899"}
    assert client.patch(f"/tags/{f['id']}", headers=admin, json={"nombre": "Rutas tres", "color": "#000000"}).status_code == 400
    assert [x["nombre"] for x in client.get(f"/tickets/{t}", headers=admin).json()["tags"]] == ["Rutas tres"]
    for x in (e, f):
        assert client.delete(f"/tags/{x['id']}", headers=admin).status_code == 204
    assert client.get(f"/tickets/{t}", headers=admin).json()["tags"] == []
