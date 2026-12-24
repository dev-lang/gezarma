"""Qué es un trabajo terminado, estados que el sistema necesita y traspaso entre técnicos."""
import pytest

from backend.app import database, models


@pytest.fixture
def estado(client, admin):
    """Crea estados propios y devuelve los del sistema a como estaban al terminar."""
    creados, tocados = [], []

    def de(valor):
        return next(e for e in client.get("/config/estados", headers=admin).json() if e["valor"] == valor)

    def crear(valor, final=False):
        r = client.post("/config/estados", headers=admin, json={"valor": valor, "etiqueta": valor, "color": "#123456",
                                                                "orden": 90, "es_final": final, "activo": True})
        assert r.status_code == 200, r.text
        creados.append(r.json()["id"])

    def activar(valor, activo):
        e = de(valor)
        return client.patch(f"/config/estados/{e['id']}", headers=admin,
                            json={**{k: e[k] for k in ("valor", "etiqueta", "color", "orden", "es_final")}, "activo": activo})

    def forzar(valor, activo):
        """Como quedó en una base de antes de esta regla."""
        db = database.SessionLocal()
        db.query(models.TicketStatusConfig).filter_by(valor=valor).update({"activo": activo})
        db.commit()
        db.close()
        tocados.append(valor)
    yield type("E", (), dict(crear=staticmethod(crear), activar=staticmethod(activar), forzar=staticmethod(forzar), de=staticmethod(de)))
    for v in set(tocados):
        forzar(v, True)
    db = database.SessionLocal()
    for i in creados:
        e = db.get(models.TicketStatusConfig, i)
        if not e:
            continue
        db.query(models.Ticket).filter_by(estado=e.valor).update({"estado": "Cerrado"})
        db.delete(e)
    db.commit()
    db.close()


def _pasar(client, h, t, a):
    r = client.put(f"/tickets/{t['id']}/status", headers=h, json={"estado": a})
    assert r.status_code == 200, r.text


def test_reingreso_con_un_final_propio(client, admin, estado, make_user, make_ticket):
    h, _ = make_user()
    estado.crear("Entregado en mano", final=True)
    _pasar(client, admin, make_ticket(h, serie="FIN-1"), "Entregado en mano")
    assert make_ticket(h, serie="FIN-1")["reingreso_garantia"] is True
    _pasar(client, admin, make_ticket(h, serie="FIN-2"), "Cancelado")
    assert make_ticket(h, serie="FIN-2")["reingreso_garantia"] is False


def test_los_contadores_siguen_contando_lo_mismo(client, admin, estado, make_user, make_ticket):
    h, _ = make_user()
    estado.crear("Entregado en mano", final=True)
    for a in ("Entregado en mano", "Cerrado", "Cancelado", "Enviado al cliente", "En reparación"):
        _pasar(client, admin, make_ticket(h), a)
    d = client.get("/tickets/stats/resumen", headers=h).json()
    assert (d["total"], d["cerrados"], d["en_proceso"]) == (5, 2, 2)      # Enviado no suma en Cerrados


@pytest.mark.parametrize("valor", ["En servicio técnico oficial", "Equipo recibido", "Cerrado", "Cancelado", "Reparado"])
def test_no_se_desactiva_un_estado_que_usa_el_sistema(client, estado, valor):
    r = estado.activar(valor, False)
    assert r.status_code == 400 and "No se puede desactivar" in r.json()["detail"]
    assert estado.de(valor)["activo"] is True


def test_no_se_elige_para_retirar_un_estado_desactivado(client, admin, estado):
    assert estado.activar("Esperando repuestos", False).status_code == 200
    try:
        r = client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Esperando repuestos"})
        assert r.status_code == 400 and "desactivado" in str(r.json()["detail"])
        # Quien ya lo tenga así puede seguir guardando los demás ajustes de esa pantalla
        estado.forzar("Reparado", False)
        assert client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Reparado"}).status_code == 200
    finally:
        estado.activar("Esperando repuestos", True)


def test_la_vuelta_del_fabricante_entra_aunque_el_estado_este_desactivado(client, admin, estado, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    estado.forzar("En servicio técnico oficial", False)
    estado.forzar("Equipo recibido", False)
    e = client.post(f"/tickets/{t['id']}/envios", headers=admin, json={"destino": "Fábrica"})
    assert e.status_code in (200, 201), e.text
    r = client.post(f"/envios/{e.json()['id']}/recepcion", headers=admin, json={"resultado": "reparado"})
    assert r.status_code == 200, r.text
    assert client.get(f"/tickets/{t['id']}", headers=admin).json()["estado"] == "Equipo recibido"


def test_al_reasignar_se_entera_cada_tecnico_una_vez(client, admin, make_user, make_ticket):
    h, _ = make_user()
    a_h, a = make_user(rol="tecnico")
    b_h, b = make_user(rol="tecnico")
    t = make_ticket(h)

    def asignar(quien, a_quien):
        assert client.put(f"/tickets/{t['id']}/assign", headers=quien, json={"tecnico_id": a_quien}).status_code == 200

    def avisos(quien):
        return [n for n in client.get("/notifications/", headers=quien).json() if n["tipo"] == "asignacion"]
    asignar(admin, a["id"])
    assert len(avisos(a_h)) == 1 and len(avisos(h)) == 1
    client.post(f"/tickets/{t['id']}/tiempo/iniciar", headers=a_h)
    asignar(admin, b["id"])
    assert len(avisos(b_h)) == 1 and len(avisos(h)) == 2
    assert len(avisos(a_h)) == 2
    ultimo = avisos(a_h)[0]
    assert b["nombre"] in ultimo["mensaje"] and "cronómetro" in ultimo["mensaje"]
    assert client.get("/tiempo/actual", headers=a_h).json()["ticket_id"] == t["id"]     # no se pausa solo
    asignar(b_h, a["id"])                                    # lo pasa el propio técnico: a él no se le avisa
    assert len(avisos(b_h)) == 1 and len(avisos(a_h)) == 3
    asignar(admin, None)
    assert "sin técnico" in avisos(a_h)[0]["mensaje"]


def test_un_estado_que_figura_en_el_historial_no_se_borra_ni_cambia_de_valor(client, admin, estado, make_user, make_ticket):
    h, _ = make_user()
    estado.crear("Entregado", final=True)
    estado.crear("Nunca usado")
    t = make_ticket(h)
    _pasar(client, admin, t, "Entregado")
    _pasar(client, admin, t, "Cerrado")                      # hoy no hay ningún ticket en «Entregado»
    e = estado.de("Entregado")
    cuerpo = {k: e[k] for k in ("valor", "etiqueta", "color", "orden", "es_final", "activo")}
    r = client.delete(f"/config/estados/{e['id']}", headers=admin)
    assert r.status_code == 400 and "desactivalo" in r.json()["detail"].lower()
    r = client.patch(f"/config/estados/{e['id']}", headers=admin, json={**cuerpo, "valor": "Retirado"})
    assert r.status_code == 400 and "historial" in r.json()["detail"]
    assert client.patch(f"/config/estados/{e['id']}", headers=admin, json={**cuerpo, "etiqueta": "Se lo llevó"}).status_code == 200
    n = estado.de("Nunca usado")
    assert client.delete(f"/config/estados/{n['id']}", headers=admin).status_code == 204


def test_no_hay_dos_estados_que_solo_cambian_en_mayusculas(client, admin, estado):
    estado.crear("Entregado")
    r = client.post("/config/estados", headers=admin, json={"valor": " ENTREGADO", "etiqueta": "x", "color": "#123456",
                                                            "orden": 91, "es_final": False, "activo": True})
    assert r.status_code == 400 and "Ya existe" in r.json()["detail"]


def test_power_bi_sabe_que_estados_son_finales(client, admin, estado):
    from test_bi import _basic, _token
    estado.crear("Entregado", final=True)
    filas = client.get("/bi/v1/estados", headers=_basic(_token(client, admin)["token"])).json()["value"]
    finales = {f["valor"]: f["es_final"] for f in filas}
    assert finales["Entregado"] is True and finales["Cerrado"] is True and finales["Nuevo"] is False
    assert set(filas[0]) == {"id", "valor", "etiqueta", "orden", "es_final", "activo"}
