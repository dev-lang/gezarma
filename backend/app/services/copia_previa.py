"""
copia_previa.py — Una copia de la base antes de que una versión nueva la cambie.

La hace database.run_migrations cuando hay cambios pendientes, solo con SQLite en
archivo. Va a antes-de-actualizar/, al lado de la base y no en BACKUP_DIR: un disco
externo desenchufado no puede impedir que el taller abra. Es la base cruda (lleva la
contraseña SMTP cifrada) y no trae los adjuntos, que la actualización no toca.

Mientras la actualización no termina, la copia tiene al lado una marca «.en-curso»
con el tamaño y la fecha que tenía la base después de fallar. Si al reintentar la base
sigue igual, se reutiliza esa copia (un servidor que se reinicia solo llenaría el
disco); si cambió, se trabajó en el medio y se hace otra. Quedan las tres últimas.

No importa la base de la app: recibe la ruta.
"""
import json
import logging
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from ..timeutils import now_local

log = logging.getLogger("uvicorn.error")
CARPETA = "antes-de-actualizar"
QUEDAN = 3
MARGEN_BYTES = 20 * 1024 * 1024
_MARCA = ".en-curso"


class NoSeActualiza(RuntimeError):
    """No se tocó la base. El mensaje dice por qué y qué hacer."""


def carpeta(base: Path) -> Path:
    return Path(base).resolve().parent / CARPETA


def _marca(copia: Path) -> Path:
    return copia.with_name(copia.name + _MARCA)


def _huella(base: Path) -> dict:
    s = Path(base).stat()
    return {"bytes": s.st_size, "modificada": s.st_mtime_ns}


def _copias(base: Path) -> list:
    """De la más vieja a la más nueva (la fecha es lo último del nombre)."""
    return sorted(carpeta(base).glob("base-*.db"), key=lambda c: c.stem.split("-")[-2:])


def _en_curso(base: Path) -> list:
    return [c for c in _copias(base) if _marca(c).exists()]


def _leer(marca: Path) -> dict:
    try:
        return json.loads(marca.read_text(encoding="utf-8"))
    except (OSError, ValueError):       # cortada a mitad: es como si no hubiera anotado nada
        return {}


def preparar(base: Path, origen: str | None, destino: str) -> Path:
    """Deja lista la copia (nueva o la del intento anterior) y devuelve su ruta."""
    base, origen = Path(base).resolve(), origen or "sin_version"
    donde = carpeta(base)
    abiertas = _en_curso(base)
    esperada = {"origen": origen, "destino": destino, **_huella(base)}
    for c in abiertas:
        if _leer(_marca(c)) == esperada:
            return c
    if len(abiertas) >= QUEDAN:
        raise NoSeActualiza(
            f"No se actualizó la base: ya hay {len(abiertas)} copias de intentos que no terminaron en {donde}. "
            "Mové esa carpeta a otro lado (no la borres) y volvé a abrir GEZARMA. Los datos no se tocaron.")
    try:
        donde.mkdir(mode=0o700, exist_ok=True)
        for resto in donde.glob("*.tmp"):
            resto.unlink(missing_ok=True)
        falta = base.stat().st_size + MARGEN_BYTES - shutil.disk_usage(donde).free
        if falta > 0:
            raise NoSeActualiza(
                f"No se actualizó la base: no hay espacio para copiarla antes en {donde}. Faltan "
                f"{-(-falta // (1024 * 1024))} MB. Liberá espacio y volvé a abrir GEZARMA. Los datos no se tocaron.")
        copia = donde / f"base-{origen}-a-{destino}-{now_local():%Y%m%d-%H%M%S}.db"
        while copia.exists():            # dos intentos en el mismo segundo
            copia = copia.with_name(copia.stem + "x.db")
        temporal = copia.with_suffix(".tmp")
        with closing(sqlite3.connect(base, timeout=30)) as viva, closing(sqlite3.connect(temporal)) as nueva:
            viva.backup(nueva)
        try:
            temporal.chmod(0o600)
        except OSError:                  # discos que no lo permiten
            pass
        _marca(copia).write_text(json.dumps({"origen": origen, "destino": destino}), encoding="utf-8")
        os.replace(temporal, copia)
    except (OSError, sqlite3.Error) as e:
        raise NoSeActualiza(f"No se actualizó la base: no se pudo copiarla antes en {donde} "
                            f"({getattr(e, 'strerror', None) or e}). Los datos no se tocaron.") from e
    log.info("Se copió la base antes de actualizarla: %s", copia)
    return copia


def fallo(base: Path, copia: Path) -> None:
    """La actualización no terminó: anota cómo quedó la base (después de fallar, que pudo tocar el
    archivo) para reconocerla en el próximo intento, y dice dónde está la copia."""
    datos = {k: v for k, v in _leer(_marca(copia)).items() if k in ("origen", "destino")}
    try:
        _marca(copia).write_text(json.dumps({**datos, **_huella(base)}), encoding="utf-8")
    except OSError:
        pass
    log.error("La actualización de la base no terminó. La base de antes está en %s. Esa copia no trae los "
              "adjuntos: la carpeta de adjuntos no se toca.", copia)


def cerrar(base: Path) -> None:
    """No queda nada pendiente: las copias dejan de estar en curso y se conservan las últimas."""
    copias = _copias(base) if carpeta(base).is_dir() else []
    for i, c in enumerate(copias):
        try:
            _marca(c).unlink(missing_ok=True)
            if i < len(copias) - QUEDAN:
                c.unlink()
        except OSError as e:             # en Windows, abierta: queda para la próxima
            log.warning("No se pudo ordenar la copia %s (%s)", c, e.strerror or e)
