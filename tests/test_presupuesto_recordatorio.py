"""Presupuestos enviados sin respuesta: recordatorios al cliente y aviso al taller."""
from datetime import timedelta

import pytest

from backend.app import ajustes, database, models
from backend.app.services import email, presupuesto_recordatorio
from backend.app.timeutils import utcnow
from test_email import cliente, smtp  # noqa: F401  (fixtures)


@pytest.fixture
def cada_3(client, admin):
    """Recordatorios cada 3 días, 2 como máximo; al terminar vuelve a quedar apagado."""
    r = client.put("/config/ajustes", headers=admin,
                   json={"presupuesto_recordatorio_dias": 3, "presupuesto_recordatorio_max": 2})
    assert r.status_code == 200, r.text
    yield
    client.put("/config/ajustes", headers=admin,
               json={"presupuesto_recordatorio_dias": 0, "presupuesto_recordatorio_max": 3})


def _estado(client, h, t, estado, version=None):
    r = client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=h,
                     json={"estado": estado, "version": version})
    assert r.status_code == 200, r.text


def _presupuestar(client, admin, t, enviar=True):
    r = client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin, json={
        "items": [{"descripcion": "Pantalla", "cantidad": 2, "costo_interno": 80, "precio_cliente": 150}]})
    assert r.status_code == 200, r.text
    if enviar:
        _estado(client, admin, t, "enviado")


def _revisar(dias=0):
    """Corre la revisión como si hubieran pasado `dias` días."""
    db = database.SessionLocal()
    try:
        return presupuesto_recordatorio.revisar(db, utcnow() + timedelta(days=dias))
    finally:
        db.close()
        email.esperar_envios()


def _presupuesto(t):
    db = database.SessionLocal()
    try:
        p = db.query(models.Presupuesto).filter_by(ticket_id=t["id"]).one()
        return p.recordatorios, p.recordatorio_ultimo, p.fecha_actualizacion
    finally:
        db.close()


def _avisos(client, h, titulo, t):
    return [n for n in client.get("/notifications/", headers=h).json() if n["titulo"] == f"{titulo}: {t['numero_rma']}"]


def _mails(smtp, mail):  # noqa: F811
    return [m for m in smtp.para(mail) if "espera respuesta" in m["Subject"]]


ESPERA, SIN_RESPUESTA = "Tu presupuesto espera respuesta", "Presupuesto sin respuesta"


def test_viene_apagado(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    assert ajustes.DEFS["presupuesto_recordatorio_dias"]["default"] == 0
    h, mail = cliente
    t = make_ticket(h)
    _presupuestar(client, admin, t)
    assert _revisar(60) == 0
    assert _presupuesto(t)[0] == 0 and not _mails(smtp, mail) and not _avisos(client, h, ESPERA, t)


def test_recuerda_cada_n_dias_y_al_maximo_avisa_al_taller(client, admin, smtp, cliente,  # noqa: F811
                                                          make_ticket, cada_3):
    h, mail = cliente
    t = make_ticket(h)
    _presupuestar(client, admin, t)
    enviado = _presupuesto(t)[2]
    _revisar(2)                                  # todavía no
    assert not _mails(smtp, mail)
    _revisar(3.1); _revisar(3.2); _revisar(5)    # uno solo hasta que pasen otros 3 días
    assert len(_mails(smtp, mail)) == 1 and len(_avisos(client, h, ESPERA, t)) == 1
    cuerpo = _mails(smtp, mail)[0].get_body(("plain",)).get_content()
    assert t["numero_rma"] in cuerpo and "El total es $ 300" in cuerpo
    assert not _avisos(client, admin, SIN_RESPUESTA, t)
    assert _presupuesto(t)[2] == enviado         # no se pierde desde cuándo espera
    _revisar(6.2)                                # segundo y último
    _revisar(9.5); _revisar(30)                  # no se insiste más
    assert len(_mails(smtp, mail)) == 2 and _presupuesto(t)[0] == 2
    assert len(_avisos(client, admin, SIN_RESPUESTA, t)) == 1
    assert _presupuesto(t)[2] == enviado


def test_el_aviso_al_taller_llega_al_tecnico_asignado(client, admin, make_user, make_ticket, cada_3):
    h, _ = make_user()
    tec, datos = make_user("tecnico")
    t = make_ticket(h)
    r = client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": datos["id"]})
    assert r.status_code == 200, r.text
    _presupuestar(client, admin, t)
    _revisar(4); _revisar(8)
    assert len(_avisos(client, tec, SIN_RESPUESTA, t)) == 1
    assert len(_avisos(client, admin, SIN_RESPUESTA, t)) == 1


def test_al_activarlo_los_viejos_no_reciben_nada_y_los_recientes_uno(client, admin, smtp, cliente,  # noqa: F811
                                                                       make_ticket, cada_3):
    h, mail = cliente
    viejo, reciente = make_ticket(h, serie="REC-VIEJO"), make_ticket(h, serie="REC-NUEVO")
    _presupuestar(client, admin, viejo)
    _presupuestar(client, admin, reciente)
    db = database.SessionLocal()
    try:                                         # el primero se envió hace 60 días
        p = db.query(models.Presupuesto).filter_by(ticket_id=viejo["id"])
        p.update({"fecha_actualizacion": utcnow() - timedelta(days=60)}, synchronize_session=False)
        db.commit()
    finally:
        db.close()
    for _ in range(4):                           # varias vueltas de la tarea, 4 días después de enviar el segundo
        _revisar(4)
    assert _presupuesto(viejo)[0] == 0 and not _avisos(client, h, ESPERA, viejo)
    assert _presupuesto(reciente)[0] == 1 and len(_avisos(client, h, ESPERA, reciente)) == 1
    assert len(_mails(smtp, mail)) == 1
    assert not _avisos(client, admin, SIN_RESPUESTA, viejo)


def test_al_reenviarlo_empieza_de_nuevo(client, admin, make_user, make_ticket, cada_3):
    h, _ = make_user()
    t = make_ticket(h)
    _presupuestar(client, admin, t)
    db = database.SessionLocal()
    try:                                         # ya se le recordó dos veces (el máximo)…
        p = db.query(models.Presupuesto).filter_by(ticket_id=t["id"]).one()
        p.recordatorios, p.recordatorio_ultimo = 2, utcnow() - timedelta(days=1)
        db.commit()
    finally:
        db.close()
    _estado(client, admin, t, "borrador")
    _estado(client, admin, t, "enviado")         # …y se reenvía
    _revisar(2)
    assert not _avisos(client, h, ESPERA, t)
    _revisar(4)
    assert len(_avisos(client, h, ESPERA, t)) == 1 and _presupuesto(t)[0] == 1


@pytest.mark.parametrize("estado", ["borrador", "aprobado", "rechazado"])
def test_solo_los_enviados(client, admin, make_user, make_ticket, cada_3, estado):
    h, _ = make_user()
    t = make_ticket(h)
    _presupuestar(client, admin, t, enviar=estado != "borrador")
    if estado != "borrador":
        _estado(client, h, t, estado, version=2)
    _revisar(10)
    assert _presupuesto(t)[0] == 0 and not _avisos(client, h, ESPERA, t)


def test_ticket_cancelado_no_recibe_nada(client, admin, make_user, make_ticket, cada_3):
    h, _ = make_user()
    t = make_ticket(h)
    _presupuestar(client, admin, t)
    r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Cancelado"})
    assert r.status_code == 200, r.text
    _revisar(10)
    assert _presupuesto(t)[0] == 0 and not _avisos(client, h, ESPERA, t)


def test_limites_de_los_ajustes(client, admin):
    for malo in ({"presupuesto_recordatorio_dias": -1}, {"presupuesto_recordatorio_max": 0},
                 {"presupuesto_recordatorio_max": 11}):
        assert client.put("/config/ajustes", headers=admin, json=malo).status_code == 400
