"""Mensajes al cliente que decían algo que no era: el que rechazó el presupuesto, el ticket
ya terminado, el plazo vencido y el PDF que no se puede armar."""
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.services import documentos, email, retiro
from backend.app.timeutils import utcnow
from test_email import cliente, smtp  # noqa: F401  (fixtures)

FRASE = "Podés pasar a buscarlo; no se hizo la reparación."


def _presupuesto(client, admin, h, t, estado):
    url = f"/budget/tickets/{t['id']}/presupuesto"
    client.post(url, headers=admin, json={"items": [{"descripcion": "Placa", "precio_cliente": 1000}]})
    assert client.patch(url + "/estado", headers=admin, json={"estado": "enviado"}).status_code == 200
    if estado != "enviado":
        assert client.patch(url + "/estado", headers=h, json={"estado": estado, "version": 2}).status_code == 200
    email.esperar_envios()


def _estado(client, admin, t, estado):
    r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": estado})
    assert r.status_code == 200, r.text
    email.esperar_envios()


def _publico(client, t, serie):
    return client.get("/public/seguimiento", params={"rma": t["numero_rma"], "serie": serie}).json()


def _texto(m):
    return m.get_body(("plain",)).get_content()


def _notifs(client, h, t):
    return [n for n in client.get("/notifications/", headers=h).json()
            if n["ticket_id"] == t["id"] and n["tipo"] == "cambio_estado"]


def _hace_dias(tid, dias):
    with database.SessionLocal() as db:
        t = db.get(models.Ticket, tid)
        t.fecha_listo = t.retiro_ultimo_aviso = utcnow() - timedelta(days=dias)
        db.commit()


def test_el_que_rechazo_lee_en_todos_lados_que_no_se_reparo(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="REC-1")
    _presupuesto(client, admin, h, t, "rechazado")
    _estado(client, admin, t, "Reparado")
    m = smtp.para(mail)[-1]
    assert m["Subject"].startswith("Para pasar a buscar, sin reparar: ") and t["numero_rma"] in m["Subject"]
    assert FRASE in _texto(m) and "listo para retirar" not in _texto(m) and "Reparado" not in _texto(m)
    ns = _notifs(client, h, t)
    assert len(ns) == 1 and "sin reparar" in ns[0]["titulo"] and FRASE in ns[0]["mensaje"]
    pub = _publico(client, t, "REC-1")
    assert pub["retiro"]["sin_reparar"] is True
    assert pub["estado"]["etiqueta"] == pub["historial"][-1]["estado"]["etiqueta"] == "Listo para retirar"
    fila = next(p for p in client.get("/tickets/retiro/pendientes", headers=admin).json() if p["id"] == t["id"])
    assert fila["sin_reparar"] is True
    _hace_dias(t["id"], 8)
    with database.SessionLocal() as db:
        retiro.revisar(db)
    email.esperar_envios()
    assert "Te recordamos" in _texto(smtp.para(mail)[-1]) and FRASE in _texto(smtp.para(mail)[-1])
    assert smtp.para(mail)[-1]["Subject"].startswith("Para pasar a buscar, sin reparar: ")
    ns = [n for n in _notifs(client, h, t) if "te espera" in n["titulo"]]
    assert len(ns) == 1 and FRASE in ns[0]["mensaje"]
    _hace_dias(t["id"], 85)                                       # el último, también
    with database.SessionLocal() as db:
        db.query(models.Ticket).filter_by(id=t["id"]).update({"retiro_ultimo_aviso": utcnow() - timedelta(days=30)})
        db.commit()
        retiro.revisar(db)
    email.esperar_envios()
    assert FRASE in _texto(smtp.para(mail)[-1])
    ns = [n for n in _notifs(client, h, t) if "Último recordatorio" in n["mensaje"]]
    assert len(ns) == 1 and "no se hizo la reparación" in ns[0]["mensaje"].lower()


def test_con_el_aviso_de_retiro_apagado_el_mail_de_estado_tambien_lo_dice(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)
    _presupuesto(client, admin, h, t, "rechazado")
    client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": False, "email_cliente_estado": True})
    try:
        _estado(client, admin, t, "Reparado")
    finally:
        client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": True})
    m = smtp.para(mail)[-1]
    assert m["Subject"].startswith("Para pasar a buscar, sin reparar: ") and t["numero_rma"] in m["Subject"]
    assert FRASE in _texto(m) and "cambió de estado" not in _texto(m) and "Reparado" not in _texto(m)


@pytest.mark.parametrize("presupuesto", [None, "aprobado"])
def test_el_reparado_recibe_lo_de_siempre_y_una_sola_vez(client, admin, make_user, make_ticket, presupuesto):
    h, _ = make_user()
    tec, datos = make_user("tecnico")
    t = make_ticket(h, serie="REC-2")
    client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": datos["id"]})
    if presupuesto:
        _presupuesto(client, admin, h, t, presupuesto)
    _estado(client, admin, t, "Reparado")
    ns = _notifs(client, h, t)
    assert [n["titulo"] for n in ns] == [f"Listo para retirar: {t['numero_rma']}"]
    assert any("Reparado" in n["mensaje"] for n in _notifs(client, tec, t))      # el técnico recibe la suya
    pub = _publico(client, t, "REC-2")
    assert pub["retiro"]["sin_reparar"] is False and pub["estado"]["etiqueta"] == "Reparado"


@pytest.mark.parametrize("final", ["Cancelado", "Cerrado"])
def test_un_ticket_terminado_no_espera_respuesta_del_presupuesto(client, admin, make_user, make_ticket, final):
    h, _ = make_user()
    t = make_ticket(h, serie="REC-3")
    _presupuesto(client, admin, h, t, "enviado")
    pend = lambda: [p["id"] for p in client.get("/tickets/presupuestos/pendientes", headers=admin).json()]  # noqa: E731
    portal = lambda: [p["tipo"] for p in client.get("/portal/equipos", headers=h).json()["pendientes"]]      # noqa: E731
    assert _publico(client, t, "REC-3")["presupuesto_pendiente"] and t["id"] in pend() and "presupuesto" in portal()
    _estado(client, admin, t, final)
    assert not _publico(client, t, "REC-3")["presupuesto_pendiente"]
    assert t["id"] not in pend() and "presupuesto" not in portal()


def test_el_seguimiento_dice_si_vencio_el_plazo(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h, serie="REC-4")
    _estado(client, admin, t, "Reparado")
    assert _publico(client, t, "REC-4")["retiro"]["vencido"] is False
    _hace_dias(t["id"], 91)
    assert _publico(client, t, "REC-4")["retiro"]["vencido"] is True


def test_si_falla_el_pdf_el_mail_sale_igual(client, admin, smtp, cliente, make_ticket, monkeypatch):  # noqa: F811
    h, mail = cliente

    def romper(*a, **k):
        raise RuntimeError("No se pudo generar el PDF")
    monkeypatch.setattr(documentos, "generar_pdf", romper)
    client.put("/config/ajustes", headers=admin, json={"email_adjuntar_pdf": True})
    t = make_ticket(h)
    _presupuesto(client, admin, h, t, "enviado")
    email.esperar_envios()
    m = smtp.para(mail)[-1]
    assert m["Subject"].startswith("Presupuesto para aprobar: ") and "1.000,00" in _texto(m)
    assert "adjuntamos" not in _texto(m) and list(m.iter_attachments()) == []
    client.put(f"/tickets/{t['id']}/shipping", headers=admin, json={"empresa_transporte": "Andreani", "tracking_number": "AN1"})
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Enviado al cliente"})
    email.esperar_envios()
    m = smtp.para(mail)[-1]
    assert "Andreani" in _texto(m) and "adjuntamos" not in _texto(m)


def test_estados_finales_son_los_marcados_mas_cerrado_y_cancelado(client, admin):
    from backend.app.services import estados
    r = client.post("/config/estados", headers=admin, json={"valor": "Donado", "etiqueta": "Donado", "color": "#16a34a",
                                                            "orden": 30, "activo": True, "es_final": True})
    assert r.status_code in (200, 201), r.text
    with database.SessionLocal() as db:
        assert {"Donado", "Cerrado", "Cancelado"} <= estados.finales(db) and "Reparado" not in estados.finales(db)
