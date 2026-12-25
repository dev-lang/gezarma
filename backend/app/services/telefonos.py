"""
telefonos.py — Un teléfono se reconoce escrito de cualquier forma.

- `contiene`: la búsqueda (arriba y en el mostrador), por dígitos.
- `clave`: para comparar dos teléfonos. Sigue las reglas de numero() de frontend/js/whatsapp.js, que arma
  el link de WhatsApp: las dos se prueban con los mismos casos (tests/datos/telefonos.json).
- `para_guardar`: el único control de los caminos que escriben un teléfono. El número se guarda como
  se escribió, sin espacios ni signos.
"""
import re

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import ajustes, models

MIN_DIGITOS = 4                                      # con menos, coincide con media base
_PARECE_TELEFONO = re.compile(r"[\d\s+().\-/]+")
_SIGNOS = " -.()+/"
_AREA_15 = re.compile(r"^(11|[2-9]\d{2}|[2-9]\d{3})15(?=\d{6,8}$)")   # área (11, o 3 o 4 dígitos) + 15 + número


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


# ── Comparar ─────────────────────────────────────────────────────────────────
def _argentino(n: str, prefijo: str) -> str:
    r = re.sub(r"^0", "", re.sub(r"^9", "", n[2:]))
    if len(r) == 12:
        r = _AREA_15.sub(r"\1", r)
    if len(r) != 10:
        return ""
    return "54" + ("9" if n[2:3] == "9" or prefijo.startswith("549") else "") + r


def numero(telefono: str | None, prefijo: str) -> str:
    """Como lo pide WhatsApp: solo dígitos y con código de país. "" si no se puede armar."""
    crudo = re.split(r"[/,;]", telefono or "")[0].strip()
    n = re.sub(r"[^0-9]", "", crudo)

    def valido(x):
        return x if 8 <= len(x) <= 15 else ""

    def con_pais(x):
        return (_argentino(x, prefijo) or valido(x)) if x.startswith("54") else valido(x)

    if re.match(r"\(?\+", crudo):
        return con_pais(n)
    if n.startswith("00"):
        return con_pais(n[2:])
    n = re.sub(r"^0", "", n)
    if not n:
        return ""
    if prefijo.startswith("54"):
        if re.fullmatch(r"54\d{10,13}", n):
            return _argentino(n, prefijo) or n
        if len(n) == 12:
            n = _AREA_15.sub(r"\1", n)
        if len(n) != 10 or n.startswith("15"):
            return ""
    return valido(prefijo + n)


def clave(telefono: str | None, prefijo: str) -> str:
    """Dos teléfonos son el mismo si dan la misma clave, y ninguna está vacía. En Argentina, con o sin el 9.
    Si no se puede armar (sin código de área, con un interno), quedan los dígitos tal cual."""
    n = numero(telefono, prefijo)
    if not n:
        digitos = re.sub(r"[^0-9]", "", telefono or "")
        return f"={digitos}" if digitos else ""
    return "54" + n[3:] if n.startswith("549") and len(n) == 13 else n


def _limpiar(telefono: str | None) -> str | None:
    return re.sub(r"[\s\-().]", "", telefono or "") or None


def _de_otros(db: Session, telefono: str, excepto_id: int | None) -> list:
    """Las otras fichas de cliente con ese teléfono, primero las activas."""
    prefijo, U = ajustes.get(db, "whatsapp_prefijo"), models.Usuario
    buscada = clave(telefono, prefijo)
    filas = (db.query(U.id, U.nombre, U.activo, U.telefono)
             .filter(U.rol == models.UserRole.CLIENTE.value, U.telefono.isnot(None), U.id != (excepto_id or 0))
             .order_by(U.activo.desc(), U.id))
    return [f for f in filas if buscada and clave(f.telefono, prefijo) == buscada]


def para_guardar(db: Session, telefono: str | None, usuario: models.Usuario = None, *, avisar: bool = True,
                 otra_persona: bool = False) -> str | None:
    """El teléfono limpio, o el error para mostrar. Se controla solo si cambió: uno viejo que no cumple no
    impide guardar los demás datos. Repetido no corta: 409 con de quién es, y con `otra_persona` se sigue
    (una familia comparte teléfono). `avisar=False` cuando lo edita el propio cliente: no se le nombra a nadie."""
    escrito, limpio = (telefono or "").strip(), _limpiar(telefono)
    guardado = (usuario.telefono or "").strip() if usuario is not None else ""
    if escrito == guardado or (limpio and limpio == _limpiar(guardado)):
        return guardado or None
    if not escrito:
        return None
    if not re.fullmatch(r"\+?[0-9]+", limpio or ""):
        raise HTTPException(400, "Teléfono inválido: usá solo números, opcionalmente con + al inicio.")
    if not 8 <= len(limpio.lstrip("+")) <= 15:
        raise HTTPException(400, "Teléfono inválido: tiene que tener entre 8 y 15 números (con código de área).")
    if otra_persona or not avisar:
        return limpio
    otros = _de_otros(db, limpio, usuario.id if usuario is not None else None)
    if otros:
        activos = [o.nombre for o in otros if o.activo]
        raise HTTPException(409, {
            "mensaje": f"Ese teléfono ya es de {', '.join(activos)}." if activos else
                       f"Ese teléfono es de {otros[0].nombre}, que tiene la cuenta deshabilitada: pedile a un administrador que la habilite.",
            "clientes": [{"id": o.id, "nombre": o.nombre, "activo": bool(o.activo)} for o in otros]})
    return limpio
