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


def _whatsapp_js(expresion, activo=True):
    """El valor de `expresion` en Node, con W = WhatsApp y los `casos` del JSON."""
    if not shutil.which("node"):
        pytest.skip("sin Node no se prueba whatsapp.js con los mismos casos")
    programa = f"""
        const fs = require('fs'), [,, js, archivo] = process.argv, casos = JSON.parse(fs.readFileSync(archivo, 'utf8'));
        Object.assign(globalThis, {{ window: {{}}, esc: x => x, icono: () => '', I18N: {{ t: x => x }},
            api: {{ request: async () => ({{ whatsapp_activo: {str(activo).lower()}, whatsapp_prefijo: '549' }}) }} }});
        const W = new Function(fs.readFileSync(js, 'utf8') + ';return WhatsApp;')();
        W.preparar().then(() => console.log(JSON.stringify({expresion})));"""
    r = subprocess.run(["node", "-", str(RAIZ / "frontend/js/whatsapp.js"), str(RAIZ / "tests/datos/telefonos.json")],
                       input=programa, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_whatsapp_js_da_lo_mismo_que_el_servidor():
    assert _whatsapp_js("casos.map(c => W.numero(c.telefono, c.prefijo))") == [c["numero"] for c in CASOS]


def test_donde_iba_el_boton_dice_que_el_numero_no_sirve():
    malos, buenos = ["5555-1234", "15 5555-1234", "11 5555-12345", "01140001234205"], ["11 5555-1234", "+598 99 123 456"]
    for cual in ("noSirve(t)", "boton(t).includes('No sirve para WhatsApp')", "boton(t, '', { compacto: true }).includes('No sirve para WhatsApp')"):
        assert _whatsapp_js(f"{json.dumps(malos + buenos)}.map(t => W.{cual})") == [True] * 4 + [False] * 2
        assert _whatsapp_js(f"{json.dumps(malos)}.map(t => W.{cual})", activo=False) == [False] * 4      # sin el botón, no hay aviso
        assert _whatsapp_js(f"['', null, '  '].map(t => W.{cual})") == [False] * 3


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


def test_el_filtro_cliente_encuentra_el_telefono_escrito_de_otra_forma(client, admin):
    formas = _formas(_numero())
    t = _ingresar(client, admin, telefono=formas[0]).json()
    for q in (formas[3], formas[0][2:6] + " " + formas[0][6:]):
        assert [x["id"] for x in client.get("/tickets/", headers=admin, params={"cliente": q}).json()] == [t["id"]]


# ── Corregirlo desde el ticket ───────────────────────────────────────────────
def _corregir(client, h, tid, telefono, **extra):
    return client.put(f"/tickets/{tid}/cliente/telefono", headers=h, json={"telefono": telefono, **extra})


def test_el_tecnico_corrige_el_telefono_desde_el_ticket(client, admin, ficha, make_user):
    tec, u_tec = make_user(rol="tecnico")
    h_cli, _ = make_user()
    formas, nuevo = _formas(_numero()), _formas(_numero())[1]
    t = _ingresar(client, admin, telefono=formas[0]).json()
    assert _corregir(client, h_cli, t["id"], nuevo).status_code == 403
    assert _corregir(client, tec, t["id"], "11 5555-ABCD").status_code == 400
    ana, nombre = ficha(nuevo)
    r = _corregir(client, tec, t["id"], nuevo)
    assert r.status_code == 409 and r.json()["detail"]["clientes"] == [{"id": ana, "nombre": nombre, "activo": True}]
    avisos = len(client.get("/notifications/", headers=admin).json())
    r = _corregir(client, tec, t["id"], nuevo, otra_persona=True)
    assert r.status_code == 200, r.text
    actual = client.get(f"/tickets/{t['id']}", headers=admin).json()
    assert actual["usuario_telefono"] == r.json()["telefono"] != formas[0]
    assert (actual["usuario_id"], actual["usuario_nombre"]) == (t["usuario_id"], t["usuario_nombre"])
    # Queda anotado quién y cuándo, sin los números, y no avisa a nadie
    ev = [e for e in client.get(f"/tickets/{t['id']}/history", headers=admin).json() if e["tipo_evento"] == "telefono_corregido"]
    assert len(ev) == 1 and ev[0]["usuario_nombre"] == u_tec["nombre"]
    assert not any(ch.isdigit() for ch in str([ev[0][k] for k in ("detalle", "valor_anterior", "valor_nuevo", "campo")]))
    assert len(client.get("/notifications/", headers=admin).json()) == avisos
    # Sin cambios, no se anota otra vez
    assert _corregir(client, tec, t["id"], nuevo).status_code == 200
    assert sum(e["tipo_evento"] == "telefono_corregido" for e in client.get(f"/tickets/{t['id']}/history", headers=admin).json()) == 1


def test_el_cliente_no_ve_que_le_corrigieron_el_telefono(client, admin, make_user, make_ticket):
    h, _ = make_user()
    t = make_ticket(h)
    assert _corregir(client, admin, t["id"], _formas(_numero())[0]).status_code == 200
    assert "telefono_corregido" not in client.get(f"/tickets/{t['id']}/history", headers=h).text


def test_desde_el_ticket_solo_se_toca_el_telefono_de_un_cliente(client, admin, make_user, make_ticket):
    h, _ = make_user(rol="tecnico")
    propio = make_ticket(h)                                       # un ticket cargado por el técnico a su nombre
    assert _corregir(client, admin, propio["id"], _formas(_numero())[0]).status_code == 403
    r = _corregir(client, admin, make_ticket(make_user()[0])["id"], _formas(_numero())[0], email="x@x.com", nombre="Otro")
    assert r.status_code == 200 and set(r.json()) == {"telefono"}


def test_sin_clave_no_puede_quedar_sin_telefono_ni_mail(client, admin):
    t = _ingresar(client, admin, telefono=_formas(_numero())[0]).json()
    uid = t["usuario_id"]
    for r in (_corregir(client, admin, t["id"], ""), client.patch(f"/users/{uid}", headers=admin, json={"telefono": ""}),
              client.patch(f"/users/{uid}/profile", headers=admin, json={"telefono": None, "email": ""})):
        assert r.status_code == 400 and "teléfono o un email" in r.json()["detail"]
    assert client.patch(f"/users/{uid}/profile", headers=admin,
                        json={"telefono": "", "email": f"q{uuid.uuid4().hex[:6]}@test.com"}).status_code == 200
    assert _corregir(client, admin, t["id"], "").status_code == 200
