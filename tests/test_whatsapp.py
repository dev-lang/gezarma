"""El mensaje de WhatsApp: se arma en el servidor, en el idioma del cliente, y dice lo que iba a preguntar."""
import uuid
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.services import whatsapp
from backend.app.timeutils import utc_to_local, utcnow
from test_mails_idioma import DATOS, IGUALES, NO_EN_ESPANIA, NOMBRE, PRODUCTO, _palabras

E, P = models.TicketStatus, models.PresupuestoEstado
BASE = "https://rma.pruebas.com"
CASOS = {"saludo": ("En reparación", None, 0), "presupuesto": ("En diagnóstico", P.ENVIADO, 0), "listo": ("Reparado", None, 3),
         "listo, vencido": ("Reparado", None, 100), "sin reparar": ("Reparado", P.RECHAZADO, 3),
         "sin reparar, vencido": ("Reparado", P.RECHAZADO, 100)}


@pytest.fixture
def mensaje(client):
    """mensaje(caso, idioma) → (texto, ticket)"""
    def armar(caso, idioma="es-AR", serie="ZQ-1"):
        estado, presupuesto, dias = CASOS[caso]
        n = f"wa_{uuid.uuid4().int % 10**8:08d}"      # sin letras: test_entero_en_el_idioma_del_cliente compara palabras
        with database.SessionLocal() as db:
            u = models.Usuario(username=n, nombre=NOMBRE, telefono="1155551234", idioma=idioma, rol=models.UserRole.CLIENTE.value)
            t = models.Ticket(numero_rma=f"RMA-{n}", cliente=u, producto=PRODUCTO, numero_serie=serie, fecha_compra=utcnow(),
                              descripcion="x", estado=estado, fecha_listo=utcnow() - timedelta(days=dias) if dias else None)
            db.add_all([u, t])
            db.flush()
            if presupuesto:
                db.add(models.Presupuesto(ticket_id=t.id, estado=presupuesto, items=[
                    models.PresupuestoItem(descripcion="x", cantidad=1, precio_cliente=1234)]))
                db.flush()
                db.refresh(t)
            texto = whatsapp.mensaje(db, t)
            db.rollback()
        return texto
    return armar


@pytest.mark.parametrize("caso", CASOS)
def test_dice_de_que_equipo_es_y_como_seguirlo(mensaje, caso):
    m = mensaje(caso)
    assert m.startswith(f"Hola {NOMBRE}, te escribimos de ")
    assert PRODUCTO in m and "N° de serie: ZQ-1" in m and "RMA-wa_" in m
    assert f"{BASE}/seguimiento?rma=RMA-wa_" in m


def test_cada_uno_dice_lo_suyo(mensaje):
    dia = lambda dias: f"{utc_to_local(utcnow() + timedelta(days=dias)):%d/%m}"  # noqa: E731
    assert "listo para retirar" in mensaje("listo") and f"Podés retirarlo hasta el {dia(87)}." in mensaje("listo")
    vencido = mensaje("listo, vencido")
    assert f"El plazo era hasta el {dia(-10)}." in vencido and "Podés retirarlo hasta" not in vencido
    for caso in ("sin reparar", "sin reparar, vencido"):
        assert "no se hizo la reparación" in mensaje(caso) and "listo para retirar" not in mensaje(caso)
    assert "$ 1.234,00" in mensaje("presupuesto") and "$" not in mensaje("listo") + mensaje("saludo")


def test_sin_numero_de_serie_o_sin_direccion_no_los_nombra(client, admin, mensaje, monkeypatch):
    assert "N° de serie" not in mensaje("listo", serie="S/N")
    monkeypatch.setattr("backend.app.ajustes.direccion_clientes", lambda *a, **k: None)
    assert "http" not in mensaje("listo") and "\n\n" not in mensaje("listo").strip()


@pytest.mark.parametrize("idioma", ["en", "pt-BR", "es-ES"])
def test_entero_en_el_idioma_del_cliente(mensaje, idioma):
    for caso in CASOS:
        m = mensaje(caso, idioma)
        if idioma == "es-ES":
            assert not NO_EN_ESPANIA.search(m), m
        else:
            assert not (_palabras(m) & _palabras(mensaje(caso))) - DATOS - IGUALES[idioma] - {"era"}, m


def test_viaja_en_el_detalle_y_en_las_alertas_solo_para_el_taller(client, admin, make_user, make_ticket):
    h, u = make_user()
    client.patch(f"/users/{u['id']}", headers=admin, json={"idioma": "pt-BR"})
    t = make_ticket(h, serie="WA-9")
    ficha = lambda: client.get(f"/tickets/{t['id']}/aviso", headers=admin).json()["whatsapp"]  # noqa: E731
    assert ficha().startswith("Olá ") and "WA-9" in ficha()
    url = f"/budget/tickets/{t['id']}/presupuesto"
    items = lambda p: {"items": [{"descripcion": "Mano de obra", "cantidad": 1, "costo_interno": 0, "precio_cliente": p}]}  # noqa: E731
    client.post(url, headers=admin, json=items(1000))
    client.patch(url + "/estado", headers=admin, json={"estado": "enviado"})
    assert "$ 1.000,00" in ficha()
    fila = lambda ruta: next(p for p in client.get(f"/tickets/{ruta}/pendientes", headers=admin).json() if p["id"] == t["id"])  # noqa: E731
    assert fila("presupuestos")["whatsapp"] == ficha()
    # Corregido y reenviado: lleva el nuevo
    client.patch(url + "/estado", headers=admin, json={"estado": "borrador"})
    assert client.patch(url, headers=admin, json=items(2500)).status_code == 200
    client.patch(url + "/estado", headers=admin, json={"estado": "enviado"})
    assert "$ 2.500,00" in ficha()
    client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": "Reparado"})
    assert fila("retiro")["whatsapp"] == ficha() and "retira" in ficha()
    assert "whatsapp" not in client.get(f"/tickets/{t['id']}", headers=h).text
