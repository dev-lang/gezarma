"""El aviso de datos personales (lo escribe el taller) y no copiar el nombre del cliente donde después no se corrige."""
import uuid

import pytest

from backend.app import idiomas
from test_recepcion import EQUIPO

TEXTO = "Usamos tus datos para avisarte de la reparación.\nResponde: Taller <X> & Cía, Calle 1."


@pytest.fixture
def aviso(client, admin):
    def _poner(texto):
        assert client.put("/config/ajustes", headers=admin, json={"aviso_datos_personales": texto}).status_code == 200
    yield _poner
    _poner("")


def _orden(client, admin, t):
    r = client.get(f"/tickets/{t['id']}/documentos/ingreso?formato=html", headers=admin)
    assert r.status_code == 200
    return r.text


def test_vacio_todo_sale_como_antes(client, admin, make_user, make_ticket, aviso):
    t = make_ticket(make_user()[0])
    sin = _orden(client, admin, t)
    assert "datos-personales" not in sin and client.get("/config/marca").json()["aviso_datos"] == ""
    aviso("   \n ")
    assert _orden(client, admin, t) == sin


def test_sale_en_la_orden_de_ingreso_y_en_el_registro(client, admin, make_user, make_ticket, aviso):
    aviso(TEXTO)
    cli, _ = make_user()
    t = make_ticket(cli)
    html = _orden(client, admin, t)
    assert "Usamos tus datos para avisarte de la reparación.<br>" in html and "Taller &lt;X&gt; &amp; Cía" in html
    assert client.get(f"/tickets/{t['id']}/documentos/ingreso", headers=cli).content[:4] == b"%PDF"
    assert client.get("/config/marca").json()["aviso_datos"] == TEXTO            # público: se lee antes de tener cuenta


def test_la_ayuda_dice_que_poner_y_no_lo_redacta(client, admin):
    a = next(x for x in client.get("/config/ajustes", headers=admin).json() if x["clave"] == "aviso_datos_personales")
    assert a["valor"] == "" == a["default"] and "abogado" in a["ayuda"]
    for punto in ("para qué", "quién responde", "domicilio", "obligatorio", "corregir"):
        assert punto in a["ayuda"], punto


def test_un_ingreso_nuevo_no_copia_el_nombre_del_cliente(client, admin, make_user):
    tecnico, u = make_user("tecnico")
    apellido = f"Q{uuid.uuid4().hex[:8]}"
    t = client.post("/mostrador/ingreso", headers=tecnico, json={"ticket": EQUIPO, "cliente_nuevo": {
        "nombre": f"Clara {apellido}", "telefono": f"11{uuid.uuid4().int % 10**8:08d}"}}).json()
    historial = client.get(f"/tickets/{t['id']}/history", headers=admin).json()
    alta = next(e for e in historial if e["estado_nuevo"] == "Nuevo")
    assert alta["detalle"] == f"Ingreso en mostrador, cargado por {u['nombre']}" and apellido not in str(historial)


@pytest.mark.parametrize("texto", ["Ingreso en mostrador, cargado por Ana", "Ingreso en mostrador para Juan, cargado por Ana"])
def test_los_dos_textos_se_traducen(texto):
    """Lo que ya está escrito no se toca."""
    for idioma in ("en", "pt-BR"):
        assert "mostrador" not in idiomas.tr(texto, idioma) and "Ana" in idiomas.tr(texto, idioma)
