"""La app se ve completa sin internet: los estilos, la letra y los gráficos los sirve ella misma."""
import importlib.util
import os
import re

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("estilos", os.path.join(RAIZ, "herramientas", "estilos.py"))
est = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(est)


def test_tailwind_css_al_dia():
    """Si falla: se usó una clase nueva → correr  python herramientas/estilos.py"""
    nuevas = est.faltantes() - est.propias()
    assert not nuevas, f"clases sin estilo, correr python herramientas/estilos.py: {sorted(nuevas)}"


def test_una_clase_mal_escrita_no_se_acepta_sola(monkeypatch):
    propias = est.propias()
    monkeypatch.setattr(est, "clases_usadas", lambda: {"flex", "felx", *propias})
    quedan, nuevas = est.sin_regla(aceptar=False)
    assert nuevas == {"felx"} and "felx" not in quedan
    assert "felx" in est.sin_regla(aceptar=True)[0]


def test_las_paginas_no_piden_nada_afuera():
    afuera = re.compile(r"""<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)=["'](?:https?:)?//|@import|url\(["']?(?:https?:)?//""", re.I)
    archivos = est.archivos() + [os.path.join(est.FRONTEND, "css", f) for f in os.listdir(os.path.join(est.FRONTEND, "css"))
                                 if f.endswith(".css")]
    for a in archivos:
        with open(a, encoding="utf-8") as f:
            assert not afuera.search(f.read()), a


@pytest.mark.parametrize("pagina", ["index.html", "seguimiento.html"])
def test_lo_que_enlazan_existe(client, pagina):
    with open(os.path.join(est.FRONTEND, pagina), encoding="utf-8") as f:
        html = f.read()
    rutas = [r for r in re.findall(r'<(?:script|link)\b[^>]*\b(?:src|href)="([^"]+)"', html)]
    assert any("tailwind.css" in r for r in rutas)
    for r in rutas:
        assert client.get("/" + r.lstrip("/")).status_code == 200, r
