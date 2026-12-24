"""El presupuesto no se traba, no se borra y se aprueba el que se vio."""
import pytest

from backend.app import idiomas, models
from backend.app.database import SessionLocal


@pytest.fixture
def enviado(client, admin, make_user, make_ticket, make_part):
    """Un presupuesto enviado, con un repuesto (stock 10). Devuelve un armador de pedidos."""
    cli, _ = make_user()
    p, t = make_part(stock=10), make_ticket(cli)
    base = f"/budget/tickets/{t['id']}/presupuesto"

    class P:
        ticket, url, headers = t["id"], base, cli

        def ver(self, h=None):
            return client.get(base, headers=h or cli).json()

        def items(self, precio):
            return [{"descripcion": "Fuente", "cantidad": 2, "costo_interno": 1, "precio_cliente": precio, "repuesto_id": p["id"]}]

        def editar(self, precio):
            return client.patch(base, headers=admin, json={"items": self.items(precio)})

        def pasar(self, h, estado, **extra):
            return client.patch(base + "/estado", headers=h, json={"estado": estado, **extra})

        def stock(self):
            return next(x for x in client.get("/parts/", headers=admin).json() if x["id"] == p["id"])["stock"]

        def ticket_a(self, estado):
            r = client.put(f"/tickets/{t['id']}/status", headers=admin, json={"estado": estado})
            assert r.status_code == 200, r.text
    x = P()
    assert client.post(base, headers=admin, json={"items": x.items(25000)}).status_code == 200
    assert x.pasar(admin, "enviado").status_code == 200
    return x


def test_un_rechazado_se_puede_corregir_y_volver_a_enviar(admin, enviado):
    v = enviado.ver()["version"]
    assert enviado.pasar(enviado.headers, "rechazado", version=v).status_code == 200
    assert enviado.editar(20000).json()["estado"] == "borrador"
    assert enviado.pasar(admin, "enviado").status_code == 200
    v = enviado.ver()["version"]
    assert enviado.pasar(enviado.headers, "aprobado", version=v).json()["estado"] == "aprobado"


@pytest.mark.parametrize("respuesta", ["aprobado", "rechazado"])
def test_no_se_responde_un_presupuesto_que_cambio(admin, enviado, respuesta):
    vista = enviado.ver()["version"]
    enviado.editar(40000)
    r = enviado.pasar(enviado.headers, respuesta, version=vista)          # quedó en borrador
    assert r.status_code == 409 and r.json()["detail"] == "El presupuesto cambió: revisalo de nuevo"
    enviado.pasar(admin, "enviado")
    assert enviado.pasar(enviado.headers, respuesta, version=vista).status_code == 409
    assert enviado.pasar(admin, respuesta, version=vista).status_code == 409   # el taller, si la manda, también
    assert enviado.ver()["estado"] == "enviado" and enviado.stock() == 10


def test_el_cliente_tiene_que_decir_que_version_vio(admin, enviado):
    assert enviado.pasar(enviado.headers, "aprobado").status_code == 400
    assert enviado.stock() == 10
    assert enviado.pasar(admin, "aprobado").status_code == 200             # para el taller es optativa


def test_en_un_ticket_cancelado_no_se_envia_ni_se_aprueba(admin, enviado):
    v = enviado.ver()["version"]
    enviado.ticket_a("Cancelado")
    for h in (admin, enviado.headers):
        r = enviado.pasar(h, "aprobado", version=v)
        assert r.status_code == 400 and "reabr" in r.json()["detail"]
    enviado.editar(1000)
    assert enviado.pasar(admin, "enviado").status_code == 400
    assert enviado.stock() == 10


def test_en_un_ticket_cerrado_solo_aprueba_el_taller(admin, enviado):
    v = enviado.ver()["version"]
    enviado.ticket_a("Cerrado")
    assert enviado.pasar(enviado.headers, "aprobado", version=v).status_code == 400
    assert enviado.pasar(admin, "aprobado", version=v).status_code == 200


def test_lo_enviado_alguna_vez_no_se_borra(client, admin, enviado):
    assert client.delete(enviado.url, headers=admin).status_code == 400
    enviado.editar(1000)
    assert enviado.ver(admin)["estado"] == "borrador"
    assert client.delete(enviado.url, headers=admin).status_code == 400


def test_lo_nunca_enviado_si_se_borra(client, admin, make_user, make_ticket):
    t = make_ticket(make_user()[0])
    url = f"/budget/tickets/{t['id']}/presupuesto"
    item = [{"descripcion": "Fuente", "precio_cliente": 5}]
    client.post(url, headers=admin, json={"items": item})
    client.patch(url, headers=admin, json={"items": item})
    assert client.delete(url, headers=admin).status_code == 204


def test_el_historial_dice_que_se_aprobo(enviado):
    v = enviado.ver()["version"]
    enviado.pasar(enviado.headers, "aprobado", version=v)
    with SessionLocal() as db:
        ev = (db.query(models.HistorialEstado).filter_by(ticket_id=enviado.ticket, tipo_evento="presupuesto_estado")
              .order_by(models.HistorialEstado.id.desc()).first())
        assert (ev.campo, ev.valor_anterior, ev.valor_nuevo) == ("presupuesto", "enviado", "aprobado")
        assert ev.estado_nuevo is None and ev.estado_anterior is None       # el seguimiento público lo mostraría
        assert ev.detalle == f"Presupuesto: enviado → aprobado · versión {v} · total $ 50.000,00"
        assert idiomas.tr(ev.detalle, "en") == f"Quote: enviado → aprobado · version {v} · total $ 50.000,00"


def test_leer_un_evento_de_presupuesto_nuevo_o_viejo():
    from backend.app.services.presupuestos import leer_evento
    E = models.HistorialEstado
    assert leer_evento(E(campo="presupuesto", valor_anterior="enviado", valor_nuevo="rechazado")) == ("enviado", "rechazado")
    assert leer_evento(E(detalle="Presupuesto: enviado → aprobado")) == ("enviado", "aprobado")   # antes de guardar los campos
    assert leer_evento(E(detalle="Presupuesto: enviado → aprobado · versión 2 · total $ 1,00")) == ("enviado", "aprobado")
    assert leer_evento(E(detalle="otra cosa")) is None
