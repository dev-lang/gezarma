"""
version.py — Qué versión de GEZARMA es esta: el primer título con fecha de NOVEDADES.md.

La versión es la fecha (2026.12.24; si sale otra el mismo día, 2026.12.24.2). Se lee al
arrancar. Si el archivo falta, dice «desconocida» y la app funciona igual.

Un renglón «Avisar: …» en una versión le llega a la campana de los administradores al
actualizar (services/novedades.py). Es solo para un número que cambia o algo que hay que decidir.
"""
import re

from .config import ROOT_DIR

DESCONOCIDA = "desconocida"


def leer(archivo=ROOT_DIR / "NOVEDADES.md") -> str:
    try:
        m = re.search(r"^#+ (\d{4}\.\d{2}\.\d{2}(?:\.\d+)?)\s*$", archivo.read_text(encoding="utf-8"), re.M)
    except (OSError, UnicodeDecodeError):
        return DESCONOCIDA
    return m[1] if m else DESCONOCIDA


def clave(version: str) -> tuple:
    """Para comparar: 2026.12.24 < 2026.12.24.2 < 2026.12.25."""
    return tuple(int(n) for n in re.findall(r"\d+", version))


def avisos(archivo=ROOT_DIR / "NOVEDADES.md") -> list:
    """[(versión, texto)] de los «Avisar:», de la más vieja a la más nueva."""
    try:
        lineas = archivo.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    salida, actual = [], None
    for linea in lineas:
        if m := re.match(r"#+ (\d{4}\.\d{2}\.\d{2}(?:\.\d+)?)\s*$", linea):
            actual = m[1]
        elif actual and linea.startswith("Avisar:"):
            salida.append((actual, linea.removeprefix("Avisar:").strip()))
    return sorted(salida, key=lambda a: clave(a[0]))


VERSION = leer()
