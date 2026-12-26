"""Un texto nuevo sin traducir hace fallar esta prueba, y dice cuál es y dónde está.

Mira los textos de los .html, los errores del servidor y los I18N.t('…') del JavaScript.
Los demás textos que arma el JavaScript no se ven desde acá: siguen a mano.

La clave es el texto en español (ver idiomas.py). Si la traducción es igual, se escribe igual.
"""
import ast
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from backend.app import idiomas
from test_convenciones import _limpiar

RAIZ = Path(__file__).resolve().parents[1]
ATRIBUTOS = ("placeholder", "title", "aria-label", "alt", "data-i18n")        # los que traduce i18n.js
# Nombres propios y formatos: van igual en todos los idiomas
IGUALES = {"GEZARMA", "CSV", "Excel", "SLA", "PDF", "QR", "RMA", "IVA", "RMA-2026-CLAA001"}
ERRORES = {"HTTPException", "_error", "ErrorBackup", "BaseDanada", "ErrorCotizacion", "ErrorEmail"}


class _Textos(HTMLParser):
    SALTEAR = ("script", "style", "code", "pre", "noscript", "textarea")
    SIN_CIERRE = ("area", "base", "br", "col", "hr", "img", "input", "link", "meta", "source", "wbr", "path", "circle", "rect", "line", "polyline")

    def __init__(self):
        super().__init__()
        self.pila, self.textos = [], []

    def _aparte(self) -> bool:
        return bool(self.pila) and self.pila[-1][1]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        aparte = self._aparte() or a.get("translate") == "no" or "notranslate" in (a.get("class") or "")
        if not aparte:
            self.textos += [(self.getpos()[0], a[n]) for n in ATRIBUTOS if a.get(n)]
        if tag not in self.SIN_CIERRE:
            self.pila.append((tag, aparte or tag in self.SALTEAR))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.SIN_CIERRE:
            self.pila.pop()

    def handle_endtag(self, tag):
        abiertas = [t for t, _ in self.pila]
        if tag in abiertas:                  # cierra también lo que quedó abierto adentro (<li>, <option>)
            del self.pila[len(abiertas) - 1 - abiertas[::-1].index(tag):]

    def handle_data(self, data):
        if not self._aparte():
            self.textos.append((self.getpos()[0], data))


def _del_html():
    for a in sorted((RAIZ / "frontend").rglob("*.html")):
        p = _Textos()
        p.feed(a.read_text(encoding="utf-8"))
        yield from ((f"{a.name}:{n}", t) for n, t in p.textos)


def _literal(nodo):
    """Los textos posibles de una expresión; en una f-string, lo variable queda como {0}, {1}…"""
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return [nodo.value]
    if isinstance(nodo, ast.JoinedStr):
        n, partes = 0, []
        for v in nodo.values:
            if isinstance(v, ast.Constant):
                partes.append(v.value)
            else:
                partes.append("{%d}" % n)
                n += 1
        return ["".join(partes)]
    if isinstance(nodo, ast.IfExp):
        return _literal(nodo.body) + _literal(nodo.orelse)
    if isinstance(nodo, ast.Dict):           # {"mensaje": "…", "clientes": […]}
        return [t for v in nodo.values for t in _literal(v)]
    return []


def _del_servidor():
    for a in sorted((RAIZ / "backend" / "app").rglob("*.py")):
        for n in ast.walk(ast.parse(a.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call) or getattr(n.func, "id", getattr(n.func, "attr", "")) not in ERRORES:
                continue
            for arg in [*n.args[:2], *(k.value for k in n.keywords if k.arg == "detail")]:
                yield from ((f"{a.name}:{n.lineno}", t) for t in _literal(arg))


def _del_js():
    for a in sorted((RAIZ / "frontend" / "js").rglob("*.js")):
        if "externos" in a.parts:
            continue
        codigo = _limpiar(a.read_text(encoding="utf-8"), textos=False)
        for m in re.finditer(r"""I18N\.t\(\s*(?:'((?:\\.|[^'\\])*)'|"((?:\\.|[^"\\])*)"|`([^`]*)`)""", codigo):
            t = next(g for g in m.groups() if g is not None)
            if "${" not in t:
                yield f"{a.name}:{codigo.count(chr(10), 0, m.start()) + 1}", re.sub(r"\\(.)", r"\1", t)


def _limpio(t: str) -> str:
    return " ".join(t.split())


def _falta(texto: str, idioma: str, claves: set) -> bool:
    t = _limpio(texto)
    if not re.search(r"[^\W\d_]{2}", re.sub(r"\{\d+\}", "", t)) or t in IGUALES or t in claves:
        return False
    muestra = re.sub(r"\{(\d+)\}", r"7\1", t)
    return idiomas.tr(muestra, idioma) == muestra


def faltan(textos) -> list:
    textos = list(textos)
    lista = []
    for idioma in ("en", "pt-BR"):
        d = json.loads((idiomas._DIR / f"{idioma}.json").read_text(encoding="utf-8"))
        claves = {_limpio(k) for k in d}
        lista += [f"{donde} [{idioma}] {_limpio(t)}" for donde, t in textos if _falta(t, idioma, claves)]
    return lista


@pytest.mark.parametrize("origen, minimo", [(_del_html, 800), (_del_servidor, 200), (_del_js, 100)])
def test_todo_esta_traducido(origen, minimo):
    textos = list(origen())
    assert len(textos) >= minimo         # si junta poco, el control no está mirando nada
    pendientes = faltan(textos)
    assert not pendientes, f"{len(pendientes)} sin traducir:\n" + "\n".join(pendientes)


def test_los_errores_estan_en_espaniol():
    ingles = re.compile(r"\b(not|found|could|must|invalid|permissions?|already|the)\b", re.I)
    assert not [(d, t) for d, t in _del_servidor() if ingles.search(t)]


def test_encuentra_lo_que_falta():
    p = _Textos()
    p.feed('<p title="Zapallo largo">Cancelar <b translate="no">Zapallo</b><br><script>Zapallo</script></p><i>Zapallo {x}</i>')
    assert faltan(("x", t) for _, t in p.textos) == [f"x [{i}] {t}" for i in ("en", "pt-BR") for t in ("Zapallo largo", "Zapallo {x}")]
    e = ast.parse('HTTPException(400, detail=f"Zapallo {x} de {y}")').body[0].value
    assert _literal(e.keywords[0].value) == ["Zapallo {0} de {1}"]
