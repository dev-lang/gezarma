"""
backups.py — Copias de seguridad: un zip con la base (SQLite) y los adjuntos.

- crear(motivo): hace la copia con la app funcionando. La base se copia con la API
  de backup de sqlite3 (copiar el archivo en caliente podría dejarlo a medias).
- tarea_diaria(db): una copia automática por día y la rotación de las viejas.

No lleva secretos: ni el archivo `secret_key`, ni el `.env`, ni los ajustes de tipo
"secret" (la contraseña SMTP se borra de la copia). Sí lleva los datos de los
clientes y los hashes de las contraseñas, así que solo la ve un administrador.
"""
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from .. import ajustes, config, database
from ..version import VERSION
from . import candado, copia_previa
from ..timeutils import iso_utc, now_local, to_utc_naive

log = logging.getLogger("uvicorn.error")

MANUAL, AUTOMATICO = "manual", "automatico"
MARGEN_BYTES = 50 * 1024 * 1024     # lo que tiene que quedar libre además de la copia
_FORMATO = "gezarma-%Y%m%d-%H%M%S.zip"
_NOMBRE = re.compile(r"gezarma-[0-9]{8}-[0-9]{6}\.zip")
_TEMPORAL = ".tmp-"
_YA_COMPRIMIDOS = {".jpg", ".jpeg", ".png", ".pdf", ".zip"}   # comprimirlos otra vez es solo procesador
_en_curso = threading.Lock()
_aviso = {}                         # último día en que se avisó en el log que falló


class ErrorBackup(Exception):
    """Error para mostrar tal cual; `status` es el código HTTP que le corresponde."""

    def __init__(self, mensaje: str, status: int = 400):
        super().__init__(mensaje)
        self.status = status


# ── Qué se copia ─────────────────────────────────────────────────────────────
def es_sqlite() -> bool:
    url = database.engine.url
    return url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:")


def _base() -> Path:
    if not es_sqlite():
        raise ErrorBackup("Los backups automáticos solo funcionan con SQLite")
    return Path(database.engine.url.database).resolve()


def _adjuntos(base: Path) -> list:
    """[(ruta, ruta dentro del zip)]. Si la carpeta de adjuntos fuera la misma que la
    de datos, saltea la base, las copias, el registro y la clave. No sigue enlaces simbólicos."""
    raiz = Path(config.UPLOAD_DIR).resolve()
    saltear = {Path(config.BACKUP_DIR).resolve(), Path(config.REGISTROS_DIR).resolve(),
              copia_previa.carpeta(base)}
    afuera = {config.SECRET_KEY_ARCHIVO.expanduser().resolve(), base,
              *(base.with_name(base.name + s) for s in ("-wal", "-shm", "-journal", candado.EN_USO, candado.RESTAURANDO))}
    archivos = []
    for carpeta, subcarpetas, nombres in os.walk(raiz):
        actual = Path(carpeta)
        subcarpetas[:] = sorted(s for s in subcarpetas if actual / s not in saltear
                                and not (actual == base.parent and s.startswith("antes-de-restaurar-")))
        for nombre in sorted(nombres):
            ruta = actual / nombre
            if ruta in afuera or nombre in ("secret_key", ".env") or ruta.is_symlink() or not ruta.is_file():
                continue
            archivos.append((ruta, "uploads/" + ruta.relative_to(raiz).as_posix()))
    return archivos


def _tamano(ruta: Path) -> int:
    try:
        return ruta.stat().st_size
    except OSError:      # se borró mientras tanto
        return 0


def _copiar_base(origen: Path, carpeta: Path) -> tuple:
    """Copia consistente de la base, sin los ajustes secretos. Devuelve (ruta, versión de Alembic)."""
    cruda, limpia = carpeta / "cruda.db", carpeta / "limpia.db"
    with closing(sqlite3.connect(origen, timeout=30)) as viva, closing(sqlite3.connect(cruda)) as copia:
        viva.backup(copia)
        secretos = [clave for clave, d in ajustes.DEFS.items() if d["tipo"] == "secret"]
        copia.executemany("DELETE FROM config_sistema WHERE clave = ?", [(c,) for c in secretos])
        copia.commit()
        version = copia.execute("SELECT version_num FROM alembic_version").fetchone()
        # Reescribe la base: lo borrado no queda en las páginas libres del archivo
        copia.execute("VACUUM INTO ?", (str(limpia),))
    cruda.unlink()
    return limpia, version[0] if version else "desconocida"


def _leeme(fecha: datetime, version: str, ruta_base: Path) -> str:
    base = ruta_base.name
    return f"""COPIA DE SEGURIDAD DE GEZARMA
Fecha: {fecha:%d/%m/%Y %H:%M:%S} ({config.TIMEZONE})
Versión de GEZARMA: {VERSION}
Versión de la base (Alembic): {version}

QUÉ INCLUYE
- {base}: la base de datos (tickets, clientes, stock, presupuestos, ajustes).
- uploads/: los archivos adjuntos y el logo del taller.

QUÉ NO INCLUYE
- La clave del sistema (secret_key o SECRET_KEY), el archivo .env y la contraseña
  SMTP cargada en el panel. Si los necesitás, guardalos aparte y en un lugar seguro.

CÓMO RESTAURAR
Hace falta la misma versión de GEZARMA o una más nueva, y que esté cerrado.
- En Windows: arrastrá el zip (sin descomprimir) sobre GEZARMA.bat y seguí lo que dice la ventana.
- Con la terminal, desde la carpeta de GEZARMA y con el entorno activado:
    python -m backend.app.restaurar RUTA_DEL_ZIP
- Con Docker, desde la carpeta de docker-compose.yml:
    docker compose stop
    docker compose run --rm -v "RUTA_DEL_ZIP:/copia.zip:ro" gezarma python -m backend.app.restaurar /copia.zip
    docker compose up -d
  Si la copia ya está en el volumen: ... restaurar /data/backups/NOMBRE_DEL_ZIP (sin el -v).
  Si el zip está en el servidor, lo tiene que poder leer el usuario 10001.
Lo que había no se borra: queda en una carpeta antes-de-restaurar-FECHA, al lado de la base.

EN UNA PC O UN SERVIDOR NUEVO
Instalá GEZARMA como dice el README, no lo abras todavía, y seguí los mismos pasos.
Con Docker, antes corré: docker compose build
Si tenés la secret_key de la PC anterior, ponela al lado de la base antes de abrir.

SI EL COMANDO NO ANDA, A MANO
1. Instalá la misma versión de GEZARMA o una más nueva (la base se actualiza sola al arrancar).
2. Detené la aplicación.
3. Guardá aparte la base y los adjuntos actuales, por si hace falta volver atrás.
4. Reemplazá la base por {base}. Si al lado de la base actual hay archivos
   que terminan en -wal, -shm o -journal, sacalos también.
5. Reemplazá la carpeta de adjuntos (UPLOAD_DIR) por uploads/.
   Con Docker, las dos cosas van en el volumen /data y tienen que pertenecer al usuario 10001.
6. Arrancá la aplicación.
En la PC donde se hizo esta copia, la base estaba en {ruta_base}
y los adjuntos en {Path(config.UPLOAD_DIR).resolve()}
A mano, los números de RMA siguen desde los de la copia y pueden repetir etiquetas ya pegadas.

DESPUÉS DE RESTAURAR
- En otra máquina (o sin la secret_key original) hay que volver a iniciar sesión.
- Si la contraseña SMTP estaba cargada en el panel, hay que volver a cargarla en Ajustes.

Este archivo tiene datos de tus clientes: guardalo en un lugar seguro, fuera de la PC del taller.
"""


# ── Crear ────────────────────────────────────────────────────────────────────
def _preparar_carpeta() -> Path:
    carpeta = Path(config.BACKUP_DIR)
    if not carpeta.is_dir():
        carpeta.mkdir(parents=True, mode=0o700)
    ignorar = carpeta / ".gitignore"      # por defecto queda dentro del repo: que nunca se suba
    if not ignorar.exists():
        ignorar.write_text("*\n")
    # Restos de una copia cortada (p. ej. un corte de luz)
    for resto in carpeta.glob(_TEMPORAL + "*"):
        if time.time() - resto.stat().st_mtime > 86400:
            shutil.rmtree(resto, ignore_errors=True)
    return carpeta


def _controlar_espacio(carpeta: Path, base: Path, adjuntos: list) -> None:
    # La base cuenta tres veces: las dos copias de trabajo y la que va en el zip
    hace_falta = 3 * (_tamano(base) + _tamano(base.with_name(base.name + "-wal"))) \
        + sum(_tamano(ruta) for ruta, _ in adjuntos) + MARGEN_BYTES
    libre = shutil.disk_usage(carpeta).free
    if libre < hace_falta:
        mb = 1024 * 1024
        raise ErrorBackup(f"No hay espacio en disco para la copia de seguridad: hacen falta "
                          f"{-(-hace_falta // mb)} MB y quedan {libre // mb} MB libres", 507)


def _armar(motivo: str) -> dict:
    base = _base()
    carpeta = _preparar_carpeta()
    adjuntos = _adjuntos(base)
    _controlar_espacio(carpeta, base, adjuntos)
    fecha = now_local().replace(microsecond=0)
    while (carpeta / fecha.strftime(_FORMATO)).exists():    # dos copias en el mismo segundo
        fecha += timedelta(seconds=1)
    with tempfile.TemporaryDirectory(prefix=_TEMPORAL, dir=carpeta, ignore_cleanup_errors=True) as tmp:
        copia, version = _copiar_base(base, Path(tmp))
        parcial = Path(tmp) / "copia.zip"
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            z.comment = motivo.encode()
            z.writestr("LEEME.txt", _leeme(fecha, version, base))
            z.write(copia, base.name)
            for ruta, adentro in adjuntos:
                tipo = zipfile.ZIP_STORED if ruta.suffix.lower() in _YA_COMPRIMIDOS else zipfile.ZIP_DEFLATED
                try:
                    z.write(ruta, adentro, compress_type=tipo)
                except OSError as e:         # lo borraron mientras se copiaba, o está bloqueado (Windows)
                    log.warning("Copia de seguridad: no se pudo incluir %s (%s)", adentro, e)
                    continue
        try:
            parcial.chmod(0o600)
        except OSError:                      # carpetas de red que no lo permiten
            pass
        final = carpeta / fecha.strftime(_FORMATO)
        parcial.replace(final)
    return _datos(final)


def crear(motivo: str = MANUAL) -> dict:
    """Hace una copia ahora y devuelve sus datos. Una a la vez."""
    if not _en_curso.acquire(blocking=False):
        raise ErrorBackup("Ya se está haciendo una copia de seguridad. Esperá a que termine.", 409)
    try:
        return _armar(motivo)
    except (OSError, sqlite3.Error) as e:
        log.exception("Error haciendo la copia de seguridad")
        raise ErrorBackup(f"No se pudo hacer la copia de seguridad: {getattr(e, 'strerror', None) or e}", 500) from e
    finally:
        _en_curso.release()


# ── Listar, buscar y borrar ──────────────────────────────────────────────────
def _fecha(nombre: str) -> datetime:
    return datetime.strptime(nombre, _FORMATO)


def _motivo(ruta: Path) -> str:
    """Está en el comentario del zip. Si no se puede leer cuenta como manual, así la
    rotación nunca borra un archivo que no hizo ella."""
    try:
        with zipfile.ZipFile(ruta) as z:
            return AUTOMATICO if z.comment == AUTOMATICO.encode() else MANUAL
    except (OSError, zipfile.BadZipFile):
        return MANUAL


def _datos(ruta: Path) -> dict:
    return {"nombre": ruta.name, "fecha": iso_utc(to_utc_naive(_fecha(ruta.name))),
            "bytes": ruta.stat().st_size, "motivo": _motivo(ruta)}


def _archivos() -> list:
    """Las copias que hay, de la más nueva a la más vieja."""
    validos = []
    for ruta in Path(config.BACKUP_DIR).glob("gezarma-*.zip"):
        try:
            if _NOMBRE.fullmatch(ruta.name) and ruta.is_file():
                _fecha(ruta.name)
                validos.append(ruta)
        except ValueError:      # 20261399: no es una fecha
            continue
    return sorted(validos, key=lambda r: r.name, reverse=True)


def listar() -> list:
    datos = []
    for ruta in _archivos():
        try:
            datos.append(_datos(ruta))
        except FileNotFoundError:    # la borraron recién
            continue
    return datos


def ruta(nombre: str) -> Path:
    """La ruta de una copia que existe. El nombre tiene que ser exacto (sin carpetas)."""
    archivo = Path(config.BACKUP_DIR) / nombre if _NOMBRE.fullmatch(nombre) else None
    if archivo is None or not archivo.is_file():
        raise ErrorBackup("No existe esa copia de seguridad", 404)
    return archivo


def borrar(nombre: str) -> None:
    try:
        ruta(nombre).unlink(missing_ok=True)
    except PermissionError as e:   # Windows: abierta por una descarga, el antivirus o el Explorador
        raise ErrorBackup("La copia está en uso (¿se está descargando?). Probá de nuevo en un momento.", 409) from e


# ── Rotación y tarea diaria ──────────────────────────────────────────────────
def rotar() -> list:
    """Deja la última copia automática de cada uno de los últimos BACKUP_DIARIOS días
    con copia y la última de cada una de las últimas BACKUP_SEMANALES semanas. Las
    manuales no se tocan. Devuelve los nombres borrados."""
    automaticas = [a for a in _archivos() if _motivo(a) == AUTOMATICO]
    por_dia, por_semana = {}, {}
    for a in automaticas:           # de la más nueva a la más vieja: queda la última de cada período
        dia = _fecha(a.name).date()
        por_dia.setdefault(dia, a)
        por_semana.setdefault(dia.isocalendar()[:2], a)
    quedan = set(list(por_dia.values())[:config.BACKUP_DIARIOS]
                 + list(por_semana.values())[:config.BACKUP_SEMANALES])
    borradas = []
    for a in automaticas:
        if a in quedan:
            continue
        try:
            a.unlink(missing_ok=True)
            borradas.append(a.name)
        except OSError:            # en Windows, abierta: queda para la próxima rotación
            log.warning("No se pudo borrar la copia vieja %s (¿está abierta?)", a.name)
    return borradas


def automatico() -> bool:
    """Si de verdad se están haciendo solas (hace falta SQLite y las tareas periódicas)."""
    return config.BACKUP_AUTOMATICO and config.TAREAS_PERIODICAS and es_sqlite()


def tarea_diaria(db=None) -> int:
    """Para la tarea periódica: la copia del día, si todavía no está. Si falla, se
    vuelve a intentar en la próxima vuelta, pero avisa en el log una vez por día."""
    if not config.BACKUP_AUTOMATICO:
        return 0
    hoy = now_local().date()
    if any(_fecha(a.name).date() == hoy and _motivo(a) == AUTOMATICO for a in _archivos()):
        return 0
    try:
        crear(AUTOMATICO)
    except ErrorBackup as e:
        if _aviso.get("dia") != hoy:
            _aviso["dia"] = hoy
            log.warning("Copia de seguridad automática: %s", e)
        return 0
    rotar()
    return 1
