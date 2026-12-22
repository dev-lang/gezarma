"""Favoritos: la lista trae los tickets completos sin una consulta por cada uno."""
import contextlib
import uuid

from sqlalchemy import event

from backend.app import database


@contextlib.contextmanager
def contar_consultas():
    n = {"total": 0}

    def contar(*_a, **_k):
        n["total"] += 1
    event.listen(database.engine, "before_cursor_execute", contar)
    try:
        yield n
    finally:
        event.remove(database.engine, "before_cursor_execute", contar)


def test_consultas_constantes_al_listar_favoritos(client, admin, make_user, make_ticket):
    # Un técnico propio: sus favoritos son solo los de este test
    tec, datos = make_user(rol="tecnico")
    creados = []

    def crear(n):
        """Tickets de clientes, productos y repuestos distintos: nada queda ya cargado de otro."""
        for _ in range(n):
            cod = f"FAV-{uuid.uuid4().hex[:8]}"
            cliente, _u = make_user()
            prod = client.post("/products/", headers=admin, json={
                "marca": cod, "modelo": "M", "categoria": "Otros", "periodo_garantia_meses": 24}).json()
            part = client.post("/parts/", headers=admin, json={
                "nombre": cod, "codigo": cod, "stock": 5, "proveedor": "x", "precio": 1}).json()
            r = client.post("/tickets/", headers=cliente, json={
                "numero_serie": cod, "fecha_compra": "2026-01-01T00:00:00", "descripcion": "no enciende",
                "producto_id": prod["id"], "producto": f"{cod} M"})
            assert r.status_code == 200, r.text
            tid = r.json()["id"]
            assert client.put(f"/tickets/{tid}/assign", headers=admin, json={"tecnico_id": datos["id"]}).status_code == 200
            assert client.post(f"/tickets/{tid}/tags", headers=admin, json={"tag_nombre": "Garantía"}).status_code < 300
            assert client.post(f"/tickets/{tid}/parts", headers=admin, json={"part_id": part["id"], "cantidad": 1}).status_code < 300
            assert client.post(f"/favorites/{tid}", headers=tec).status_code == 201
            creados.append(tid)

    crear(2)
    with contar_consultas() as pocos:
        assert len(client.get("/favorites/", headers=tec).json()) == 2
    crear(8)
    with contar_consultas() as muchos:
        lista = client.get("/favorites/", headers=tec).json()
    assert [t["id"] for t in lista] == creados[::-1]          # el último marcado, primero
    # Los mismos datos que el detalle de cada ticket
    assert lista == [client.get(f"/tickets/{i}", headers=tec).json() for i in creados[::-1]]
    assert all(t["es_favorito"] and t["garantia_meses"] == 24 for t in lista)
    assert muchos["total"] == pocos["total"] <= 12, (pocos, muchos)
