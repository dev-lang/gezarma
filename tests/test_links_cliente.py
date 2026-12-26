"""Ningún papel ni mail promete algo que no funciona: dirección, clave y contacto."""
import io

import pytest

from backend.app import ajustes, config, database, models
from backend.app.services import documentos, email, impresion, ventana
from test_email import cliente, smtp  # noqa: F401  (fixtures)


@pytest.fixture
def direccion(monkeypatch, client, admin):
    """Cambia la dirección cargada (vacía = se deduce de cómo se entra) y el contacto del taller."""
    monkeypatch.setattr(config, "PUBLIC_URL", "")

    def poner(**valores):
        assert client.put("/config/ajustes", headers=admin, json=valores).status_code == 200
    yield poner
    poner(public_url="", empresa_datos="", seguimiento_publico=True)


def _texto(m):
    return m.get_body(("plain",)).get_content(), m.get_body(("html",)).get_content()


def _presupuesto(client, admin, t):
    client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin,
                json={"items": [{"descripcion": "Pantalla", "cantidad": 1, "costo_interno": 1, "precio_cliente": 150}]})
    client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=admin, json={"estado": "enviado"})


def _sin_clave(t):
    db = database.SessionLocal()
    db.get(models.Ticket, t["id"]).cliente.password_hash = None
    db.commit()
    db.close()


@pytest.mark.parametrize("cargada, pedido, sirve, aviso", [
    ("", "http://localhost:8000/", None, "falta la dirección"),
    ("", "http://127.0.0.1:8000/", None, "falta la dirección"),
    ("", "http://192.168.1.20:8000/", None, "falta la dirección"),
    ("", "http://pc-taller:8000/", None, "falta la dirección"),
    ("", "http://taller.local/", None, "falta la dirección"),
    ("", "https://rma.taller.com/", "https://rma.taller.com", None),
    ("http://localhost:8000", "https://rma.taller.com/", None, "falta la dirección"),
    ("http://192.168.1.20:8000", "http://localhost:8000/", "http://192.168.1.20:8000", "dentro de tu red"),
    ("https://rma.taller.com/", "http://localhost:8000/", "https://rma.taller.com", None),
])
def test_que_direccion_le_sirve_a_un_cliente(direccion, cargada, pedido, sirve, aviso):
    direccion(public_url=cargada)
    ficha = ajustes.request_base_url.set(pedido)
    db = database.SessionLocal()
    try:
        assert ajustes.direccion_clientes(db) == sirve
        dice = ajustes.aviso_direccion(db)
        assert (dice is None) if aviso is None else aviso in dice
    finally:
        ajustes.request_base_url.reset(ficha)
        db.close()


@pytest.mark.parametrize("pedido, en_la_red, sirve", [
    ("http://localhost:8000/", "http://192.168.1.20:8000", "http://192.168.1.20:8000"),      # así la abre GEZARMA.bat
    ("http://localhost:8000/", None, "http://localhost:8000"),                                # no se sabe cuál es
    ("http://192.168.1.30:8000/", "http://192.168.1.20:8000", "http://192.168.1.30:8000"),
    ("https://rma.taller.com/", "http://192.168.1.20:8000", "https://rma.taller.com"),
])
def test_la_etiqueta_abre_en_el_celular_aunque_se_imprima_desde_la_pc_del_servidor(
        client, admin, make_ticket, direccion, monkeypatch, pedido, en_la_red, sirve):
    monkeypatch.setattr(ventana, "direccion_en_la_red", lambda puerto: en_la_red)
    t, qr, dibujar = make_ticket(admin), [], impresion.codigo_qr
    monkeypatch.setattr(impresion, "codigo_qr", lambda texto, *a, **k: qr.append(texto) or dibujar(texto, *a, **k))
    r = client.get(f"{pedido}tickets/{t['id']}/documentos/etiqueta?formato=html", headers=admin)
    assert r.status_code == 200 and qr[-1] == f"{sirve}/#ticket={t['id']}"


def test_ajustes_lo_avisa(client, admin, direccion):
    def aviso():
        return next(a for a in client.get("/config/ajustes", headers=admin).json() if a["clave"] == "public_url")["aviso"]
    assert "falta la dirección pública" in aviso()
    direccion(public_url="https://rma.taller.com")
    assert aviso() is None


def test_con_clave_y_sin_direccion_el_presupuesto_no_manda_a_ningun_lado(client, admin, smtp, cliente, make_ticket, direccion):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)
    _presupuesto(client, admin, t)
    email.esperar_envios()
    for cuerpo in _texto(smtp.para(mail)[-1]):
        assert "Contestale al taller" in cuerpo and "ngresá" not in cuerpo and "http" not in cuerpo


def test_sin_clave_no_se_le_pide_que_ingrese(client, admin, smtp, cliente, make_ticket, direccion):  # noqa: F811
    direccion(public_url="https://rma.taller.com")
    h, mail = cliente
    t = make_ticket(h)
    _presupuesto(client, admin, t)
    email.esperar_envios()
    assert "Ver y aprobar: https://rma.taller.com/#ticket=" in _texto(smtp.para(mail)[-1])[0]      # con clave, sí
    _sin_clave(t)
    db = database.SessionLocal()                       # el recordatorio, desde la tarea periódica
    email.cliente_presupuesto_recordatorio(db, db.get(models.Ticket, t["id"]))
    db.commit()
    db.close()
    email.esperar_envios()
    cuerpo = _texto(smtp.para(mail)[-1])[0]
    assert "espera respuesta" in cuerpo and "Contestale al taller" in cuerpo and "ngresá" not in cuerpo and "Ver y aprobar" not in cuerpo
    html = client.get(f"/tickets/{t['id']}/documentos/presupuesto?formato=html", headers=admin).text
    assert "Contestale al taller" in html and "ngresá" not in html


def test_con_el_seguimiento_apagado_se_saca_solo_el_seguimiento(client, admin, smtp, cliente, make_ticket, direccion):  # noqa: F811
    direccion(public_url="https://rma.taller.com", seguimiento_publico=False)
    h, mail = cliente
    t = make_ticket(h)
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En reparación"})
    email.esperar_envios()               # de a uno: los envíos corren en dos hilos
    _presupuesto(client, admin, t)
    email.esperar_envios()
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Cerrado"})
    email.esperar_envios()
    estado, presupuesto, cierre = [_texto(m)[0] for m in smtp.para(mail)[-3:]]
    assert "http" not in estado and "Ver y aprobar" in presupuesto
    assert "Calificar" not in cierre and "«Cerrado»" in cierre and "http" not in cierre      # sin link no hay encuesta
    html = client.get(f"/tickets/{t['id']}/documentos/ingreso?formato=html", headers=admin).text
    assert "seguimiento?" not in html and "Escaneá" not in html


@pytest.mark.parametrize("ancho", ["58", "80"])
def test_el_comprobante_sin_qr_no_deja_un_hueco(client, admin, make_user, make_ticket, direccion, ancho):
    h, _ = make_user()
    t = make_ticket(h)
    client.put("/config/ajustes", headers=admin, json={"ticketera_ancho": ancho})
    db = database.SessionLocal()
    try:
        def largo(base):
            ctx = documentos.contexto_tipo(db, "ticket_ingreso", documentos.contexto(db, db.get(models.Ticket, t["id"]), "http://x", base))
            return ctx["k"]["largo_mm"], ctx["k"]["qr_mm"], documentos.render_html("ticket_ingreso", ctx)
        con, qr, _ = largo("https://rma.taller.com")
        sin, _, html = largo(None)
        assert sin < con - qr and "escaneando" not in html
    finally:
        db.close()
        client.put("/config/ajustes", headers=admin, json={"ticketera_ancho": "80"})


def test_el_ingreso_dice_por_donde_se_avisa_de_verdad(client, admin, smtp, cliente, make_ticket, direccion):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)

    def papel(doc="ingreso"):
        return client.get(f"/tickets/{t['id']}/documentos/{doc}?formato=html", headers=admin).text
    for doc in ("ingreso", "ticket_ingreso"):
        assert f"Te vamos a avisar por mail a {mail}." in papel(doc) and "Si llamás, decinos este número." in papel(doc)
    assert "Si llamás" not in papel("ticket_entrega")
    client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": False})
    try:
        assert "Te vamos a avisar" not in papel()                       # ni mail ni teléfono: no se promete
        db = database.SessionLocal()
        db.get(models.Ticket, t["id"]).cliente.telefono = "11 5555-0000"
        db.commit()
        db.close()
        assert "Te vamos a avisar al 11 5555-0000." in papel()
    finally:
        client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": True})


def test_todo_mail_al_cliente_dice_como_comunicarse(client, admin, smtp, cliente, make_ticket, make_user, direccion):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En reparación"})
    email.esperar_envios()
    for cuerpo in _texto(smtp.para(mail)[-1]):
        assert "Si tenés dudas, comunicate con el taller." in cuerpo and "No hace falta" not in cuerpo
    direccion(empresa_datos="Av. Siempre Viva 742\nTel. 11 4444-0000")
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "En diagnóstico"})
    _, tec = make_user(rol="tecnico")
    client.put(f"/tickets/{t['id']}/assign", headers=admin, json={"tecnico_id": tec["id"]})
    email.esperar_envios()
    m = smtp.para(mail)[-1]
    for cuerpo in _texto(m):
        assert "comunicate por estos medios" in cuerpo and "Av. Siempre Viva 742" in cuerpo and "Tel. 11 4444-0000" in cuerpo
    assert "No hace falta responderlo" in _texto(smtp.para(tec["email"])[-1])[0]           # los internos, igual
    assert m["Date"] and m["Auto-Submitted"] == "auto-generated" and m["Message-ID"].endswith("@test.com>")
    pub = client.get("/public/seguimiento", params={"rma": t["numero_rma"], "serie": t["numero_serie"]}).json()
    assert pub["contacto"] == ["Av. Siempre Viva 742", "Tel. 11 4444-0000"]


def test_la_orden_y_el_presupuesto_de_ejemplo_entran_en_una_hoja(client, admin, make_user, make_ticket):
    from pypdf import PdfReader
    h, _ = make_user()
    t = make_ticket(h)
    _presupuesto(client, admin, t)
    for doc in ("ingreso", "presupuesto"):
        r = client.get(f"/tickets/{t['id']}/documentos/{doc}?formato=pdf", headers=admin)
        assert len(PdfReader(io.BytesIO(r.content)).pages) == 1, doc
