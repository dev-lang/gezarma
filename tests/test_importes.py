"""El total que ve el cliente es el que paga: neto, IVA y total final salen de un solo lugar."""
import pytest

from backend.app import database, models
from backend.app.services import email, importes
from test_email import cliente, smtp  # noqa: F401  (fixtures)


@pytest.fixture
def iva(client, admin):
    """Pone el criterio de precios; al terminar vuelve al de fábrica."""
    def poner(precios="sin", sumar=True, alicuota=21):
        r = client.put("/config/ajustes", headers=admin, json={"precios_con_iva": precios, "sumar_iva": sumar, "alicuota_iva": alicuota})
        assert r.status_code == 200, r.text
        return r.json()
    yield poner
    poner("con", False, 21)


def _crear(client, admin, t, precio=100000, costo=40000, cantidad=1):
    r = client.post(f"/budget/tickets/{t['id']}/presupuesto", headers=admin, json={"items": [
        {"descripcion": "Pantalla", "cantidad": cantidad, "costo_interno": costo, "precio_cliente": precio}]})
    assert r.status_code == 200, r.text
    return r.json()


def _pasar(client, h, t, estado, **extra):
    r = client.patch(f"/budget/tickets/{t['id']}/presupuesto/estado", headers=h, json={"estado": estado, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _papel(client, h, t):
    return client.get(f"/tickets/{t['id']}/documentos/presupuesto?formato=html", headers=h).text


def _texto(m):
    return m.get_body(("plain",)).get_content()


def test_el_mismo_total_en_los_cinco_lugares(client, admin, smtp, cliente, make_ticket, iva):  # noqa: F811
    h, mail = cliente
    t = make_ticket(h)
    antes = _crear(client, admin, t)
    iva()
    api = _pasar(client, admin, t, "enviado")
    email.esperar_envios()
    db = database.SessionLocal()
    email.cliente_presupuesto_recordatorio(db, db.get(models.Ticket, t["id"]))
    db.commit()
    db.close()
    email.esperar_envios()
    aviso, recordatorio = smtp.para(mail)[-2:]
    papel = _papel(client, admin, t)
    lista = next(x for x in client.get("/tickets/presupuestos/pendientes", headers=admin).json() if x["id"] == t["id"])
    assert api["total_final"] == lista["total"] == 121000
    for texto in (_texto(aviso), _texto(recordatorio), papel):
        assert "$ 121.000,00" in texto
    assert "TOTAL FINAL" in papel and "Subtotal sin IVA" in papel and "IVA (21 %)" in papel and "$ 21.000,00" in papel
    # precio_total sigue siendo el neto: de ahí sale la ganancia
    assert api["precio_total"] == 100000 and api["ganancia"] == antes["ganancia"] == 60000 and api["iva"] == 21000
    # El cliente ve el mismo número, y el evento que prueba qué se aprobó también
    suyo = client.get(f"/budget/tickets/{t['id']}/presupuesto", headers=h).json()
    assert suyo["total_final"] == 121000 and suyo["ganancia"] is None and suyo["va_sin_iva"] is None
    _pasar(client, h, t, "aprobado", version=suyo["version"])
    assert any("aprobado" in (x["detalle"] or "") and "$ 121.000,00" in x["detalle"]
               for x in client.get(f"/tickets/{t['id']}/history", headers=admin).json())


def test_de_fabrica_no_cambia_ningun_total(client, admin, make_user, make_ticket, iva):
    h, _ = make_user()
    for precios in ("con", "sin"):
        iva(precios, sumar=False)
        t = make_ticket(h)
        _crear(client, admin, t)
        p = _pasar(client, admin, t, "enviado")
        assert (p["total_final"], p["precio_total"], p["iva"]) == (100000, 100000, None)
        papel = _papel(client, admin, t)
        assert "TOTAL FINAL" not in papel and "IVA" not in papel.split("<h2>Presupuesto")[1] and "$ 100.000,00" in papel
    iva("con", sumar=True)                      # con IVA incluido no hay nada que sumar
    t = make_ticket(h)
    assert _crear(client, admin, t)["total_final"] == 100000


def test_cambiar_el_ajuste_no_mueve_uno_ya_enviado(client, admin, make_user, make_ticket, iva):
    h, _ = make_user()
    a, b = make_ticket(h), make_ticket(h)
    for t in (a, b):
        _crear(client, admin, t)

    def total(t):
        return client.get(f"/budget/tickets/{t['id']}/presupuesto", headers=admin).json()["total_final"]
    iva(sumar=False)
    _pasar(client, admin, a, "enviado")
    iva(sumar=True)
    _pasar(client, admin, b, "enviado")
    assert (total(a), total(b)) == (100000, 121000)
    iva(alicuota=10)
    assert total(b) == 121000
    # Corregirlo lo devuelve a borrador: ahí valen los ajustes de hoy, y al reenviar se guardan de nuevo
    client.patch(f"/budget/tickets/{b['id']}/presupuesto", headers=admin, json={"notas": "corregido"})
    assert total(b) == 110000
    _pasar(client, admin, b, "enviado")
    iva(alicuota=21)
    assert total(b) == 110000


def test_los_enviados_antes_de_esta_version_quedan_como_estaban(client, admin, make_user, make_ticket, iva):
    h, _ = make_user()
    t = make_ticket(h)
    _crear(client, admin, t)
    _pasar(client, admin, t, "enviado")
    db = database.SessionLocal()
    db.query(models.Presupuesto).filter_by(ticket_id=t["id"]).update({"condiciones": None})
    db.commit()
    db.close()
    iva()
    p = client.get(f"/budget/tickets/{t['id']}/presupuesto", headers=admin).json()
    assert p["total_final"] == 100000 and p["iva"] is None
    assert "enviado el" not in _papel(client, admin, t)


@pytest.mark.parametrize("neto, alicuota, esperado", [
    (100000, 21, (100000, 21000, 121000)),
    (0.1 + 0.2, 21, (0.3, 0.06, 0.36)),
    (1.005, 21, (1.01, 0.21, 1.22)),
    (333.335, 21, (333.34, 70.0, 403.34)),
    (99.99, 0, (99.99, 0, 99.99)),
])
def test_neto_mas_iva_da_siempre_el_total_impreso(neto, alicuota, esperado):
    x = importes.calcular(neto, sumar=True, alicuota=alicuota)
    assert (x.neto, x.iva, x.final) == esperado and round(x.neto + x.iva, 2) == x.final


def test_el_taller_sabe_que_va_sin_iva(client, admin, make_user, make_ticket, iva):
    h, _ = make_user()
    t = make_ticket(h)
    _crear(client, admin, t)

    def ver():
        return client.get(f"/budget/tickets/{t['id']}/presupuesto", headers=admin).json()["va_sin_iva"]

    def aviso(ajustes):
        return next(a for a in ajustes if a["clave"] == "precios_con_iva").get("aviso")
    lista = iva("sin", sumar=False)
    assert ver() is True and "monotributista" in aviso(lista)
    for precios, sumar in (("sin", True), ("con", False), ("con", True)):
        lista = iva(precios, sumar)
        assert ver() is False and aviso(lista) is None
    assert client.get("/config/ajustes/publicos", headers=h).json()["sumar_iva"] is False


def test_el_papel_dice_cuando_se_envio_y_no_la_version(client, admin, make_user, make_ticket):
    from backend.app.timeutils import now_local
    h, _ = make_user()
    t = make_ticket(h)
    _crear(client, admin, t)
    assert "enviado el" not in _papel(client, admin, t)
    _pasar(client, admin, t, "enviado")
    papel = _papel(client, admin, t)
    assert f"Presupuesto enviado el {now_local():%d/%m/%Y}" in papel and "versión" not in papel
