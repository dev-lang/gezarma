"""
candado.py — Que dos programas no usen la misma base a la vez.

Dos archivos al lado de la base (con rma_system.db: rma_system.db.en-uso y
rma_system.db.restaurando):

- «.en-uso» tiene un candado del sistema operativo, que se suelta solo si el proceso
  muere. Lo toman la app mientras corre y los comandos que tocan la base.
- «.restaurando» existe mientras se restaura una copia (backend/app/restaurar.py). Si
  quedó de un corte, la app no arranca: crearía una base vacía en el lugar de la buena.

El archivo «.en-uso» no se borra al soltarlo: borrarlo dejaría que dos procesos crean
tener el candado, cada uno sobre un archivo distinto.
"""
import errno
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger("uvicorn.error")
EN_USO, RESTAURANDO = ".en-uso", ".restaurando"
_OCUPADO = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK}
_tomados = {}                      # ruta → [descriptor, cuántas veces lo tomó este proceso]
_turno = threading.Lock()


class EnUso(RuntimeError):
    """Otro proceso está usando la base."""


def archivo(base, sufijo: str) -> Path:
    base = Path(base).resolve()
    return base.with_name(base.name + sufijo)


def _trabar(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def tomar(base) -> bool:
    """Toma el candado o lanza EnUso. Devuelve False si el disco no admite candados: ahí no
    hay forma de saberlo y se sigue sin él."""
    ruta = archivo(base, EN_USO)
    with _turno:
        if ruta in _tomados:
            _tomados[ruta][1] += 1
            return True
        try:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(ruta, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as e:
            log.warning("No se pudo crear %s (%s): no se controla si hay otro GEZARMA con esta base.",
                        ruta, e.strerror or e)
            return False
        try:
            _trabar(fd)
        except OSError as e:
            os.close(fd)
            if e.errno in _OCUPADO:
                raise EnUso(f"Ya hay un GEZARMA abierto con esta base ({Path(base).resolve()}). "
                            "Cerralo antes, o usá el que ya está abierto.") from e
            log.warning("Este disco no admite candados (%s): no se controla si hay otro GEZARMA con esta base.",
                        e.strerror or e)
            return False
        _tomados[ruta] = [fd, 1]
        return True


def soltar(base) -> None:
    ruta = archivo(base, EN_USO)
    with _turno:
        if ruta not in _tomados:
            return
        _tomados[ruta][1] -= 1
        if _tomados[ruta][1] == 0:
            os.close(_tomados.pop(ruta)[0])      # cerrar el archivo suelta el candado


def revisar_restauracion(base) -> None:
    if archivo(base, RESTAURANDO).exists():
        raise RuntimeError("Quedó una restauración a medias, así que GEZARMA no abre para no pisar los datos. "
                           "Volvé a restaurar la copia: primero devuelve lo que había y después empieza de nuevo.")
