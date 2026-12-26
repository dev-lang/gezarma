"""Modo oscuro: cada clase de color del frontend tiene su versión oscura y los colores dan buen contraste."""
import importlib.util
import os
import re

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("modo_oscuro", os.path.join(RAIZ, "herramientas", "modo_oscuro.py"))
mo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mo)


def test_oscuro_css_al_dia():
    """Si falla: se usó una clase de color nueva → correr  python herramientas/modo_oscuro.py"""
    actual = open(mo.SALIDA, encoding="utf-8").read()
    assert mo.generar() == actual, "frontend/css/oscuro.css está desactualizado: correr python herramientas/modo_oscuro.py"


def test_cada_clase_tiene_version_oscura():
    vistas, _ = mo.clases_usadas()
    css = open(mo.SALIDA, encoding="utf-8").read()
    faltan = []
    for clase, (variantes, prop, color, tono, op) in vistas.items():
        if mo.selector(variantes, clase) is None or prop in ("accent", "shadow"):
            continue
        base = "border" if prop.startswith("border") else prop
        if mo.oscuro(base, color, tono, op) is not None and "." + mo.escapar(clase) not in css:
            faltan.append(clase)
    assert not faltan, faltan


def test_variantes_conocidas():
    sel, media = mo.selector(("has-[:checked]",), "has-[:checked]:bg-blue-50")
    assert sel == ".has-\\[\\:checked\\]\\:bg-blue-50:has(:checked)" and media is None
    assert mo.selector(("peer-checked",), "peer-checked:text-violet-700")[0] == ".peer:checked ~ .peer-checked\\:text-violet-700"
    assert mo.selector(("group-hover",), "group-hover:text-blue-600")[0] == ".group:hover .group-hover\\:text-blue-600"
    assert mo.selector(("aria-[current=page]",), "x")[0] == ".x[aria-current=page]"
    assert mo.selector(("sm",), "sm:bg-white")[1] == "(min-width: 640px)"
    assert mo.selector(("after",), "after:bg-white") is None      # la perilla de los interruptores sigue blanca
    try:
        mo.selector(("algo-raro",), "algo-raro:bg-white")
        assert False, "una variante desconocida tiene que avisar"
    except mo.VarianteDesconocida:
        pass


def test_contraste_de_la_paleta_oscura():
    """Textos ≥ 4,5:1 sobre la tarjeta; los de color, también sobre su propio fondo suave."""
    for tono in ("300", "400", "500", "600", "700", "800", "900"):
        assert mo.contraste(mo.oscuro("text", "gray", tono, None), mo.TARJETA) >= 4.5, tono
    assert mo.contraste(mo.oscuro("text", "gray", "500", None), mo.oscuro("bg", "gray", "100", None)) >= 4.5
    for tono in ("300", "400", "500"):   # p. ej. la letra del atajo en la sección activa de Administración
        assert mo.contraste(mo.oscuro("text", "gray", tono, None), mo.oscuro("bg", "blue", "50", None)) >= 4.5, tono
    for color in mo.PALETA:
        if color in mo.GRISES:
            continue
        for tono in ("500", "600", "700", "800", "900"):
            texto = mo.oscuro("text", color, tono, None)
            assert mo.contraste(texto, mo.TARJETA) >= 4.5, (color, tono)
        # texto oscuro de color (700+) sobre el fondo suave del mismo color (insignias, avisos)
        fondo = mo.oscuro("bg", color, "50", None)[:7]
        assert mo.contraste(mo.oscuro("text", color, "700", None), fondo) >= 4.5, color


def test_las_paginas_cargan_el_modo_oscuro(client):
    for ruta in ("/", "/seguimiento"):
        assert '/css/oscuro.css' in client.get(ruta).text, ruta
    r = client.get("/css/oscuro.css")
    assert r.status_code == 200 and "color-scheme: dark" in r.text


def _compilado(clase):
    """El color que de verdad se sirve, no la copia de la paleta."""
    with open(os.path.join(mo.FRONTEND, "css", "tailwind.css"), encoding="utf-8") as f:
        m = re.search(r"\." + re.escape(clase) + r"\{[^}]*?color:rgb\((\d+) (\d+) (\d+)", f.read())
    return "#%02x%02x%02x" % tuple(map(int, m.groups()))


def test_los_grises_de_texto_se_leen():
    gris_400, gris_500 = _compilado("text-gray-400"), _compilado("text-gray-500")
    for fondo in ("bg-white", "bg-gray-50", "bg-gray-100"):
        assert mo.contraste(gris_500, _compilado(fondo)) > mo.contraste(gris_400, _compilado(fondo)) >= 4.5, fondo
    assert _compilado("bg-gray-500") == mo.PALETA["gray"]["500"]        # cambia solo el texto


def test_los_textos_chicos_se_leen():
    """Letra chica ≥ 4,5:1 en modo claro. No entran las estrellas ni lo que va sobre la barra azul."""
    malos = []
    for ruta in mo.archivos():
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        for clase in re.findall(r'class="([^"]*)"', texto):
            if not re.search(r"(?<![\w:-])text-(xs|sm|\[\d+px\])(?![\w-])", clase):
                continue
            fijo = re.sub(r"\$\{.*\}", " ", clase, flags=re.S)
            for pedazo in re.split(r"\$\{|\}|\?|'| : ", clase):       # cada alternativa de un ${cond ? '…' : '…'} por separado
                fondo = re.search(r"(?<![\w:-])bg-(?:[a-z]+-\d+|white)(?![\w/-])", pedazo) or re.search(r"(?<![\w:-])bg-(?:[a-z]+-\d+|white)(?![\w/-])", fijo)
                for t in re.findall(r"(?<![\w:-])text-[a-z]+-\d+(?![\w/-])", pedazo):
                    if t not in ("text-amber-400", "text-blue-200") and mo.contraste(_compilado(t), _compilado(fondo.group(0) if fondo else "bg-white")) < 4.5:
                        malos.append((os.path.relpath(ruta, RAIZ), t, " ".join(clase.split())[:80]))
    assert not malos, malos


def test_un_color_por_intencion_en_los_botones():
    """Azul, el principal; verde, confirma algo; rojo, borra o anula; borde gris, el resto."""
    malos = []
    for ruta in mo.archivos():
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        malos += [(os.path.relpath(ruta, RAIZ), c) for c in re.findall(r"\bbg-(?:indigo|violet|purple|fuchsia|pink|rose|cyan|teal|sky)-[678]00\b", texto)]
    assert not malos, malos


def test_botones_de_color_con_texto_legible():
    """Texto blanco solo sobre fondos que den ≥ 4,5:1 (en los dos modos)."""
    malos = []
    for ruta in mo.archivos():
        texto = open(ruta, encoding="utf-8").read()
        for clase in re.findall(r'class="([^"]*)"', texto):
          for pedazo in re.split(r"\$\{|\}|\?|'| : ", clase):   # cada alternativa de un ${cond ? '…' : '…'} por separado
            tokens = pedazo.split()
            if "text-white" not in tokens:
                continue
            for t in tokens:
                m = re.fullmatch(r"bg-([a-z]+)-(\d+)", t)
                if m and m.group(1) in mo.PALETA and m.group(1) not in mo.GRISES:
                    if mo.contraste("#ffffff", mo.PALETA[m.group(1)][m.group(2)]) < 4.5:
                        malos.append((os.path.relpath(ruta, RAIZ), t))
    assert not malos, malos
