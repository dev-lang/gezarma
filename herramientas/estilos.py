"""Genera frontend/css/tailwind.css: las clases de Tailwind que usa el frontend, para que la app no dependa de internet.

    python herramientas/estilos.py               # hace falta Node (solo para esto: la app no lo usa)
    python herramientas/estilos.py --aceptar     # además, da por buenas las clases propias nuevas

Hay que correrlo después de usar una clase de Tailwind nueva. tests/test_estilos.py avisa si falta
alguna. En herramientas/estilos/sin_regla.txt quedan las clases propias (las usa el JS o el <style>
de index.html), que Tailwind no conoce. Una clase nueva sin regla se nombra y no se acepta sola: si es
de Tailwind, está mal escrita; si es propia, va con --aceptar.
"""
import glob
import os
import re
import shutil
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(RAIZ, "frontend")
CARPETA = os.path.join(RAIZ, "herramientas", "estilos")
SALIDA = os.path.join(FRONTEND, "css", "tailwind.css")
SIN_REGLA = os.path.join(CARPETA, "sin_regla.txt")

_ATRIBUTO = re.compile(r'\bclass(?:Name)?\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|`([^`]*)`)')
_LISTA = re.compile(r"\bclassList\.(?:add|remove|toggle|replace)\(([^)]*)\)")
_CLASE = re.compile(r"^!?-?[a-z][\w:\[\]./%#(),&=>*!-]*$")


def archivos() -> list:
    fijos = glob.glob(os.path.join(FRONTEND, "*.html")) + glob.glob(os.path.join(FRONTEND, "partials", "**", "*.html"), recursive=True)
    js = glob.glob(os.path.join(FRONTEND, "js", "**", "*.js"), recursive=True)
    return sorted(fijos + [a for a in js if os.sep + "externos" + os.sep not in a])


def clases_usadas() -> set:
    """Las clases escritas en class="…", className y classList (las armadas con ${…} van por safelist)."""
    clases = set()
    for archivo in archivos():
        with open(archivo, encoding="utf-8") as f:
            texto = f.read()
        trozos = [next(g for g in m.groups() if g is not None) for m in _ATRIBUTO.finditer(texto)]
        for m in _LISTA.finditer(texto):
            trozos += [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", m.group(1))]
        for t in trozos:
            t = re.sub(r"\S*\$\{[^}]*\}\S*", " ", t)
            clases |= {c for c in t.split() if _CLASE.match(c) and not c.endswith("-")}
    return clases


def escapar(clase: str) -> str:
    return re.sub(r"([^\w-])", r"\\\1", clase).replace("\\,", "\\2c ")


def faltantes() -> set:
    """Clases usadas que no tienen regla en tailwind.css."""
    with open(SALIDA, encoding="utf-8") as f:
        css = f.read()
    return {c for c in clases_usadas() if not re.search(re.escape("." + escapar(c)) + r"(?![\w-])", css)}


def propias() -> set:
    with open(SIN_REGLA, encoding="utf-8") as f:
        return {linea.strip() for linea in f if linea.strip() and not linea.startswith("#")}


def sin_regla(aceptar: bool) -> tuple:
    """(las que van a sin_regla.txt, las nuevas que no se aceptaron)."""
    faltan = faltantes()
    nuevas = set() if aceptar else faltan - propias()
    return faltan - nuevas, nuevas


def generar(aceptar: bool = False) -> set:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("Hace falta Node (https://nodejs.org) para generar los estilos.")
    if not os.path.isdir(os.path.join(CARPETA, "node_modules")):
        subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=CARPETA, check=True)
    subprocess.run([npm, "exec", "--", "tailwindcss", "-c", "tailwind.config.js", "-i", "entrada.css",
                    "-o", SALIDA, "--minify"], cwd=CARPETA, check=True)
    quedan, nuevas = sin_regla(aceptar)
    with open(SIN_REGLA, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Clases propias, sin regla en Tailwind. Lo escribe herramientas/estilos.py\n")
        f.writelines(c + "\n" for c in sorted(quedan))
    return nuevas


if __name__ == "__main__":
    nuevas = generar("--aceptar" in sys.argv[1:])
    print(f"{os.path.relpath(SALIDA, RAIZ)}: {os.path.getsize(SALIDA) // 1024} KB · clases propias: {len(propias())}")
    if nuevas:
        sys.exit("Clases nuevas sin regla: " + ", ".join(sorted(nuevas))
                 + "\nSi son de Tailwind, están mal escritas. Si son propias: python herramientas/estilos.py --aceptar")
