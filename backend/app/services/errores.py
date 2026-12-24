"""
errores.py — Un error 500 que se puede rastrear: la pantalla muestra un código corto y
el registro tiene una línea con ese código y dónde pasó.

La línea lleva método, ruta (sin la consulta), usuario, tipo de excepción y archivo:línea.
No lleva el mensaje de la excepción, el cuerpo del pedido ni el token. El nombre de
usuario va solo si es del taller; de un cliente dice «cliente». El detalle completo
(traceback) lo registra uvicorn, aparte.
"""
import logging
import re
import secrets
import traceback
from pathlib import Path

from .. import config

log = logging.getLogger("uvicorn.error")
_LETRAS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # sin 0/O ni 1/I/L: el código se dicta por teléfono
_BACKEND = Path(config.ROOT_DIR) / "backend"


def ruta_segura(ruta: str) -> str:
    """En una línea, sin caracteres de control y con largo máximo."""
    limpia = re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", "", ruta or "")
    return limpia if len(limpia) <= 200 else limpia[:200] + "…"


def _quien(request) -> str:
    """Del token, sin consultar la base (que puede ser lo que falló)."""
    from jose import JWTError, jwt

    from .. import auth, models
    esquema, _, token = (request.headers.get("authorization") or "").partition(" ")
    if esquema.lower() != "bearer":
        return "sin sesión"
    try:
        datos = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
    except JWTError:
        return "sin sesión"
    del_taller = datos.get("role") in (models.UserRole.ADMINISTRADOR.value, models.UserRole.TECNICO.value)
    return ruta_segura(str(datos.get("sub"))) if del_taller else "cliente"


def _donde(exc: BaseException) -> str:
    """El último punto del programa por el que pasó (no el de una biblioteca)."""
    cuadros = traceback.extract_tb(exc.__traceback__)
    if not cuadros:
        return "?"
    nuestros = [c for c in cuadros if Path(c.filename).is_relative_to(_BACKEND)]
    c = (nuestros or cuadros)[-1]
    return f"{Path(c.filename).name}:{c.lineno}"


def anotar(request, exc: BaseException) -> str:
    """Escribe la línea en el registro y devuelve el código."""
    codigo = "".join(secrets.choice(_LETRAS) for _ in range(6))
    log.error("Error con código %s · %s %s · usuario: %s · %s en %s", codigo, request.method,
              ruta_segura(request.url.path), _quien(request), type(exc).__name__, _donde(exc))
    return codigo
