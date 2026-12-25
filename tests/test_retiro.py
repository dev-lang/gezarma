"""Equipos listos para retirar: aviso al cliente, recordatorios y plazo de guarda."""
import uuid
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.services import email, retiro
from backend.app.timeutils import utc_to_local, utcnow
from test_email import cliente, smtp  # noqa: F401  (fixtures)


def _mover_listo(ticket_id, dias):
    """Simula que el equipo está listo desde hace `dias` días (y el último aviso también)."""
    db = database.SessionLocal()
    try:
        t = db.get(models.Ticket, ticket_id)
        t.fecha_listo = t.retiro_ultimo_aviso = utcnow() - timedelta(days=dias)
        db.commit()
    finally:
        db.close()


def _revisar():
    db = database.SessionLocal()
    try:
        return retiro.revisar(db)
    finally:
        db.close()
        email.esperar_envios()


def _listo(client, admin, t):
    r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Reparado"})
    assert r.status_code == 200, r.text


def test_al_quedar_listo_se_avisa_con_el_plazo(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="RET-1")
    _listo(client, admin, t)
    email.esperar_envios()
    m = smtp.para(mail)[-1]
    assert m["Subject"].startswith("Listo para retirar: ")
    cuerpo = m.get_body(("plain",)).get_content()
    assert "Podés retirarlo hasta el" in cuerpo and "Pasado ese plazo" in cuerpo and "90 días" not in cuerpo
    # Solo ese mail (no además el genérico de cambio de estado)
    assert sum(1 for x in smtp.para(mail) if t["numero_rma"] in x["Subject"]) == 1
    # Notificación dentro del sistema, seguimiento público y panel del taller
    assert any("Listo para retirar" in n["titulo"] for n in client.get("/notifications/", headers=h).json())
    pub = client.get("/public/seguimiento", params={"rma": t["numero_rma"], "serie": "RET-1"}).json()
    assert pub["retiro"] and pub["retiro"]["politica"].startswith("Pasado ese plazo")
    pend = [p for p in client.get("/tickets/retiro/pendientes", headers=admin).json() if p["id"] == t["id"]]
    assert pend and pend[0]["vencido"] is False and pend[0]["dias_restantes"] in (89, 90)


def test_recordatorios_y_aviso_de_plazo_vencido(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="RET-2")
    _listo(client, admin, t)
    email.esperar_envios()
    antes = len(smtp.para(mail))
    _revisar()                                   # recién avisado: nada
    assert len(smtp.para(mail)) == antes
    _mover_listo(t["id"], 8)                     # pasó más de una semana
    _revisar()
    assert smtp.para(mail)[-1]["Subject"].startswith("Tu equipo te espera: ")
    _revisar()                                   # el recordatorio no se repite enseguida
    assert len(smtp.para(mail)) == antes + 1
    _mover_listo(t["id"], 91)                    # venció el plazo de guarda
    _revisar(); _revisar()
    avisos_admin = [n for n in client.get("/notifications/", headers=admin).json()
                    if n["titulo"] == f"Sin retirar: {t['numero_rma']}"]
    assert len(avisos_admin) == 1               # una sola vez
    assert len(smtp.para(mail)) == antes + 1    # vencido: ya no se le recuerda al cliente
    pend = next(p for p in client.get("/tickets/retiro/pendientes", headers=admin).json() if p["id"] == t["id"])
    assert pend["vencido"] is True


def test_al_retirarlo_deja_de_estar_pendiente(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    _listo(client, admin, t)
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Cerrado"})
    assert t["id"] not in [p["id"] for p in client.get("/tickets/retiro/pendientes", headers=admin).json()]
    pub = client.get("/public/seguimiento", params={"rma": t["numero_rma"], "serie": "SN1"}).json()
    assert pub["retiro"] is None


def test_estado_y_plazo_configurables(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Esperando repuestos", "retiro_dias_guarda": 30})
    try:
        _listo(client, admin, t)   # Reparado ya no es el estado de retiro
        assert t["id"] not in [p["id"] for p in client.get("/tickets/retiro/pendientes", headers=admin).json()]
        client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Esperando repuestos"})
        p = next(p for p in client.get("/tickets/retiro/pendientes", headers=admin).json() if p["id"] == t["id"])
        assert p["dias_restantes"] in (29, 30)
        assert client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Cerrado"}).status_code == 400
    finally:
        client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Reparado", "retiro_dias_guarda": 90})


def test_la_politica_sale_en_los_comprobantes(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    r = client.get(f"/tickets/{t['id']}/documentos/ingreso?formato=html", headers=admin)
    assert "dentro de los 90 días" in r.text
    r = client.get(f"/tickets/{t['id']}/documentos/ticket_ingreso?formato=html", headers=admin)
    assert "dentro de los 90 días" in r.text


def test_solo_el_taller_ve_los_pendientes(client, make_user):
    h, _ = make_user()
    assert client.get("/tickets/retiro/pendientes", headers=h).status_code == 403


# ── Ya firmó que se lo llevó ─────────────────────────────────────────────────
def _firmar(client, admin, t):
    from test_recepcion import firma_png
    r = client.put(f"/tickets/{t['id']}/firmas/entrega", headers=admin, json={"imagen": firma_png(), "aclaracion": "Ana"})
    assert r.status_code == 200, r.text


def _fecha_firma(tid, dias):
    with database.SessionLocal() as db:
        db.query(models.Firma).filter_by(ticket_id=tid, momento="entrega").update({"fecha": utcnow() - timedelta(days=dias)})
        db.commit()


def test_quien_firmo_la_entrega_no_recibe_mas_recordatorios(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="RET-F")
    fila = lambda: next(p for p in client.get("/tickets/retiro/pendientes", headers=admin).json() if p["id"] == t["id"])  # noqa: E731
    _listo(client, admin, t)
    assert fila()["firmado"] is False
    _firmar(client, admin, t)
    email.esperar_envios()
    antes = len(smtp.para(mail))
    _mover_listo(t["id"], 8)                     # listo hace 8 días y firmó hoy: ya se lo llevó
    _revisar()
    assert len(smtp.para(mail)) == antes
    _mover_listo(t["id"], 91)                    # tampoco se avisa «Sin retirar» al taller
    _revisar()
    assert not [n for n in client.get("/notifications/", headers=admin).json()
                if n["ticket_id"] == t["id"] and "Sin retirar" in n["titulo"]]
    assert fila()["firmado"] is True             # sigue a la vista: falta cerrarlo
    # Vuelve a entrar y queda listo otra vez: la firma es de la vez anterior
    _fecha_firma(t["id"], 30)
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En reparación"})
    _listo(client, admin, t)
    email.esperar_envios()
    antes = len(smtp.para(mail))
    _mover_listo(t["id"], 8)
    assert fila()["firmado"] is False
    _revisar()
    assert len(smtp.para(mail)) == antes + 1


# ── Tope de recordatorios y «llamalo antes de que venza» ─────────────────────
def _correr(tid, dias, cada_horas=6):
    """Pasa el tiempo desde que quedó listo: una revisión cada tantas horas, como la tarea periódica."""
    with database.SessionLocal() as db:
        inicio = db.get(models.Ticket, tid).fecha_listo
    for h in range(cada_horas, dias * 24, cada_horas):
        with database.SessionLocal() as db:
            retiro.revisar(db, ahora=inicio + timedelta(hours=h, minutes=1))
    email.esperar_envios()
    return inicio


@pytest.fixture
def solo_este(client, admin):
    """Los listos de otras pruebas no reciben nada: el tiempo corre solo para los de esta."""
    with database.SessionLocal() as db:
        db.query(models.Ticket).filter(models.Ticket.fecha_listo.isnot(None)).update({"fecha_listo": None})
        db.commit()
    yield lambda **cambios: client.put("/config/ajustes", headers=admin, json=cambios)
    client.put("/config/ajustes", headers=admin, json={"retiro_recordatorio_dias": 7, "retiro_recordatorio_max": 3,
                                                       "retiro_dias_guarda": 90, "email_cliente_retiro": True})


def _recordatorios(smtp, mail):  # noqa: F811
    return [m for m in smtp.para(mail) if m["Subject"].startswith("Tu equipo te espera")]


def _notif(client, h, texto):
    return [n for n in client.get("/notifications/", headers=h, params={"limit": 200}).json() if texto in n["titulo"]]


def test_en_noventa_dias_son_cuatro_recordatorios(client, admin, smtp, cliente, make_ticket, solo_este):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="TOPE-1")
    _listo(client, admin, t)
    vence = _correr(t["id"], 90) + timedelta(days=90)
    mails = _recordatorios(smtp, mail)
    assert len(mails) == 4 and len(_notif(client, h, "te espera")) == 4
    ultimo = mails[-1].get_body(("plain",)).get_content()
    assert "último recordatorio" in ultimo.lower() and utc_to_local(vence).strftime("%d/%m/%Y") in ultimo
    assert "último recordatorio" not in mails[-2].get_body(("plain",)).get_content().lower()
    assert not _notif(client, admin, f"Llamalo antes del {utc_to_local(vence):%d/%m}")      # se le pudo escribir


def test_quien_ya_recibio_varios_recibe_solo_el_final(client, admin, smtp, cliente, make_ticket, solo_este):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)
    _listo(client, admin, t)
    with database.SessionLocal() as db:
        db.get(models.Ticket, t["id"]).retiro_recordatorios = 5
        db.commit()
    _correr(t["id"], 90)
    assert len(_recordatorios(smtp, mail)) == 1


@pytest.mark.parametrize("plazo, cuantos", [(10, 1), (5, 0), (7, 0)])
def test_con_un_plazo_corto_no_se_amontonan(client, admin, smtp, cliente, make_ticket, solo_este, plazo, cuantos):  # noqa: F811
    solo_este(retiro_dias_guarda=plazo)
    h, mail = cliente
    t = make_ticket(h)
    _listo(client, admin, t)
    _correr(t["id"], plazo)
    assert len(_recordatorios(smtp, mail)) == cuantos


def _sin_mail(client, admin, make_ticket, cuantos=1, nombre=None):
    from test_recepcion import EQUIPO, _nuevo
    datos, ts = _nuevo(nombre=nombre or f"Sin Mail {uuid.uuid4().hex[:5]}"), []
    for i in range(cuantos):
        quien = {"cliente_nuevo": datos} if not ts else {"cliente_id": ts[0]["usuario_id"]}
        ts.append(client.post("/mostrador/ingreso", headers=admin, json={
            **quien, "ticket": {**EQUIPO, "numero_serie": f"LLA-{uuid.uuid4().hex[:8]}"}}).json())
        _listo(client, admin, ts[-1])
    return datos, ts


@pytest.mark.parametrize("dias", [7, 0])
def test_a_quien_no_se_le_puede_escribir_lo_llama_el_taller(client, admin, smtp, make_ticket, solo_este, dias):  # noqa: F811
    """También con los recordatorios apagados. Una vez por equipo, y una sola por cliente en cada revisión."""
    solo_este(retiro_recordatorio_dias=dias)
    datos, ts = _sin_mail(client, admin, make_ticket, cuantos=3)
    vence = _correr(ts[0]["id"], 89) + timedelta(days=90)
    [aviso] = _notif(client, admin, datos["nombre"])
    assert aviso["titulo"] == f"Llamalo antes del {utc_to_local(vence):%d/%m}: {datos['nombre']}"
    assert all(t["numero_rma"] in aviso["mensaje"] for t in ts) and ts[0]["usuario_telefono"] in aviso["mensaje"]


def test_con_los_mails_apagados_tambien_y_el_cliente_no_recibe_mas_de_cuatro(client, admin, make_user, make_ticket, solo_este):
    h, u = make_user()
    t = make_ticket(h, serie="APAGADO")
    _listo(client, admin, t)                                      # sin el SMTP de prueba, los mails están apagados
    _correr(t["id"], 90)
    assert len(_notif(client, h, "te espera")) == 3
    assert len(_notif(client, admin, f": {u['nombre']}")) == 1


def test_con_un_plazo_de_una_semana_o_menos_no_hay_llamalo(client, admin, smtp, make_ticket, solo_este):  # noqa: F811
    solo_este(retiro_dias_guarda=7)
    datos, ts = _sin_mail(client, admin, make_ticket)
    _correr(ts[0]["id"], 7)
    assert not _notif(client, admin, datos["nombre"])


def test_en_cero_el_cliente_no_recibe_ninguno(client, admin, smtp, cliente, make_ticket, solo_este):  # noqa: F811
    solo_este(retiro_recordatorio_dias=0)
    h, mail = cliente
    t = make_ticket(h)
    _listo(client, admin, t)
    _correr(t["id"], 90)
    assert not _recordatorios(smtp, mail) and not _notif(client, h, "te espera")
