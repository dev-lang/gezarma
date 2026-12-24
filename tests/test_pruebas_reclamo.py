"""Las pruebas de un reclamo (foto de ingreso, firma, presupuesto) no se borran sin rastro."""
from datetime import datetime, time, timedelta

import pytest

from backend.app import database, models
from backend.app.services import horas
from test_recepcion import firma_png

AYER = horas.hoy() - timedelta(days=1)


def _fechar(modelo, id_, cuando):
    db = database.SessionLocal()
    db.query(modelo).filter_by(id=id_).update({"fecha": cuando})
    db.commit()
    db.close()


def _foto(client, h, tid, categoria):
    r = client.post(f"/tickets/{tid}/attachments", headers=h, data={"categoria": categoria} if categoria else None,
                    files={"file": ("foto.txt" if not categoria else "foto.png", b"hola" if not categoria else _png(), "image/png" if categoria else "text/plain")})
    assert r.status_code < 300, r.text
    db = database.SessionLocal()
    id_ = db.query(models.Adjunto.id).filter_by(ticket_id=tid).order_by(models.Adjunto.id.desc()).first()[0]
    db.close()
    return id_


def _png():
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(b, "PNG")
    return b.getvalue()


def test_la_foto_de_ingreso_se_borra_solo_el_mismo_dia(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t = make_ticket(cli)["id"]

    def borrar(h, adj):
        return client.delete(f"/tickets/{t}/attachments/{adj}", headers=h).status_code
    assert borrar(tec, _foto(client, tec, t, "ingreso")) == 204                   # recién subida: se equivocó
    a = _foto(client, tec, t, "ingreso")
    _fechar(models.Adjunto, a, horas.a_utc(datetime.combine(horas.hoy(), time(22, 0))))
    assert borrar(tec, a) == 204                                                 # a las 22 sigue siendo hoy
    b = _foto(client, tec, t, "ingreso")
    _fechar(models.Adjunto, b, horas.a_utc(datetime.combine(AYER, time(22, 0))))  # en UTC ya es hoy
    r = client.delete(f"/tickets/{t}/attachments/{b}", headers=tec)
    assert r.status_code == 403 and "administrador" in r.json()["detail"]
    assert borrar(admin, b) == 204
    c = _foto(client, tec, t, None)                                              # lo demás, como siempre
    _fechar(models.Adjunto, c, horas.a_utc(datetime.combine(AYER, time(10, 0))))
    assert borrar(tec, c) == 204


@pytest.mark.parametrize("momento", ["ingreso", "entrega"])
def test_la_firma_de_un_ticket_terminado_la_reemplaza_el_mismo_dia_o_un_administrador(client, admin, make_user, make_ticket, momento):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t = make_ticket(cli)["id"]

    def firmar(h):
        return client.put(f"/tickets/{t}/firmas/{momento}", headers=h, json={"imagen": firma_png()})

    def de_ayer():
        db = database.SessionLocal()
        f = db.query(models.Firma).filter_by(ticket_id=t, momento=momento).one().id
        db.close()
        _fechar(models.Firma, f, horas.a_utc(datetime.combine(AYER, time(22, 0))))
    assert firmar(tec).status_code == 200
    de_ayer()
    assert firmar(tec).status_code == 200                   # con el ticket abierto, como siempre
    client.put(f"/tickets/{t}/status", headers=admin, json={"estado": "Cerrado"})
    assert firmar(tec).status_code == 200                   # terminado, pero del mismo día
    de_ayer()
    r = firmar(tec)
    assert r.status_code == 403 and "administrador" in r.json()["detail"]
    assert firmar(admin).status_code == 200


def test_en_un_ticket_terminado_se_puede_cargar_la_firma_que_falta(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec, _ = make_user(rol="tecnico")
    t = make_ticket(cli)["id"]
    client.put(f"/tickets/{t}/status", headers=admin, json={"estado": "Cerrado"})
    assert client.put(f"/tickets/{t}/firmas/entrega", headers=tec, json={"imagen": firma_png()}).status_code == 200


def test_borrar_un_borrador_queda_en_el_historial_con_el_total(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli)["id"]
    r = client.post(f"/budget/tickets/{t}/presupuesto", headers=admin, json={"items": [
        {"descripcion": "Pantalla", "cantidad": 2, "costo_interno": 100, "precio_cliente": 1500.5}]})
    assert r.status_code < 300, r.text
    assert client.delete(f"/budget/tickets/{t}/presupuesto", headers=admin).status_code == 204
    detalles = [x["detalle"] or "" for x in client.get(f"/tickets/{t}/history", headers=admin).json()]
    assert any("borrador eliminado" in d and "3.001" in d for d in detalles), detalles
    assert not any("eliminado" in (x["detalle"] or "") for x in client.get(f"/tickets/{t}/history", headers=cli).json())
