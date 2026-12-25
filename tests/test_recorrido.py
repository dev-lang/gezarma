"""El recorrido completo de un equipo: al terminar no queda nada colgado (stock, cronómetro,
estante, garantía). Lo que se sume al taller agrega su paso acá."""
import uuid
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.timeutils import utcnow
from test_recepcion import firma_png


def _repuesto(client, admin, stock=5):
    c = uuid.uuid4().hex[:8]
    r = client.post("/parts/", headers=admin, json={"nombre": f"Batería {c}", "codigo": f"BAT-{c}", "stock": stock, "precio": 100})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _estante(client, admin):
    r = client.post("/ubicaciones", headers=admin, json={"nombre": f"Estante {uuid.uuid4().hex[:6]}", "padre_id": None})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _ok(r):
    assert r.status_code < 300, r.text
    return r.json() if r.content else None


@pytest.fixture
def taller(client, admin, make_user, make_ticket):
    cli, _ = make_user()
    tec, yo = make_user(rol="tecnico")
    t = make_ticket(cli)
    rep, est = _repuesto(client, admin), _estante(client, admin)

    class T:
        id, url, h_cliente = t["id"], f"/tickets/{t['id']}", cli
        repuesto, estante = rep, est

        def iniciar(self, h=tec):
            _ok(client.post(f"{self.url}/tiempo/iniciar", headers=h))
            db = database.SessionLocal()       # que no sea de menos de un minuto
            db.query(models.TiempoTrabajo).filter_by(ticket_id=self.id, fin=None).update({"inicio": utcnow() - timedelta(minutes=10)})
            db.commit()
            db.close()

        def estado(self, valor, **extra):
            return client.put(f"{self.url}/status", headers=tec, json={"estado": valor, **extra})

        def guardar(self, donde=est):
            _ok(client.put(f"{self.url}/ubicacion", headers=tec, json={"ubicacion_id": donde}))

        def usar(self, cantidad):
            _ok(client.post(f"{self.url}/parts", headers=tec, json={"part_id": rep, "cantidad": cantidad}))

        def ver(self):
            return _ok(client.get(self.url, headers=tec))

        def stock(self):
            return next(p["stock"] for p in client.get("/parts/", headers=admin).json() if p["id"] == rep)

        def corriendo(self):
            return [r for r in _ok(client.get(f"{self.url}/tiempo", headers=tec))["registros"] if r["en_curso"]]

        def enviar(self):
            return _ok(client.post(f"{self.url}/envios", headers=tec, json={"destino": "Fábrica"}))["id"]

        def historial(self, h=tec):
            return [x["detalle"] or "" for x in _ok(client.get(f"{self.url}/history", headers=h))]

        def en_pendientes(self):
            p = _ok(client.get("/ubicaciones/pendientes", headers=tec))
            return self.id in [x["id"] for x in p["terminados_en_estante"]]
    T.tec, T.serie = tec, t["numero_serie"]
    return T()


def test_recorrido_completo(client, admin, taller, make_ticket):
    t = taller
    t.guardar()
    t.iniciar()
    t.iniciar(admin)                                         # dos personas trabajando a la vez
    _ok(client.put(f"{t.url}/diagnostic", headers=t.tec, json={"diagnostico": "Batería hinchada"}))
    p = _ok(client.post(f"/budget{t.url}/presupuesto", headers=t.tec, json={"items": [
        {"descripcion": "Batería", "cantidad": 2, "costo_interno": 100, "precio_cliente": 300, "repuesto_id": t.repuesto}]}))
    _ok(client.post(f"/budget{t.url}/presupuesto/mostrador", headers=t.tec, json={"version": p["version"]}))
    assert t.stock() == 3                                    # al aceptar en el mostrador se cargan los repuestos
    e = t.enviar()
    assert t.estado("Reparado").status_code == 400            # está en el fabricante
    _ok(client.post(f"/envios/{e}/recepcion", headers=t.tec, json={"resultado": "sin_falla", "ubicacion_id": t.estante}))
    assert t.ver()["estado"] == "Equipo recibido" and t.ver()["ubicacion_id"] == t.estante
    _ok(t.estado("Reparado"))
    assert len(t.corriendo()) == 2 and t.ver()["ubicacion_id"]  # listo no es entregado
    _ok(client.put(f"{t.url}/firmas/entrega", headers=t.tec, json={"imagen": firma_png()}))
    assert t.ver()["ubicacion_id"]                               # con el ticket abierto, firmar no lo mueve
    _ok(t.estado("Cerrado"))
    assert t.corriendo() == [] and t.ver()["ubicacion_id"] is None and t.stock() == 3
    assert not t.en_pendientes()
    assert len([d for d in t.historial() if d.startswith("Cronómetro de")]) == 2
    assert not [d for d in t.historial(t.h_cliente) if "ronómetro" in d or "Ubicación" in d]
    assert make_ticket(t.h_cliente, serie=t.serie)["reingreso_garantia"] is True


def test_recorrido_cancelado_a_mitad_de_camino(client, admin, taller, make_ticket):
    t = taller
    t.guardar()
    t.iniciar()
    t.usar(2)
    r = _ok(t.estado("Cancelado", devolver=[{"part_id": t.repuesto, "cantidad": 1}]))
    assert [p["cantidad"] for p in r["repuestos_usados"]] == [1] and t.stock() == 4
    db = database.SessionLocal()
    movs = db.query(models.StockMovimiento).filter_by(ticket_id=t.id, tipo="devolucion").all()
    assert [(m.cantidad, m.stock_anterior, m.stock_nuevo) for m in movs] == [(1, 3, 4)]
    db.close()
    assert t.corriendo() == []
    assert t.ver()["ubicacion_id"] == t.estante and t.en_pendientes()       # el equipo sigue en el taller
    _ok(client.put(f"{t.url}/firmas/entrega", headers=t.tec, json={"imagen": firma_png()}))
    assert t.ver()["ubicacion_id"] is None and not t.en_pendientes()               # se lo llevó
    assert make_ticket(t.h_cliente, serie=t.serie)["reingreso_garantia"] is False


def test_enviado_al_cliente_tambien_vacia_el_estante(taller):
    t = taller
    t.guardar()
    t.iniciar()
    _ok(t.estado("Enviado al cliente"))
    assert t.ver()["ubicacion_id"] is None and t.corriendo() == []


def test_devolver_todo_saca_el_repuesto_del_ticket(taller):
    t = taller
    t.usar(2)
    r = _ok(t.estado("Cancelado", devolver=[{"part_id": t.repuesto, "cantidad": 2}]))
    assert r["repuestos_usados"] == [] and t.stock() == 5
    # Repetir el pedido (doble clic) no devuelve dos veces
    _ok(t.estado("Cancelado", devolver=[{"part_id": t.repuesto, "cantidad": 2}]))
    assert t.stock() == 5


@pytest.mark.parametrize("estado, cantidad", [("Cancelado", 3), ("Cancelado", -1), ("Cerrado", 1)])
def test_devolucion_invalida_no_cambia_nada(taller, estado, cantidad):
    t = taller
    t.usar(2)
    antes = t.ver()["estado"]
    assert t.estado(estado, devolver=[{"part_id": t.repuesto, "cantidad": cantidad}]).status_code in (400, 422)
    assert t.stock() == 3 and t.ver()["estado"] == antes


def test_lo_que_quedo_en_un_estante_de_antes_se_ve(client, taller):
    """Un equipo cerrado antes de esta versión: no se vacía solo, aparece para sacarlo."""
    t = taller
    _ok(t.estado("Cerrado"))
    db = database.SessionLocal()
    db.get(models.Ticket, t.id).ubicacion_id = t.estante
    db.commit()
    db.close()
    assert t.en_pendientes()
    t.guardar(None)
    assert not t.en_pendientes()
