"""Filtros de la lista de tickets (services/filtros.py): la lista, los contadores de
estado y de rápidos y la exportación aplican los mismos filtros."""
import uuid
from datetime import timedelta

from backend.app import database, models
from backend.app.timeutils import utcnow


def _lote(make_user, make_ticket, n=6):
    """n tickets de un cliente nuevo, con una serie común para acotar las consultas (q=)."""
    cli_h, cli = make_user("cliente")
    tec_h, tec = make_user("tecnico")
    marca = "F" + uuid.uuid4().hex[:8].upper()
    ids = [make_ticket(cli_h, serie=f"{marca}-{i}")["id"] for i in range(n)]
    return marca, ids, cli_h, cli, tec_h, tec


def _cambiar(ids, **por_ticket):
    db = database.SessionLocal()
    try:
        for i, cambios in por_ticket.items():
            t = db.get(models.Ticket, ids[int(i[1:])])
            for k, v in cambios.items():
                setattr(t, k, v)
        db.commit()
    finally:
        db.close()


def _rmas(client, h, **params):
    r = client.get("/tickets/", headers=h, params=params)
    assert r.status_code == 200, r.text
    return sorted(t["id"] for t in r.json()), int(r.headers["X-Total-Count"])


def test_filtros_combinados(client, admin, make_user, make_ticket):
    marca, ids, _, _, tec_h, tec = _lote(make_user, make_ticket)
    ahora = utcnow()
    _cambiar(ids,
             t0={"estado": "En diagnóstico", "tecnico_asignado": tec["id"], "prioridad": "Alta"},
             t1={"estado": "Esperando repuestos", "tecnico_asignado": tec["id"], "prioridad": "Normal"},
             t2={"estado": "En diagnóstico", "prioridad": "Alta", "en_garantia": False},
             t3={"estado": "Reparado", "fecha_creacion": ahora - timedelta(days=40)},
             t4={"estado": "Cerrado", "fecha_creacion": ahora - timedelta(days=10)})
    # varios estados (repetido o con coma) y técnico
    assert _rmas(client, admin, q=marca, estado=["En diagnóstico", "Esperando repuestos"])[0] == sorted(ids[:3])
    assert _rmas(client, admin, q=marca, estado="En diagnóstico,Esperando repuestos", tecnico=tec["id"])[0] == sorted(ids[:2])
    assert _rmas(client, tec_h, q=marca, tecnico="yo")[0] == sorted(ids[:2])
    assert ids[5] in _rmas(client, admin, q=marca, tecnico="ninguno")[0]
    assert _rmas(client, admin, q=marca, prioridad="Alta")[0] == sorted([ids[0], ids[2]])
    assert _rmas(client, admin, q=marca, garantia="no")[0] == [ids[2]]
    # fechas: más de 30 días, ingresados en los últimos 7
    assert _rmas(client, admin, q=marca, dias_min=30)[0] == [ids[3]]
    recientes, total = _rmas(client, admin, q=marca, ingreso="7d")
    assert ids[3] not in recientes and ids[4] not in recientes and total == 4
    # el nombre viejo del parámetro sigue andando
    assert _rmas(client, admin, q=marca, status="Reparado")[0] == [ids[3]]
    # los chips de estado cuentan con los demás filtros, sin el de estado
    r = client.get("/tickets/stats/resumen", headers=admin, params={"q": marca, "prioridad": "Alta", "estado": "Cerrado"}).json()
    assert r["por_estado"] == {"En diagnóstico": 2} and r["total"] == 2


def test_filtros_rapidos_y_contadores(client, admin, make_user, make_ticket):
    marca, ids, _, _, tec_h, tec = _lote(make_user, make_ticket)
    ahora = utcnow()
    _cambiar(ids,
             t0={"deadline_sla": ahora - timedelta(hours=3), "tecnico_asignado": tec["id"]},
             t1={"deadline_sla": ahora + timedelta(hours=2), "tecnico_asignado": tec["id"]},
             t2={"estado": "Reparado", "fecha_listo": ahora - timedelta(days=9), "tecnico_asignado": tec["id"]},
             t3={"reingreso_de": ids[2], "reingreso_garantia": True, "tecnico_asignado": tec["id"]},
             t4={"estado": "Cerrado", "deadline_sla": ahora - timedelta(days=2)},
             t5={"fecha_creacion": ahora - timedelta(days=3)})
    db = database.SessionLocal()
    try:
        db.add(models.Presupuesto(ticket_id=ids[1], estado="enviado", version=1,
                                  fecha_creacion=ahora - timedelta(days=4), fecha_actualizacion=ahora - timedelta(days=3)))
        db.commit()
    finally:
        db.close()
    assert _rmas(client, admin, q=marca, rapido="sla_vencido")[0] == [ids[0]]           # el cerrado no cuenta
    assert _rmas(client, admin, q=marca, rapido="sla_por_vencer")[0] == [ids[1]]
    assert _rmas(client, admin, q=marca, rapido="listos_sin_retirar")[0] == [ids[2]]
    assert _rmas(client, admin, q=marca, rapido="reingresos")[0] == [ids[3]]
    assert _rmas(client, admin, q=marca, rapido="presupuesto_sin_respuesta")[0] == [ids[1]]
    assert _rmas(client, admin, q=marca, rapido="sin_asignar")[0] == [ids[5]]            # t4 está cerrado
    assert ids[5] not in _rmas(client, admin, q=marca, rapido="hoy")[0]
    # «En proceso» y «Cerrados» (los de las tarjetas del panel) dan lo mismo que el resumen
    res = client.get("/tickets/stats/resumen", headers=admin, params={"q": marca}).json()
    assert _rmas(client, admin, q=marca, rapido="en_proceso") == ([ids[2]], res["en_proceso"])
    assert _rmas(client, admin, q=marca, rapido="cerrados") == ([ids[4]], res["cerrados"])
    # se combinan entre sí (AND)
    assert _rmas(client, tec_h, q=marca, rapido=["mios", "sla_por_vencer"])[0] == [ids[1]]
    # contadores: cada rápido con los demás filtros
    n = {r["id"]: r["n"] for r in client.get("/tickets/filtros/rapidos", headers=tec_h, params={"q": marca}).json()}
    assert n["mios"] == 4 and n["sla_vencido"] == 1 and n["sin_asignar"] == 1 and n["reingresos"] == 1
    n2 = {r["id"]: r["n"] for r in client.get("/tickets/filtros/rapidos", headers=tec_h,
                                                 params={"q": marca, "rapido": "mios", "estado": "Reparado"}).json()}
    assert n2["listos_sin_retirar"] == 1 and n2["mios"] == 1 and n2["sla_vencido"] == 0


def test_cliente_y_validaciones(client, admin, make_user, make_ticket):
    marca, ids, cli_h, _, _, _ = _lote(make_user, make_ticket, n=2)
    otro_h, _ = make_user("cliente")
    assert _rmas(client, otro_h, q=marca)[0] == []                     # los filtros no saltean el "solo los suyos"
    assert _rmas(client, cli_h, q=marca)[0] == sorted(ids)
    assert client.get("/tickets/filtros/rapidos", headers=cli_h).status_code == 403
    for malo in ({"rapido": "no_existe"}, {"garantia": "quizas"}, {"desde": "13/12/2026"}, {"ingreso": "ayer"}, {"tecnico": "pepe"}):
        assert client.get("/tickets/", headers=admin, params=malo).status_code == 400, malo


def test_exportar_con_filtros(client, admin, make_user, make_ticket):
    marca, ids, _, _, _, _ = _lote(make_user, make_ticket, n=3)
    _cambiar(ids, t0={"prioridad": "Urgente"})
    r = client.get("/export/tickets", headers=admin, params={"formato": "csv", "q": marca, "prioridad": "Urgente"})
    assert r.status_code == 200
    filas = [l for l in r.text.splitlines()[1:] if l.strip()]
    assert len(filas) == 1 and f"{marca}-0" in filas[0]


def test_opciones_del_panel(client, admin, make_user):
    _, tec = make_user("tecnico")
    cli_h, _ = make_user("cliente")
    r = client.get("/tickets/filtros/opciones", headers=admin)
    assert r.status_code == 200
    o = r.json()
    assert any(t["id"] == tec["id"] for t in o["tecnicos"])
    assert o["prioridades"][0] == "Urgente" and "30d" in o["ingresos"]
    assert {"categorias", "etiquetas", "ubicaciones"} <= set(o)
    assert client.get("/tickets/filtros/opciones", headers=cli_h).status_code == 403


# ── Trabados ─────────────────────────────────────────────────────────────────
def _entro_hace(ticket_id, dias):
    """El último cambio de estado del ticket pasó a ser de hace `dias`."""
    db = database.SessionLocal()
    H = models.HistorialEstado
    fecha = utcnow() - timedelta(days=dias)
    db.query(H).filter(H.ticket_id == ticket_id, H.fecha > fecha).update({"fecha": fecha})
    db.commit()
    db.close()


def test_trabados_son_los_que_no_cambian_de_estado(client, admin, make_user, make_ticket):
    marca, ids, _, _, _, tec = _lote(make_user, make_ticket, 7)

    def trabados():
        return _rmas(client, admin, q=marca, rapido="trabados")[0]

    def pasar(i, estado):
        assert client.put(f"/tickets/{ids[i]}/status", headers=admin, json={"estado": estado}).status_code == 200
    for i, estado in enumerate(["Esperando repuestos", "Esperando repuestos", "Cerrado", "Enviado al cliente", "Reparado"]):
        pasar(i, estado)
        _entro_hace(ids[i], 8 if i != 1 else 6)
    viejo = {"fecha_creacion": utcnow() - timedelta(days=30)}
    _cambiar(ids, t4={"fecha_listo": utcnow() - timedelta(days=8)}, t5=viejo, t6=viejo)
    _entro_hace(ids[5], 30)
    db = database.SessionLocal()                 # sin historial: cuenta desde el ingreso
    db.query(models.HistorialEstado).filter_by(ticket_id=ids[6]).delete()
    db.commit()
    db.close()
    assert trabados() == sorted([ids[0], ids[5], ids[6]])
    n = {r["id"]: r["n"] for r in client.get("/tickets/filtros/rapidos", headers=admin, params={"q": marca}).json()}
    assert n["trabados"] == 3 and n["listos_sin_retirar"] == 1
    # Lo que no es cambiar el estado no lo saca; cambiar el estado, sí
    client.post(f"/tickets/{ids[0]}/comments", headers=admin, json={"comentario": "sigue igual", "is_internal": True})
    client.put(f"/tickets/{ids[0]}/assign", headers=admin, json={"tecnico_id": tec["id"]})
    assert ids[0] in trabados()
    pasar(0, "En reparación")
    assert ids[0] not in trabados()


def test_listos_sin_retirar_solo_los_que_siguen_listos(client, admin, make_user, make_ticket):
    marca, ids, *_ = _lote(make_user, make_ticket, 4)
    listo = {"estado": "Reparado", "fecha_listo": utcnow() - timedelta(days=9)}
    _cambiar(ids, t0=listo, t1={**listo, "estado": "En reparación"}, t2={**listo, "estado": "Enviado al cliente"},
             t3={"estado": "Esperando repuestos"})
    for i in ids:
        _entro_hace(i, 9)
    assert _rmas(client, admin, q=marca, rapido="listos_sin_retirar")[0] == [ids[0]]
    # Todo lo abierto con 7 días o más en su estado está en uno de los dos, y no en ambos
    assert _rmas(client, admin, q=marca, rapido="trabados")[0] == sorted([ids[1], ids[3]])
    # Si se cambia el estado para retirar, los que ya estaban ahí no tienen fecha de listo: salen en Trabados
    client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Esperando repuestos"})
    try:
        assert _rmas(client, admin, q=marca, rapido="listos_sin_retirar")[0] == []
        assert _rmas(client, admin, q=marca, rapido="trabados")[0] == sorted([ids[0], ids[1], ids[3]])
    finally:
        client.put("/config/ajustes", headers=admin, json={"retiro_estado": "Reparado"})
