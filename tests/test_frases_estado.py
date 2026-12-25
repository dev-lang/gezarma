"""Cada aviso de estado dice qué pasa y si hay que hacer algo."""
import uuid

import pytest

from backend.app import ajustes, database, idiomas, models
from backend.app.services import email, frases_estado
from test_email import cliente, smtp  # noqa: F401  (fixtures)

NADA, POR_RESPONDER = "Por ahora no tenés que hacer nada.", "Tenés un presupuesto por responder."


def _estado(client, admin, t, estado):
    r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": estado})
    assert r.status_code == 200, r.text
    email.esperar_envios()


def _publico(client, t, serie):
    return client.get("/public/seguimiento", params={"rma": t["numero_rma"], "serie": serie}).json()


def _presupuesto_enviado(client, admin, t):
    url = f"/budget/tickets/{t['id']}/presupuesto"
    client.post(url, headers=admin, json={"items": [{"descripcion": "Mano de obra", "cantidad": 1, "costo_interno": 0, "precio_cliente": 1000}]})
    assert client.patch(url + "/estado", headers=admin, json={"estado": "enviado"}).status_code == 200
    email.esperar_envios()


def _texto(m):
    return m.get_body(("plain",)).get_content()


def test_cada_estado_de_fabrica_tiene_su_frase_en_los_cuatro_idiomas():
    assert set(frases_estado.FRASES) == {e.value for e in models.TicketStatus}
    for partes in frases_estado.FRASES.values():
        for parte in filter(None, (*partes, POR_RESPONDER)):
            assert idiomas.tr(parte, "en") != parte and idiomas.tr(parte, "pt-BR") != parte
            assert "tenés" not in idiomas.tr(parte, "es-ES") and "retir" not in idiomas.tr(parte, "es-ES")
    assert not any("repar" in x for x in frases_estado.FRASES["Cerrado"] if x)


def test_el_mail_y_el_seguimiento_dicen_que_pasa_y_que_hacer(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="FRA-1")
    assert _publico(client, t, "FRA-1")["estado"]["frase"] == list(frases_estado.FRASES["Nuevo"])
    _estado(client, admin, t, "Aprobado para RMA")
    m = _texto(smtp.para(mail)[-1])
    assert "Esto no aprueba ningún gasto." in m and "cambió de estado" not in m and t["numero_rma"] in m and "Notebook X" in m
    pub = _publico(client, t, "FRA-1")
    assert "Esto no aprueba ningún gasto." in pub["estado"]["frase"][0]
    assert not any("frase" in paso["estado"] for paso in pub["historial"])      # solo bajo el estado de hoy


def test_con_un_presupuesto_sin_responder_no_dice_que_no_haga_nada(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="FRA-2")
    _estado(client, admin, t, "Equipo recibido")
    assert NADA in _texto(smtp.para(mail)[-1]) and _publico(client, t, "FRA-2")["estado"]["frase"][1] == NADA
    _presupuesto_enviado(client, admin, t)
    assert _publico(client, t, "FRA-2")["estado"]["frase"][1] == POR_RESPONDER
    _estado(client, admin, t, "En diagnóstico")
    m = _texto(smtp.para(mail)[-1])
    assert POR_RESPONDER in m and NADA not in m and "Estamos buscando la falla." in m
    _estado(client, admin, t, "Cancelado")                        # en un estado final no se reemplaza
    m = _texto(smtp.para(mail)[-1])
    assert "Cerramos este ticket sin reparación." in m and "comunicate para retirarlo" in m and POR_RESPONDER not in m
    assert POR_RESPONDER not in _publico(client, t, "FRA-2")["estado"]["frase"]


def test_un_estado_propio_o_con_otro_nombre_sigue_con_la_frase_de_siempre(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="FRA-3")
    propio = f"Propio {uuid.uuid4().hex[:5]}"
    client.post("/config/estados", headers=admin, json={"valor": propio, "etiqueta": propio, "color": "#112233", "orden": 40, "activo": True, "es_final": False})
    _estado(client, admin, t, propio)
    assert "cambió de estado: ahora está" in _texto(smtp.para(mail)[-1]) and _publico(client, t, "FRA-3")["estado"]["frase"] is None
    with database.SessionLocal() as db:
        db.query(models.TicketStatusConfig).filter_by(valor="En diagnóstico").update({"etiqueta": "En el laboratorio"})
        db.commit()
    try:
        _estado(client, admin, t, "En diagnóstico")
        assert "ahora está «En el laboratorio»" in _texto(smtp.para(mail)[-1])
        assert _publico(client, t, "FRA-3")["estado"]["frase"] is None
    finally:
        with database.SessionLocal() as db:
            db.query(models.TicketStatusConfig).filter_by(valor="En diagnóstico").update({"etiqueta": "En diagnóstico"})
            db.commit()


@pytest.mark.parametrize("politica", [None, "Pasados {dias} días cobramos la guarda."])
def test_el_plazo_de_retiro_se_dice_una_sola_vez(client, admin, smtp, cliente, make_ticket, politica):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="FRA-4")
    if politica:
        client.put("/config/ajustes", headers=admin, json={"retiro_politica": politica})
    try:
        _estado(client, admin, t, "Reparado")
        pub = _publico(client, t, "FRA-4")
        orden = client.get(f"/tickets/{t['id']}/documentos/ingreso?formato=html", headers=admin).text
    finally:
        client.put("/config/ajustes", headers=admin, json={"retiro_politica": ajustes.DEFS["retiro_politica"]["default"]})
    m = _texto(smtp.para(mail)[-1])
    assert pub["estado"]["frase"] is None                         # ya está el bloque de retiro
    assert "Podés retirarlo hasta el" in m and "90 días" in orden
    esperado = "Pasados 90 días cobramos la guarda." if politica else "Pasado ese plazo se aplica la política de guarda del taller."
    assert esperado in m and pub["retiro"]["politica"] == esperado and ("90 días" in m) is bool(politica)
