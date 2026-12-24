"""
version.py — Qué versión de GEZARMA es esta: el primer título con fecha de NOVEDADES.md.

La versión es la fecha (2026.12.24; si sale otra el mismo día, 2026.12.24.2). Se lee al
arrancar. Si el archivo falta, dice «desconocida» y la app funciona igual.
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


VERSION = leer()
