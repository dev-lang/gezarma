"""Cuando el cliente contesta y lo carga el taller, queda anotado cómo contestó, y el cliente ve su respuesta."""
import pytest

from backend.app import database, idiomas, models
from backend.app.timeutils import now_local


@pytest.fixture
def enviado(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    t = make_ticket(cli, serie="RESP-1")
    base = f"/budget/tickets/{t['id']}/presupuesto"

    class P:
        ticket, url, headers = t, base, cli

        def pasar(self, h, estado, **extra):
            return client.patch(base + "/estado", headers=h, json={"estado": estado, **extra})

        def historial(self, h):
            return client.get(f"/tickets/{t['id']}/history", headers=h).json()

        def publico(self):
            return client.get("/public/seguimiento", params={"rma": t["numero_rma"], "serie": "RESP-1"}).json()
    x = P()
    r = client.post(base, headers=admin, json={"items": [{"descripcion": "Fuente", "cantidad": 1, "precio_cliente": 4321}]})
    assert r.status_code == 200, r.text
    assert x.publico()["presupuesto_respuesta"] is None
    assert x.pasar(admin, "enviado").status_code == 200
    return x


def _ultimo(historial):
    return max((e for e in historial if e["tipo_evento"] == "presupuesto_estado"), key=lambda e: e["id"])


@pytest.mark.parametrize("canal, frase", [
    ("telefono", "por teléfono"), ("whatsapp", "por WhatsApp"), ("en_persona", "en persona"), ("mail", "por mail")])
def test_queda_como_respondio_y_quien_lo_cargo(admin, enviado, canal, frase):
    assert enviado.pasar(admin, "aprobado", canal=canal, nota="  Atendió la secretaria  ").status_code == 200
    ev = _ultimo(enviado.historial(admin))
    assert ev["detalle"].startswith(f"Presupuesto aprobado {frase} · versión ") and ev["detalle"].endswith("· total $ 4.321,00")
    assert (ev["valor_anterior"], ev["valor_nuevo"]) == ("enviado", "aprobado") and ev["usuario_nombre"]
    assert "aprobado" not in idiomas.tr(ev["detalle"], "en")
    # La nota es del taller: va en un evento aparte que el cliente no recibe
    assert any(e["detalle"] == "Respuesta del presupuesto: Atendió la secretaria" for e in enviado.historial(admin))
    assert "secretaria" not in str(enviado.historial(enviado.headers)) and frase in str(enviado.historial(enviado.headers))


def test_por_la_api_los_dos_datos_son_opcionales(admin, enviado):
    assert enviado.pasar(admin, "aprobado", canal="paloma").status_code == 422
    assert enviado.pasar(admin, "rechazado", nota="   ").status_code == 200
    assert "Presupuesto rechazado, sin indicar cómo respondió" in _ultimo(enviado.historial(admin))["detalle"]
    assert not any(e["tipo_evento"] == "presupuesto_nota" for e in enviado.historial(admin))


def test_si_responde_el_cliente_no_se_inventa_un_canal(client, enviado):
    v = client.get(enviado.url, headers=enviado.headers).json()["version"]
    assert enviado.pasar(enviado.headers, "aprobado", version=v, canal="telefono", nota="hola").status_code == 200
    h = enviado.historial(enviado.headers)
    assert "teléfono" not in str(h) and "enviado → aprobado" in _ultimo(h)["detalle"]
    db = database.SessionLocal()
    assert not db.query(models.HistorialEstado).filter_by(ticket_id=enviado.ticket["id"], tipo_evento="presupuesto_nota").count()
    db.close()


@pytest.mark.parametrize("respuesta", ["aprobado", "rechazado"])
def test_el_cliente_ve_su_respuesta_en_el_seguimiento(admin, enviado, respuesta):
    d = enviado.publico()
    assert d["presupuesto_pendiente"] is True and d["presupuesto_respuesta"] is None
    enviado.pasar(admin, respuesta, canal="telefono", nota="Atendió Marta")
    d = enviado.publico()
    r = d["presupuesto_respuesta"]
    assert r["estado"] == respuesta and set(r) == {"estado", "fecha"} and r["fecha"][:4] == f"{now_local().year}"
    assert "4321" not in str(d) and "4.321" not in str(d) and "Marta" not in str(d) and d["presupuesto_pendiente"] is False


def test_la_fecha_es_la_de_la_respuesta(client, admin, enviado):
    from datetime import datetime
    enviado.pasar(admin, "rechazado", canal="mail")
    db = database.SessionLocal()
    p = db.query(models.Presupuesto).filter_by(ticket_id=enviado.ticket["id"]).one()
    ultima = max((v for v in p.versiones if v.estado == "enviado"), key=lambda v: v.id)
    ultima.fecha = datetime(2026, 3, 4, 15)
    db.commit()
    db.close()
    assert enviado.publico()["presupuesto_respuesta"]["fecha"].startswith("2026-03-04")
    # Corregirlo lo devuelve a borrador: ya no hay respuesta que mostrar
    client.patch(enviado.url, headers=admin, json={"notas": "nuevo precio"})
    assert enviado.publico()["presupuesto_respuesta"] is None
