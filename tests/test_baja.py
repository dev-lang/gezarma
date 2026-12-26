"""Se fue alguien del taller: sus sesiones no reviven y el dueño ve qué más tiene que cerrar."""
import uuid
import zipfile
from datetime import timedelta

import pytest

from backend.app import config, database, models
from backend.app.services import backups
from backend.app.timeutils import utcnow
from conftest import login


def _entra(client, h):
    return client.get("/users/me/panel", headers=h).status_code


def test_deshabilitar_y_volver_a_habilitar_no_revive_sus_sesiones(client, admin, make_user):
    celular, u = make_user("tecnico")
    compu = login(client, u["username"], "secret1")
    assert client.patch(f"/users/{u['id']}", headers=admin, json={"activo": False}).status_code == 200
    assert _entra(client, celular) == 401
    assert client.patch(f"/users/{u['id']}", headers=admin, json={"activo": True}).status_code == 200
    assert _entra(client, celular) == _entra(client, compu) == 401
    nueva = login(client, u["username"], "secret1")
    assert _entra(client, nueva) == 200
    # Guardar otra cosa, o lo mismo, no le cierra la sesión
    assert client.patch(f"/users/{u['id']}", headers=admin, json={"activo": True, "nombre": "Otro Nombre"}).status_code == 200
    assert _entra(client, nueva) == 200


def test_la_sesion_abierta_de_una_cuenta_deshabilitada_dice_por_que(client, admin, make_user):
    """La pantalla de ingreso muestra este texto: «no es válida» haría pensar en una falla."""
    h, u = make_user("tecnico")
    client.patch(f"/users/{u['id']}", headers=admin, json={"activo": False})
    r = client.get("/users/me/panel", headers=h)
    assert r.status_code == 401 and "deshabilitada" in r.json()["detail"]
    client.patch(f"/users/{u['id']}", headers=admin, json={"activo": True})
    assert "deshabilitada" not in client.get("/users/me/panel", headers=h).json()["detail"]


def test_cerrar_sesion_en_todos_los_dispositivos(client, make_user):
    celular, u = make_user("tecnico")
    compu = login(client, u["username"], "secret1")
    otro, _ = make_user("tecnico")
    assert client.post("/users/me/cerrar-sesiones", headers=compu).status_code == 204
    assert _entra(client, celular) == _entra(client, compu) == 401 and _entra(client, otro) == 200
    assert login(client, u["username"], "secret1")
    assert client.post("/users/me/cerrar-sesiones").status_code == 401


@pytest.fixture
def otro_admin(client, make_user):
    h, u = make_user("administrador")
    yield h, u
    with database.SessionLocal() as db:             # que no quede: los avisos van a todos los administradores
        db.query(models.BiToken).filter_by(creado_por=u["id"]).delete()
        db.query(models.Usuario).filter_by(id=u["id"]).update({"activo": False})
        db.commit()


def test_que_queda_a_nombre_de_quien_se_va(client, admin, otro_admin, make_user, make_ticket):
    h, u = otro_admin
    url = f"/users/{u['id']}/baja"
    assert client.get(url, headers=admin).json() == {"tickets_abiertos": 0, "accesos_bi": []}
    cli, _ = make_user()
    tickets = [make_ticket(cli, serie=f"BAJA-{i}") for i in range(3)]
    with database.SessionLocal() as db:
        db.query(models.Ticket).filter(models.Ticket.id.in_([t["id"] for t in tickets])).update({"tecnico_asignado": u["id"]})
        db.commit()
    client.put(f"/tickets/{tickets[0]['id']}/status", headers=admin, json={"estado": "Cancelado"})
    sigue = client.post("/bi/tokens", headers=h, json={"nombre": "Ventas", "incluir_clientes": True}).json()
    cortado = client.post("/bi/tokens", headers=h, json={"nombre": "Viejo"}).json()
    client.delete(f"/bi/tokens/{cortado['id']}", headers=h)
    del_dueno = client.post("/bi/tokens", headers=admin, json={"nombre": "Del dueño"}).json()
    try:
        assert client.get(url, headers=admin).json() == {
            "tickets_abiertos": 2, "accesos_bi": [{"id": sigue["id"], "nombre": "Ventas", "incluir_clientes": True}]}
    finally:
        client.delete(f"/bi/tokens/{del_dueno['id']}", headers=admin)
    assert client.get("/users/999999/baja", headers=admin).status_code == 404


def test_lo_ve_solo_un_administrador(client, make_user):
    for rol in ("tecnico", "cliente"):
        h, u = make_user(rol)
        assert client.get(f"/users/{u['id']}/baja", headers=h).status_code == 403


def test_ultimo_ingreso(client, admin, make_user):
    _, u = make_user("tecnico")

    def ultimo():
        return next(x for x in client.get("/users/", headers=admin).json() if x["id"] == u["id"])["ultimo_ingreso"]
    primero = ultimo()                                  # make_user entra una vez
    assert primero
    with database.SessionLocal() as db:
        db.query(models.LoginAttempt).filter_by(username=u["username"]).update({"fecha": utcnow() - timedelta(days=40)})
        db.commit()
    viejo = ultimo()
    assert viejo < primero
    login(client, u["username"], "mala")                # equivocarse no es entrar
    assert ultimo() == viejo
    nombre = f"nunca_{uuid.uuid4().hex[:6]}"
    u = client.post("/register", headers=admin, json={"username": nombre, "nombre": "Nunca Entró", "email": f"{nombre}@t.com",
                                                      "password": "secret1", "rol": "tecnico"}).json()
    assert ultimo() is None


def test_la_copia_avisa_que_vuelven_los_accesos(client, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "copias")
    with zipfile.ZipFile(backups.ruta(backups.crear()["nombre"])) as z:
        leeme = " ".join(z.read("LEEME.txt").decode().split())
    despues = leeme[leeme.index("DESPUÉS DE RESTAURAR"):]
    assert "diste de baja" in despues and "Power BI" in despues and "datos de clientes" in despues
