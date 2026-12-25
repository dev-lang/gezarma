"""
telefonos.py — Comparar teléfonos sin que importe cómo se escribieron.
"""
import re

from sqlalchemy import func

MIN_DIGITOS = 4                                      # con menos, coincide con media base
_PARECE_TELEFONO = re.compile(r"[\d\s+().\-/]+")
_SIGNOS = " -.()+/"


def contiene(columna, texto: str):
    """Condición SQL: el teléfono contiene esos dígitos («11 5555-1234» encuentra «1155551234» y
    al revés). None si el texto no parece un teléfono: una serie «SN-5555» no busca teléfonos."""
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) < MIN_DIGITOS or not _PARECE_TELEFONO.fullmatch(texto.strip()):
        return None
    limpio = columna
    for signo in _SIGNOS:
        limpio = func.replace(limpio, signo, "")
    return limpio.like(f"%{digitos}%")
