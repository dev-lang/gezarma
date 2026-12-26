"""Olvidos típicos del JavaScript, sin Node ni navegador: cada uno ya dejó algo roto alguna vez.

- window.api: los `const` globales no cuelgan de window, así que da undefined y no avisa.
- api.algo que nadie define.
- El mismo miembro dos veces en un objeto: gana el último, y se arregla el que no se usa.

Mira el texto, no ejecuta nada: no ve lo que se arma en el momento (ui[nombre]).
"""
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
FRONTEND = RAIZ / "frontend"
GLOBALES = ("api", "app", "auth", "toast", "ui")
_TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`|/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*""", re.S)
_ANTES_DE_REGEX = re.compile(r"(?:^|[=(,:;!&|?{}\[+>]|\breturn|\btypeof)\s*$")


def _en_blanco(t: str) -> str:
    return re.sub(r"[^\n]", " ", t)


def _limpiar(js: str, textos: bool) -> str:
    """El código con los comentarios en blanco (y los textos también, si `textos`), del mismo largo."""
    salida, i = [], 0
    while i < len(js):
        m = _TOKEN.search(js, i)
        if not m:
            salida.append(js[i:])
            break
        salida.append(js[i:m.start()])
        t = m[0]
        if t == "`":
            fin, trozo = _plantilla(js, m.start(), textos)
            salida.append(trozo)
            i = fin
            continue
        if t[0] == "/" and t[1:2] not in ("/", "*") and not _ANTES_DE_REGEX.search(js[max(0, m.start() - 40):m.start()]):
            salida.append("/")          # era una división
            i = m.start() + 1
            continue
        es_comentario = t.startswith(("//", "/*"))
        salida.append(_en_blanco(t) if es_comentario or textos else t)
        i = m.end()
    return "".join(salida)


def _plantilla(js: str, i: int, textos: bool) -> tuple:
    """`…${código}…`: el texto y el código por separado (el código puede tener otra plantilla)."""
    salida, j, desde = [], i + 1, i
    while j < len(js) and js[j] != "`":
        if js[j] == "\\":
            j += 2
        elif js.startswith("${", j):
            fin = _cierre(js, j + 1)
            texto = js[desde:j]
            salida += [_en_blanco(texto) if textos else texto, "  ", _limpiar(js[j + 2:fin], textos), " "]
            desde = j = fin + 1
        else:
            j += 1
    texto = js[desde:j + 1]
    return j + 1, "".join([*salida, _en_blanco(texto) if textos else texto])


def _cierre(js: str, i: int) -> int:
    """Posición de la llave que cierra la de js[i]."""
    hondo = 0
    while i < len(js):
        m = _TOKEN.match(js, i) if js[i] in "'\"`/" else None
        if m and m[0] == "`":
            i = _plantilla(js, i, True)[0]
            continue
        if m and (m[0][0] != "/" or m[0][1:2] in ("/", "*") or _ANTES_DE_REGEX.search(js[max(0, i - 40):i])):
            i = m.end()
            continue
        hondo += {"{": 1, "}": -1}.get(js[i], 0)
        if hondo == 0:
            return i
        i += 1
    raise AssertionError("llave sin cerrar")


def _miembros(limpio: str, abre: int) -> list:
    """Los nombres del primer nivel del objeto que abre en limpio[abre]."""
    nombres, hondo, i, espera = [], 0, abre, False
    while True:
        c = limpio[i]
        if c in "{([":
            hondo += 1
            espera = hondo == 1
        elif c in "})]":
            hondo -= 1
            if hondo == 0:
                return nombres
        elif hondo == 1 and c == ",":
            espera = True
        elif hondo == 1 and espera and not c.isspace():
            m = re.match(r"(?:(?:async|get|set)\s+)?\*?([\w$]+)", limpio[i:i + 120])
            if m:
                nombres.append(m[1])
                i += m.end() - 1
            espera = False
        i += 1


def revisar(frontend: Path) -> list:
    """Todo lo que está mal, con archivo y renglón."""
    problemas, definidos, codigo = [], {g: set() for g in GLOBALES}, {}
    for a in sorted(frontend.rglob("*.js")):
        if "externos" in a.parts:
            continue
        js = a.read_text(encoding="utf-8")
        codigo[a] = _limpiar(js, textos=False)
        mudo = _limpiar(js, textos=True)
        for m in re.finditer(r"^(?:const (\w+) = |Object\.assign\((\w+), )(\{|\(\(\) => \{)", mudo, re.M):
            nombre, abre = m[1] or m[2], m.end() - 1
            if m[3] != "{":               # const x = (() => { … return { … }; })(): el último return
                fin = _cierre(mudo, abre)
                retornos = [r.end() - 1 for r in re.finditer(r"\breturn \{", mudo[:fin]) if r.start() > abre]
                if not retornos:
                    continue
                abre = retornos[-1]
            nombres = _miembros(mudo, abre)
            for n in sorted({n for n in nombres if nombres.count(n) > 1}):
                problemas.append(f"{a.name}: «{nombre}» define dos veces {n}")
            if nombre in definidos:
                definidos[nombre] |= set(nombres)
        for g, n in re.findall(r"(?<![\w.$])(\w+)\.([\w$]+)\s*=(?![=>])", mudo):
            if g in definidos:
                definidos[g].add(n)
    for a in frontend.rglob("*.html"):
        codigo[a] = re.sub(r"<!--.*?-->", lambda m: _en_blanco(m[0]), a.read_text(encoding="utf-8"), flags=re.S)
    for a, texto in codigo.items():
        renglon = lambda m: f"{a.name}:{texto.count(chr(10), 0, m.start()) + 1}"  # noqa: E731
        for m in re.finditer(r"\bwindow\??\.(%s)\b(?!\s*=[^=])" % "|".join(GLOBALES), texto):
            problemas.append(f"{renglon(m)}: window.{m[1]} no existe, es {m[1]}")
        for m in re.finditer(r"(?<![\w.$/-])(%s)(?:\?\.|\.)([A-Za-z_$][\w$]*)" % "|".join(GLOBALES), texto):
            if definidos[m[1]] and m[2] not in definidos[m[1]] and m[2] != "js":      # «api.js» en un texto
                problemas.append(f"{renglon(m)}: nadie define {m[1]}.{m[2]}")
    return problemas


def test_el_codigo_no_tiene_ninguno():
    problemas = revisar(FRONTEND)
    assert not problemas, "\n" + "\n".join(problemas)


@pytest.mark.parametrize("malo, dice", [
    ("if (window.api) api.get();", "window.api"),
    ("const x = `<b onclick=\"ui.noEsta()\">${esc(a)}</b>`;", "ui.noEsta"),
    ("const x = `a ${b.map(c => `${api.otra(c)}`)} b`;", "api.otra"),
    ("Object.assign(ui, { uno() { return { uno: 1 }; }, uno: 2 });", "dos veces uno"),
])
def test_los_encuentra(tmp_path, malo, dice):
    bueno = ("const api = { get() { return /[/'\"]/.test('}'); } };\n"
             "const ui = { ver() {}, cache: {} };\nui._t = 1; // window.api, api.noEsta\nui.ver(ui._t); api.get();\n")
    (tmp_path / "a.js").write_text(bueno, encoding="utf-8")
    assert revisar(tmp_path) == []
    (tmp_path / "b.js").write_text(malo + "\n", encoding="utf-8")
    problemas = revisar(tmp_path)
    assert len(problemas) == 1 and dice in problemas[0], problemas


def test_la_direccion_la_maneja_un_solo_archivo():
    """El botón Atrás: con dos que escuchan, uno cambia la dirección y el otro la pantalla. Los pasos van con Nav.paso()."""
    con = {f.name for f in (FRONTEND / "js").rglob("*.js") if "externos" not in f.parts
           if re.search(r"popstate|hashchange|pushState", _limpiar(f.read_text(encoding="utf-8"), textos=False))}
    assert con == {"navegacion.js"}


def _variables_que_lee():
    fuente = "".join(a.read_text(encoding="utf-8") for a in (RAIZ / "backend").rglob("*.py"))
    return set(re.findall(r"""(?:getenv|environ\.get|environ)[(\[]["']([A-Z_]+)["']""", fuente))


def test_el_env_de_la_pc_no_se_mete_en_los_tests():
    from conftest import ENTORNO
    leidas = _variables_que_lee()
    assert len(leidas) > 15 and leidas <= set(ENTORNO), leidas - set(ENTORNO)


# ── Los textos del repo ──────────────────────────────────────────────────────
def _anclas(texto):
    return {re.sub(r"[^\w\- ]", "", t.lower()).strip().replace(" ", "-") for t in re.findall(r"^#+ (.+)$", texto, re.M)}


@pytest.mark.parametrize("archivo", ["README.md", "CONTRIBUTING.md", "docs/guia-del-taller.md"])
def test_no_nombran_algo_que_ya_no_esta(archivo):
    texto = (RAIZ / archivo).read_text(encoding="utf-8")
    rutas = set(re.findall(r"\b(?:backend|frontend|tests|herramientas|docs)/[\w./-]*\w", texto))
    assert not [r for r in rutas if not (RAIZ / r).exists()]
    enlaces = re.findall(r"\]\((?!https?:)([^)#]*)(?:#([^)]+))?\)", texto)
    assert enlaces
    for ruta, ancla in enlaces:
        destino = (RAIZ / archivo).parent / ruta if ruta else RAIZ / archivo
        assert destino.exists(), ruta
        assert not ancla or ancla in _anclas(destino.read_text(encoding="utf-8")), f"{ruta}#{ancla}"


def test_las_variables_de_los_textos_son_las_que_se_leen():
    """La tabla del README y el .env.example, contra el código y docker-compose.yml."""
    ejemplo, tabla, docker = [(RAIZ / f).read_text(encoding="utf-8") for f in (".env.example", "README.md", "docker-compose.yml")]
    ejemplo = set(re.findall(r"^(?:# )?([A-Z_]{2,})=", ejemplo, re.M))
    tabla = set(re.findall(r"`([A-Z_]{2,})`", "".join(re.findall(r"^\| (`.+?) \|", tabla, re.M))))
    assert ejemplo == tabla == _variables_que_lee() | set(re.findall(r"\$\{([A-Z_]+)", docker))


def test_cada_forma_de_instalar_dice_si_se_probo():
    texto = (RAIZ / "README.md").read_text(encoding="utf-8")
    formas = re.split(r"^### ", texto[texto.index("\n## Instalación\n"):texto.index("\n### Primer ingreso\n")], flags=re.M)[1:]
    assert len(formas) == 2 and all(re.search(r"^\*(Probado el \d\d/\d\d/\d{4}|Sin probar todavía)", f, re.M) for f in formas)
