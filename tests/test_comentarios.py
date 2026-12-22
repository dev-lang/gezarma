"""Comentarios del ticket: orden del hilo, consultas constantes y notas internas."""
from datetime import timedelta

from backend.app import models
from backend.app.database import SessionLocal
from backend.app.timeutils import utcnow
from test_rendimiento import contar_consultas


def _cargar(ticket_id, filas):
    """Guarda comentarios directo en la base. `filas`: (usuario_id, texto, minutos)."""
    base = utcnow()
    with SessionLocal() as db:
        for usuario_id, texto, minutos in filas:
            db.add(models.Comentario(ticket_id=ticket_id, usuario_id=usuario_id, comentario=texto,
                                     fecha=base + timedelta(minutes=minutos)))
            db.flush()   # uno por uno: el id sigue el orden de la lista
        db.commit()


def test_orden_del_mas_viejo_al_mas_nuevo(client, admin, make_user, make_ticket):
    h, cli = make_user()
    t = make_ticket(h, serie="COM-ORD")
    # Cargados fuera de orden, y dos con la misma fecha: desempata el id
    _cargar(t["id"], [(cli["id"], "tercero", 30), (cli["id"], "primero", 10),
                      (cli["id"], "segundo a", 20), (cli["id"], "segundo b", 20)])
    for quien in (h, admin):
        r = client.get(f"/tickets/{t['id']}/comments/", headers=quien).json()
        assert [c["comentario"] for c in r] == ["primero", "segundo a", "segundo b", "tercero"]


def test_consultas_constantes_con_muchos_autores(client, admin, make_user, make_ticket):
    h, _ = make_user()
    autores = [make_user(rol="tecnico")[1] for _ in range(20)]
    pocos, muchos = make_ticket(h, serie="COM-2"), make_ticket(h, serie="COM-20")
    _cargar(pocos["id"], [(a["id"], "hola", i) for i, a in enumerate(autores[:2])])
    _cargar(muchos["id"], [(a["id"], "hola", i) for i, a in enumerate(autores)])
    with contar_consultas() as con_dos:
        assert len(client.get(f"/tickets/{pocos['id']}/comments/", headers=admin).json()) == 2
    with contar_consultas() as con_veinte:
        r = client.get(f"/tickets/{muchos['id']}/comments/", headers=admin).json()
    assert [c["usuario_nombre"] for c in r] == [a["nombre"] for a in autores]
    assert con_veinte["total"] == con_dos["total"] <= 4, (con_dos, con_veinte)


def test_el_cliente_no_ve_las_notas_internas(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h, serie="COM-INT")
    for texto, interna in (("recibido", False), ("ojo con la placa", True), ("listo", False)):
        r = client.post(f"/tickets/{t['id']}/comments/", headers=admin,
                        json={"comentario": texto, "is_internal": interna})
        assert r.status_code == 200, r.text
    url = f"/tickets/{t['id']}/comments/"
    assert [c["comentario"] for c in client.get(url, headers=h).json()] == ["recibido", "listo"]
    assert [c["comentario"] for c in client.get(url, headers=admin).json()] == ["recibido", "ojo con la placa", "listo"]
