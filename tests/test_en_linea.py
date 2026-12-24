"""Código en línea en las pantallas (onclick="…", <script> sin archivo): que no aumente.

Mientras haya, no se puede poner script-src en la app interna, y un texto de un cliente mal
escapado podría ejecutar código. Si un número baja, bajá el tope; si sube, usá un data-* con
un oyente (addEventListener) en un archivo de js/.
"""
import re
from pathlib import Path

from test_convenciones import _limpiar

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
_MANEJADOR = re.compile(r"""(?<=[\s"'`}])on[a-z]{3,}\s*=\s*(?:"|'|\$\{)""")
_SCRIPT = re.compile(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>", re.I)

TOPES = {
    "index.html": 3,
    "js/alertas.js": 1,
    "js/encuesta.js": 1,
    "js/ui/components.js": 7,
    "js/ui-admin.js": 1,
    "partials/admin.html": 12,
}


def contar(carpeta: Path) -> dict:
    cuenta = {}
    for a in sorted([*carpeta.rglob("*.html"), *carpeta.rglob("*.js")]):
        if "externos" in a.parts:
            continue
        texto = a.read_text(encoding="utf-8")
        if a.suffix == ".js":
            texto = _limpiar(texto, textos=False)
        n = len(_MANEJADOR.findall(texto)) + len(_SCRIPT.findall(texto))
        if n:
            cuenta[a.relative_to(carpeta).as_posix()] = n
    return cuenta


def test_no_aumenta():
    hay = contar(FRONTEND)
    de_mas = {a: f"{n} (tope {TOPES.get(a, 0)})" for a, n in hay.items() if n > TOPES.get(a, 0)}
    assert not de_mas, f"código en línea nuevo: {de_mas}"
    de_menos = {a: hay.get(a, 0) for a, n in TOPES.items() if hay.get(a, 0) < n}
    assert not de_menos, f"bajó: actualizá TOPES con {de_menos}"


def test_lo_cuenta(tmp_path):
    (tmp_path / "a.html").write_text('<b onclick="x()">a</b><script src="b.js"></script><script>x()</script><p data-ononda="1">')
    (tmp_path / "b.js").write_text('// onclick="no"\nel.onclick = () => {};\nx = `<i class="a"\n onchange="y(${1})">`;\n')
    assert contar(tmp_path) == {"a.html": 2, "b.js": 1}
