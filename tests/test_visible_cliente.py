"""Qué recibe un cliente con cuenta. Una sola prueba arma un ticket con todo lo interno y pide
TODAS las rutas GET que la app le contesta: si en alguna aparece un dato del taller, falla."""
import re
import uuid

import pytest

from backend.app import models
from backend.app.main import app

# Los tipos de evento que son solo del taller. Uno nuevo tiene que ir acá o en
# models.EVENTOS_VISIBLES_CLIENTE: así nadie lo publica (ni lo esconde) sin decidirlo.
INTERNOS = {"nota_interna", "tag_agregado", "tag_eliminado", "tag_editado", "campo_editado", "ticket_clonado",
            "ticket_relacionado", "ticket_desasociado", "tiempo_editado", "ubicacion_cambiada", "envio_externo",
            "presupuesto_creado", "presupuesto_modificado", "presupuesto_nota", "telefono_corregido",
            "aviso_cliente"}


def test_cada_tipo_de_evento_esta_clasificado():
    visibles = {t.value for t in models.EVENTOS_VISIBLES_CLIENTE}
    todos = {t.value for t in models.EventoHistorial}
    assert not visibles & INTERNOS
    assert todos == visibles | INTERNOS, "Falta decidir si el cliente ve: %s" % (todos - visibles - INTERNOS)


def test_no_se_puede_anotar_un_evento_desconocido():
    from backend.app.services.ticket_service import log_event
    with pytest.raises(ValueError):
        log_event(None, 1, 1, "inventado")


@pytest.fixture
def cargado(client, admin, make_user, make_ticket):
    """Un ticket del cliente con ubicación, etiqueta, envío, nota interna, costo, diagnóstico
    corregido, horas y vínculo con un ticket de otra persona."""
    h, u = make_user()
    otro, _ = make_user()
    t = make_ticket(h, serie="VIS-1")
    ajeno = make_ticket(otro, serie="VIS-2")
    tid = t["id"]

    def ok(r):
        assert r.status_code in (200, 201), r.text
        return r.json()
    x = uuid.uuid4().hex[:6]     # los nombres de ubicaciones y etiquetas son únicos
    ub = ok(client.post("/ubicaciones", headers=admin, json={"nombre": f"EstanteSecreto{x}"}))
    ok(client.put(f"/tickets/{tid}/ubicacion", headers=admin, json={"ubicacion_id": ub["id"]}))
    tag_id = ok(client.post("/tags/", headers=admin, json={"nombre": f"EtiquetaSecreta{x}", "color": "#112233"}))["id"]
    ok(client.post(f"/tickets/{tid}/tags", headers=admin, json={"tag_nombre": f"EtiquetaSecreta{x}"}))
    ok(client.post(f"/tickets/{tid}/comments", headers=admin, json={"comentario": "NotaSecreta", "is_internal": True}))
    ok(client.put(f"/tickets/{tid}/diagnostic", headers=admin, json={"diagnostico": "DiagnosticoViejoSecreto"}))
    ok(client.put(f"/tickets/{tid}/diagnostic", headers=admin, json={"diagnostico": "Fuente en corto"}))
    ok(client.patch(f"/tickets/{tid}/relation", headers=admin, json={"ticket_relacionado_id": ajeno["id"]}))
    ok(client.post(f"/budget/tickets/{tid}/presupuesto", headers=admin, json={
        "items": [{"descripcion": "Fuente", "cantidad": 1, "costo_interno": 98765, "precio_cliente": 120000}]}))
    ok(client.patch(f"/budget/tickets/{tid}/presupuesto/estado", headers=admin, json={"estado": "enviado"}))
    env = ok(client.post(f"/tickets/{tid}/envios", headers=admin, json={
        "destino": "FabricanteSecreto", "numero_caso": "CasoSecreto", "guia": "GuiaSecreta"}))
    ok(client.post(f"/envios/{env['id']}/recepcion", headers=admin, json={
        "resultado": "sin_falla", "comprobante": "ComprobanteSecreto"}))
    return {"h": h, "id": tid, "tag_id": tag_id, "ubicacion_id": ub["id"], "ajeno": ajeno,
            "secretos": ["EstanteSecreto", "EtiquetaSecreta", "NotaSecreta", "DiagnosticoViejoSecreto", "FabricanteSecreto",
                         "CasoSecreto", "GuiaSecreta", "ComprobanteSecreto", "98765", ajeno["numero_rma"]]}


def _gets():
    return [ruta for ruta, metodos in app.openapi()["paths"].items() if "get" in metodos]


def test_ninguna_ruta_le_da_datos_internos_al_cliente(client, cargado):
    tid, vistas = cargado["id"], []
    for ruta in _gets():
        url = re.sub(r"\{(ticket_id|tid|id)(:\w+)?\}", str(tid), ruta)
        if "{" in url:
            url = re.sub(r"\{tipo(:\w+)?\}", "ingreso", url)
        if "{" in url:
            continue
        r = client.get(url, headers=cargado["h"], params={"q": "VIS-1", "formato": "html"})
        if r.status_code != 200:
            continue
        vistas.append(ruta)
        encontrados = [s for s in cargado["secretos"] if s in r.text]
        assert not encontrados, f"{ruta} le muestra al cliente: {encontrados}"
    # Que de verdad se hayan recorrido las que importan
    for esperada in ("/tickets/", "/tickets/{ticket_id}", "/tickets/{ticket_id}/history", "/tickets/{ticket_id}/comments/",
                     "/tickets/search/global", "/portal/equipos", "/budget/tickets/{ticket_id}/presupuesto"):
        assert esperada in vistas, esperada


def test_el_historial_del_cliente_se_entiende(client, admin, cargado):
    hist = client.get(f"/tickets/{cargado['id']}/history", headers=cargado["h"]).json()
    tipos = {e["tipo_evento"] for e in hist}
    assert tipos <= {t.value for t in models.EVENTOS_VISIBLES_CLIENTE}
    assert {"cambio_estado", "presupuesto_estado"} <= tipos
    estados = [e for e in hist if e["tipo_evento"] == "cambio_estado"]
    assert all(e["estado_nuevo"] and e["detalle"] is None for e in estados)
    # El taller sigue viendo todo, con su texto
    taller = client.get(f"/tickets/{cargado['id']}/history", headers=admin).json()
    texto = " ".join(e["detalle"] or "" for e in taller)
    assert "FabricanteSecreto" in texto and "NotaSecreta" in texto
    assert {"envio_externo", "ubicacion_cambiada", "tag_agregado", "nota_interna", "presupuesto_creado"} <= {
        e["tipo_evento"] for e in taller}


def test_filtrar_por_datos_internos_no_le_cambia_el_resultado(client, admin, cargado):
    h, todos = cargado["h"], None
    for qs in ("", "etiqueta=%s" % cargado["tag_id"], "etiqueta=999999", "ubicacion=%s" % cargado["ubicacion_id"],
               "ubicacion=999999", "rapido=fuera", "rapido=sin_asignar"):
        ids = [t["id"] for t in client.get("/tickets/?" + qs, headers=h).json()]
        todos = todos or ids
        assert ids == todos == [cargado["id"]], qs
    assert client.get("/tickets/?etiqueta=999999", headers=admin).json() == []


def test_un_vinculo_con_un_ticket_propio_si_se_ve(client, admin, make_user, make_ticket):
    h, _ = make_user()
    a, b = make_ticket(h, serie="VIN-1"), make_ticket(h, serie="VIN-2")
    client.patch(f"/tickets/{a['id']}/relation", headers=admin, json={"ticket_relacionado_id": b["id"]})
    assert client.get(f"/tickets/{a['id']}", headers=h).json()["rma_relacionado"] == b["numero_rma"]


def test_catalogos_del_taller(client, admin, make_user):
    cliente, _ = make_user()
    tecnico, _ = make_user("tecnico")
    for ruta in ("/tags/", "/config/plantillas"):
        assert client.get(ruta, headers=cliente).status_code == 403
        assert client.get(ruta, headers=tecnico).status_code == 200
