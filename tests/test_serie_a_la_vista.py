"""Con varios equipos iguales, el N° de serie dice de cuál se habla: mails al cliente y listas del panel."""
import pytest

from backend.app import database, models
from backend.app.services import email
from test_email import cliente, smtp  # noqa: F401  (fixtures)


def _presupuesto(client, admin, t):
    client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin,
                json={"items": [{"descripcion": "Pantalla", "cantidad": 1, "costo_interno": 1, "precio_cliente": 9}]})
    client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "enviado"})


@pytest.mark.parametrize("idioma, texto", [("es-AR", "N° de serie: "), ("en", "Serial number: "), ("pt-BR", "N° de série: "), ("es-ES", "N° de serie: ")])
def test_todos_los_mails_al_cliente_dicen_la_serie(client, admin, smtp, cliente, make_ticket, idioma, texto):  # noqa: F811
    h, mail = cliente
    assert client.put("/users/me/idioma", headers=h, json={"idioma": idioma}).status_code == 200
    t = make_ticket(h, serie=f"VEINTE-{idioma}")

    def mandar(funcion, **kw):
        db = database.SessionLocal()
        funcion(db, db.get(models.Ticket, t["id"]), **kw)
        db.commit()
        db.close()
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En reparación"})
    _presupuesto(client, admin, t)
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Reparado"})
    mandar(email.cliente_presupuesto_recordatorio)
    mandar(email.cliente_retiro, recordatorio=True)
    email.esperar_envios()
    mails = smtp.para(mail)
    assert len(mails) == 5
    for m in mails:
        assert f"{texto}VEINTE-{idioma}" in m.get_body(("plain",)).get_content() and "VEINTE" not in m["Subject"]


def test_un_equipo_sin_serie_no_muestra_el_renglon(client, admin, smtp, cliente, make_ticket):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h, serie="s/n")
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En reparación"})
    email.esperar_envios()
    assert "N° de serie" not in smtp.para(mail)[-1].get_body(("plain",)).get_content()


def test_dos_iguales_del_mismo_cliente_se_distinguen_en_las_listas(client, admin, make_user, make_ticket):
    h, _ = make_user()
    listos, esperando = [make_ticket(h, serie=f"LISTO-{i}") for i in "AB"], [make_ticket(h, serie=f"PRES-{i}") for i in "AB"]
    for t in listos:
        client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Reparado"})
    for t in esperando:
        _presupuesto(client, admin, t)
    for ruta, ts in (("retiro", listos), ("presupuestos", esperando)):
        filas = {f["id"]: f["serie"] for f in client.get(f"/tickets/{ruta}/pendientes", headers=admin).json()}
        assert [filas[t["id"]] for t in ts] == [t["numero_serie"] for t in ts]
