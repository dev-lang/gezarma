"""
registro.py — El registro en archivo: registros/gezarma.log, al lado de la base.

Lo que sale por la ventana del servidor (logger "uvicorn.error") se pierde al
cerrarla; acá queda para poder ver después qué falló. Cinco archivos de 1 MB.

Sin datos de clientes: no lleva el registro de pedidos (la dirección del seguimiento
tiene RMA y serie), los errores de la base salen sin los valores (hide_parameters) y
los de validación, solo con el campo y el tipo de error. Nada secreto se escribe con
este logger: la clave inicial, por ejemplo, se muestra en la ventana y no pasa por acá.
"""
import logging
import platform
import shutil
import sqlite3
from contextlib import closing
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .. import config, version

log = logging.getLogger("uvicorn.error")
ARCHIVO = "gezarma.log"
_handler = None


def _es_de_validacion(e: BaseException) -> bool:
    from fastapi.exceptions import ValidationException
    from pydantic import ValidationError
    return isinstance(e, (ValidationException, ValidationError))


def _sin_valores(e) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in x.get('loc', ()))} ({x.get('type')})" for x in e.errors())


class _Formato(logging.Formatter):
    """Como el de siempre, pero un error de validación no repite lo que mandó la persona."""

    def formatException(self, ei):
        texto = super().formatException(ei)
        vistos, cola = set(), [ei[1]]
        while cola:
            e = cola.pop()
            if e is None or id(e) in vistos:
                continue
            vistos.add(id(e))
            cola += [e.__cause__, e.__context__, *getattr(e, "exceptions", ())]
            if _es_de_validacion(e):
                sangrado = str(e).replace("\n", "\n  | ")      # dentro de un grupo de excepciones
                for crudo in (str(e), sangrado):
                    texto = texto.replace(crudo, _sin_valores(e))
        return texto


def iniciar() -> bool:
    """Empieza a escribir. Si no se puede (permisos, disco), avisa en la ventana y la app sigue."""
    global _handler
    if _handler is not None:
        return True
    try:
        carpeta = Path(config.REGISTROS_DIR)
        carpeta.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(carpeta / ARCHIVO, maxBytes=1024 * 1024, backupCount=4, encoding="utf-8")
    except OSError as e:
        log.warning("No se pudo abrir el registro en %s (%s): los errores se ven solo en esta ventana.",
                    config.REGISTROS_DIR, e.strerror or e)
        return False
    h.setFormatter(_Formato("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    _handler = h
    return True


def cerrar() -> None:
    global _handler
    if _handler is not None:
        log.removeHandler(_handler)
        _handler.close()
        _handler = None


def _version_de_la_base() -> str:
    from . import backups
    if not backups.es_sqlite():
        return "no es SQLite"
    base = backups._base()
    if not base.exists():
        return "nueva"
    try:
        with closing(sqlite3.connect(f"{base.as_uri()}?mode=ro", uri=True, timeout=5)) as c:
            v = c.execute("SELECT version_num FROM alembic_version").fetchone()
            return v[0] if v else "sin versión"
    except sqlite3.Error:
        return "sin versión"


def anotar_arranque() -> None:
    """Una línea con lo que se pregunta primero cuando algo no anda. Nunca frena el arranque."""
    from . import backups
    try:
        copias = backups.listar()
        datos = [f"base: {_version_de_la_base()}", f"Python {platform.python_version()}",
                 f"{platform.system()} {platform.release()}",
                 f"{shutil.disk_usage(config._carpeta_de_datos()).free // (1024 * 1024)} MB libres",
                 f"última copia: {copias[0]['nombre'] if copias else 'ninguna'}"]
    except Exception as e:
        datos = [f"no se pudieron leer los datos del sistema ({type(e).__name__})"]
    log.info("Arranca GEZARMA %s · %s", version.VERSION, " · ".join(datos))
