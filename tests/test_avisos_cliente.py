"""A quién no le llegó el aviso, y quién lo llamó."""
import smtplib
import uuid
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.services import email, retiro
from backend.app.timeutils import utcnow
from test_email import cliente, smtp  # noqa: F401  (fixtures)
from test_recepcion import EQUIPO, _nuevo


def _avisos(client, admin, t):
    """[(de qué, qué pasó, texto)], del más viejo al más nuevo."""
    return [(e["campo"], e["valor_nuevo"], e["detalle"]) for e in reversed(client.get(f"/tickets/{t['id']}/history", headers=admin).json())
            if e["tipo_evento"] == "aviso_cliente"]


def _estado(client, admin, t, *estados):
    for e in estados:
        assert client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": e}).status_code == 200
    email.esperar_envios()


def _enviar_presupuesto(client, admin, t):
    url = f"/budget/tickets/{t['id']}/presupuesto"
    if client.get(url, headers=admin).status_code == 404:
        client.post(url, headers=admin, json={"items": [{"descripcion": "Mano de obra", "cantidad": 1, "costo_interno": 0, "precio_cliente": 1000}]})
    r = client.patch(url + "/estado", headers=admin, json={"estado": "enviado"})
    assert r.status_code == 200, r.text
    email.esperar_envios()


def _sin_mail(client, admin, **kw):
    r = client.post("/mostrador/ingreso", headers=admin, json={
        "cliente_nuevo": _nuevo(**kw), "ticket": {**EQUIPO, "numero_serie": f"AV-{uuid.uuid4().hex[:8]}"}})
    assert r.status_code == 200, r.text
    return r.json()


def _hace(tid, dias):
    with database.SessionLocal() as db:
        t = db.get(models.Ticket, tid)
        t.fecha_listo = t.retiro_ultimo_aviso = utcnow() - timedelta(days=dias)
        db.commit()
        retiro.revisar(db)
        db.refresh(t)
        n = t.retiro_recordatorios
    email.esperar_envios()
    return n


# ── Qué pasó con cada mail ───────────────────────────────────────────────────

def test_cada_mail_deja_una_sola_fila_con_el_resultado(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, _ = cliente
    t = make_ticket(h)
    _enviar_presupuesto(client, admin, t)
    _estado(client, admin, t, "Reparado")
    assert _hace(t["id"], 8) == 1
    assert _avisos(client, admin, t) == [("presupuesto", "enviado", "Presupuesto por mail: enviado"),
                                         ("retiro", "enviado", "Aviso de retiro por mail: enviado"),
                                         ("retiro", "enviado", "Recordatorio de retiro por mail: enviado")]
    assert "aviso_cliente" not in client.get(f"/tickets/{t['id']}/history", headers=h).text


def test_si_el_servidor_falla_queda_a_la_vista_sin_la_direccion(client, admin, smtp, cliente, make_ticket, monkeypatch):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)

    def rechaza(cfg, msg):
        try:
            raise smtplib.SMTPRecipientsRefused({mail: (550, f"no existe {mail}".encode())})
        except smtplib.SMTPRecipientsRefused:
            raise email.ErrorEmail(f"El servidor rechazó {mail}")
    monkeypatch.setattr(email, "_enviar_smtp", rechaza)
    _estado(client, admin, t, "Reparado")
    assert _hace(t["id"], 8) == 1                                 # se sabe después, en su hilo: ya estaba contado
    fallos = _avisos(client, admin, t)
    assert [a[1] for a in fallos] == ["fallo", "fallo"]
    assert fallos[0][2] == "Aviso de retiro por mail: falló (SMTPRecipientsRefused 550)" and mail not in str(fallos)


def test_nace_en_cola_por_si_el_sistema_se_cierra(client, admin, smtp, cliente, make_ticket, monkeypatch):  # noqa: F811
    monkeypatch.setattr(email._executor, "submit", lambda *a: type("F", (), {"result": lambda *a, **k: None})())
    t = make_ticket(cliente[0])
    _estado(client, admin, t, "Reparado")
    assert [a[1:] for a in _avisos(client, admin, t)] == [("en_cola", "Aviso de retiro por mail: en cola")]


def test_sin_mail_o_deshabilitado_se_anota_una_vez_y_no_suma_recordatorios(client, admin, smtp):  # noqa: F811
    t = _sin_mail(client, admin)
    _enviar_presupuesto(client, admin, t)
    _estado(client, admin, t, "Reparado")
    assert _hace(t["id"], 8) == 0 and _hace(t["id"], 15) == 0
    assert [a[:2] for a in _avisos(client, admin, t)] == [("presupuesto", "sin_mail"), ("retiro", "sin_mail")]
    d = _sin_mail(client, admin, email=f"d{uuid.uuid4().hex[:6]}@test.com")
    client.patch(f"/users/{d['usuario_id']}", headers=admin, json={"activo": False})
    _estado(client, admin, d, "Reparado")
    assert [a[1] for a in _avisos(client, admin, d)] == ["deshabilitado"]


def test_con_los_mails_apagados_no_se_llena_el_historial(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0])
    _enviar_presupuesto(client, admin, t)
    _estado(client, admin, t, "Reparado")
    assert _hace(t["id"], 8) == 0
    assert _avisos(client, admin, t) == []


def test_con_el_aviso_de_retiro_apagado_sale_el_comun_y_cuenta(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": False})
    try:
        t = make_ticket(cliente[0])
        _estado(client, admin, t, "En reparación", "Reparado")
        assert [a[:2] for a in _avisos(client, admin, t)] == [("retiro", "enviado")]
        assert client.get(f"/tickets/{t['id']}/aviso", headers=admin).json()["motivo"] is None
    finally:
        client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": True})


# ── «Avisale vos» ────────────────────────────────────────────────────────────

def test_dice_por_que_no_le_va_a_llegar(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    ver = lambda t: client.get(f"/tickets/{t['id']}/aviso", headers=admin).json()  # noqa: E731
    t = _sin_mail(client, admin)
    assert ver(t)["de_que"] is None                               # recién ingresado: no hay nada que avisar
    _enviar_presupuesto(client, admin, t)
    assert (ver(t)["de_que"], ver(t)["motivo"]) == ("presupuesto", "No tiene mail")
    assert ver(t)["telefono"] == t["usuario_telefono"]
    con = make_ticket(cliente[0])
    _estado(client, admin, con, "Reparado")
    assert (ver(con)["de_que"], ver(con)["motivo"]) == ("retiro", None)
    client.patch(f"/users/{con['usuario_id']}", headers=admin, json={"activo": False})
    assert ver(con)["motivo"] == "Tiene la cuenta deshabilitada"
    client.patch(f"/users/{con['usuario_id']}", headers=admin, json={"activo": True})
    for cambio, motivo in (({"smtp_remitente": ""}, "Falta configurar el servidor de mail"),
                           ({"smtp_host": ""}, "Falta configurar el servidor de mail"),
                           ({"email_cliente_retiro": False, "email_cliente_estado": False}, "Ese aviso por mail está apagado"),
                           ({"email_activo": False}, "Los mails están apagados")):
        client.put("/config/ajustes", headers=admin, json=cambio)
        assert ver(con)["motivo"] == motivo
    client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": True, "email_cliente_estado": True})


# ── «Ya le avisé» ────────────────────────────────────────────────────────────

def _fila(client, admin, ruta, t):
    return next(p for p in client.get(f"/tickets/{ruta}/pendientes", headers=admin).json() if p["id"] == t["id"])


def _ya_le_avise(client, h, t, canal):
    return client.post(f"/tickets/{t['id']}/aviso", headers=h, json={"canal": canal})


def test_ya_le_avise_queda_en_la_fila_hasta_que_haya_algo_nuevo(client, admin, make_user):
    tec, u = make_user(rol="tecnico")
    t = _sin_mail(client, admin)
    assert _ya_le_avise(client, tec, t, "telefono").status_code == 400                       # no hay nada que avisar
    _enviar_presupuesto(client, admin, t)
    assert _fila(client, admin, "presupuestos", t)["avisado"] is None
    r = _ya_le_avise(client, tec, t, "telefono")
    assert r.status_code == 200 and r.json()["avisado"]["canal"] == "telefono" and r.json()["avisado"]["usuario"] == u["nombre"]
    assert _fila(client, admin, "presupuestos", t)["avisado"]["canal"] == "telefono"
    # Reenviado: el aviso era del anterior
    client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "borrador"})
    _enviar_presupuesto(client, admin, t)
    assert _fila(client, admin, "presupuestos", t)["avisado"] is None
    _ya_le_avise(client, admin, t, "whatsapp")
    _estado(client, admin, t, "Reparado")
    assert _fila(client, admin, "retiro", t)["avisado"] is None
    _ya_le_avise(client, tec, t, "en_persona")
    _ya_le_avise(client, tec, t, "no_atiende")                    # vale lo último
    assert _fila(client, admin, "retiro", t)["avisado"]["canal"] == "no_atiende"
    assert [a[:2] for a in _avisos(client, admin, t)] == [("presupuesto", "telefono"), ("presupuesto", "whatsapp"),
                                                          ("retiro", "en_persona"), ("retiro", "no_atiende")]


def test_solo_el_taller_lo_anota_y_con_un_canal_conocido(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    _estado(client, admin, t, "Reparado")
    assert _ya_le_avise(client, h, t, "telefono").status_code == 403
    assert client.get(f"/tickets/{t['id']}/aviso", headers=h).status_code == 403
    assert _ya_le_avise(client, admin, t, "paloma").status_code == 422


def test_el_llamalo_dice_el_ultimo_contacto(client, admin, smtp):  # noqa: F811
    t = _sin_mail(client, admin, nombre=f"Llamado {uuid.uuid4().hex[:5]}")
    _estado(client, admin, t, "Reparado")
    with database.SessionLocal() as db:                           # quedó listo hace 85 días y se lo llamó hoy
        db.get(models.Ticket, t["id"]).fecha_listo = utcnow() - timedelta(days=85)
        db.get(models.Ticket, t["id"]).retiro_ultimo_aviso = utcnow() - timedelta(days=30)
        db.commit()
    _ya_le_avise(client, admin, t, "no_atiende")
    with database.SessionLocal() as db:
        retiro.revisar(db)
    [aviso] = [n for n in client.get("/notifications/", headers=admin).json() if t["usuario_nombre"] in n["titulo"]]
    assert "no atendió" in aviso["mensaje"]
