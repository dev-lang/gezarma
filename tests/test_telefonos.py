"""Un teléfono se reconoce escrito de cualquier forma, y uno repetido dice de quién es sin cortar el paso."""
import json
import pathlib
import shutil
import subprocess
import uuid

import pytest

from backend.app import database, models
from backend.app.services import telefonos
from test_recepcion import EQUIPO, _nuevo

RAIZ = pathlib.Path(__file__).resolve().parent.parent
CASOS = json.loads((RAIZ / "tests" / "datos" / "telefonos.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: f"{c['prefijo']}:{c['telefono']}")
def test_la_clave_de_cada_forma_de_escribirlo(caso):
    assert telefonos.numero(caso["telefono"], caso["prefijo"]) == caso["numero"]
    assert telefonos.clave(caso["telefono"], caso["prefijo"]) == caso["clave"]


@pytest.mark.skipif(not shutil.which("node"), reason="sin Node no se prueba whatsapp.js con los mismos casos")
def test_whatsapp_js_da_lo_mismo_que_el_servidor():
    programa = """
        const fs = require('fs'), [,, js, casos] = process.argv;
        globalThis.window = {};
        const W = new Function(fs.readFileSync(js, 'utf8') + ';return WhatsApp;')();
        console.log(JSON.stringify(JSON.parse(fs.readFileSync(casos, 'utf8')).map(c => W.numero(c.telefono, c.prefijo))));"""
    r = subprocess.run(["node", "-", str(RAIZ / "frontend/js/whatsapp.js"), str(RAIZ / "tests/datos/telefonos.json")],
                       input=programa, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [c["numero"] for c in CASOS]


def _numero():
    return f"{uuid.uuid4().int % 10**8:08d}"


def _formas(n):
    return f"11{n}", f"011 15 {n[:4]}-{n[4:]}", f"+54 9 11 {n[:4]}-{n[4:]}", f"11 {n[:4]}.{n[4:]}"


def _ingresar(client, h, **cliente):
    return client.post("/mostrador/ingreso", headers=h, json={
        "cliente_nuevo": _nuevo(**cliente), "ticket": {**EQUIPO, "numero_serie": f"TEL-{uuid.uuid4().hex[:8]}"}})


@pytest.fixture
def ficha(client, admin):
    def crear(telefono=None, nombre=None, **cambios):
        nombre = nombre or f"Ficha {uuid.uuid4().hex[:6]}"
        uid = _ingresar(client, admin, nombre=nombre, telefono="", email=f"t{uuid.uuid4().hex[:8]}@test.com").json()["usuario_id"]
        if telefono or cambios:
            assert client.patch(f"/users/{uid}", headers=admin, json={"telefono": telefono, "otra_persona": True, **cambios}).status_code == 200
        return uid, nombre
    return crear


def test_el_mostrador_dice_de_quien_es_y_deja_seguir(client, admin, ficha):
    formas = _formas(_numero())
    uid, nombre = ficha(formas[0])
    for forma in formas:
        r = _ingresar(client, admin, telefono=forma)
        d = r.json()["detail"]
        assert r.status_code == 409 and nombre in d["mensaje"]
        assert d["clientes"] == [{"id": uid, "nombre": nombre, "activo": True}]        # nada más que eso
    r = _ingresar(client, admin, telefono=formas[2], otra_persona=True)
    assert r.status_code == 200 and r.json()["usuario_id"] != uid
    # Con dos fichas, las dice todas; la deshabilitada también, marcada
    client.patch(f"/users/{uid}", headers=admin, json={"activo": False})
    d = _ingresar(client, admin, telefono=formas[1]).json()["detail"]
    assert {(c["id"], c["activo"]) for c in d["clientes"]} == {(uid, False), (r.json()["usuario_id"], True)}
    assert "deshabilitada" not in d["mensaje"]


def test_si_la_unica_esta_deshabilitada_tambien_se_puede_seguir(client, admin, ficha):
    n = _formas(_numero())
    _, nombre = ficha(n[0], activo=False)
    d = _ingresar(client, admin, telefono=n[1]).json()["detail"]
    assert nombre in d["mensaje"] and "deshabilitada" in d["mensaje"] and "administrador" in d["mensaje"]
    assert _ingresar(client, admin, telefono=n[1], otra_persona=True).status_code == 200


def test_dos_numeros_sin_codigo_de_area_no_se_confunden(client, admin, ficha):
    a, b = f"4{_numero()[1:]}", f"5{_numero()[1:]}"
    ficha(a)
    assert _ingresar(client, admin, telefono=b).status_code == 200
    assert _ingresar(client, admin, telefono=f"{a[:4]}-{a[4:]}").status_code == 409


def test_el_telefono_de_alguien_del_taller_no_cuenta(client, admin, make_user):
    _, tec = make_user(rol="tecnico")
    tel = _formas(_numero())[0]
    client.patch(f"/users/{tec['id']}", headers=admin, json={"telefono": tel})
    assert _ingresar(client, admin, telefono=tel).status_code == 200


@pytest.mark.parametrize("ruta", ["/users/{}", "/users/{}/profile"])
def test_al_editar_avisa_y_solo_si_el_telefono_cambio(client, admin, ficha, ruta):
    formas = _formas(_numero())
    ana, nombre = ficha(formas[0])
    beto, _ = ficha()
    url = ruta.format(beto)
    r = client.patch(url, headers=admin, json={"telefono": formas[3]})
    assert r.status_code == 409 and r.json()["detail"]["clientes"][0]["id"] == ana and nombre in r.json()["detail"]["mensaje"]
    r = client.patch(url, headers=admin, json={"telefono": formas[3], "otra_persona": True})
    assert r.status_code == 200 and telefonos.clave(r.json()["telefono"], "549") == telefonos.clave(formas[0], "549")
    assert "otra_persona" not in r.json()
    # Con el mismo número ya cargado, cambiar otra cosa no vuelve a preguntar
    r = client.patch(url, headers=admin, json={"telefono": r.json()["telefono"], "email": f"n{uuid.uuid4().hex[:6]}@test.com"})
    assert r.status_code == 200


def test_un_telefono_viejo_que_no_cumple_no_impide_guardar_lo_demas(client, admin, ficha):
    uid, _ = ficha()
    db = database.SessionLocal()
    db.query(models.Usuario).filter_by(id=uid).update({"telefono": "preguntar a la hija"})
    db.commit()
    db.close()
    for ruta in (f"/users/{uid}", f"/users/{uid}/profile"):
        r = client.patch(ruta, headers=admin, json={"nombre": "Otro Nombre", "telefono": "preguntar a la hija"})
        assert r.status_code == 200 and r.json()["telefono"] == "preguntar a la hija"


@pytest.mark.parametrize("malo", ["11 5555-ABCD", "--", "1234567", "1234567890123456", "++5491155550000"])
def test_el_formato_se_revisa_igual_por_los_tres_caminos(client, admin, ficha, malo):
    uid, _ = ficha()
    r = [_ingresar(client, admin, telefono=malo)] + [client.patch(ruta, headers=admin, json={"telefono": malo})
                                                     for ruta in (f"/users/{uid}", f"/users/{uid}/profile")]
    assert [x.status_code for x in r] == [400] * 3 and len({x.json()["detail"] for x in r}) == 1
    assert "Teléfono inválido" in r[0].json()["detail"]


def test_al_cliente_que_edita_el_suyo_no_se_le_dice_nada(client, admin, ficha, make_user):
    formas = _formas(_numero())
    ficha(formas[0])
    h, u = make_user()
    r = client.patch(f"/users/{u['id']}/profile", headers=h, json={"telefono": formas[0]})
    assert r.status_code == 200 and "Ficha" not in r.text
