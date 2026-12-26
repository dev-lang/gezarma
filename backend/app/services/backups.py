"""
backups.py — Copias de seguridad: un zip con la base (SQLite) y los adjuntos.

- crear(motivo): hace la copia con la app funcionando. La base se copia con la API
  de backup de sqlite3 (copiar el archivo en caliente podría dejarlo a medias) y se
  revisa: si está dañada no se guarda nada, y así la rotación no borra las buenas.
- tarea_diaria(db): una copia automática por día y la rotación de las viejas.
- anotar(db, copia): después de una copia buena. Cómo salió la última queda en la base
  («copias_estado»), para que cada problema se avise una sola vez aunque se reinicie.

No lleva secretos: ni el archivo `secret_key`, ni el `.env`, ni los ajustes de tipo
"secret" (la contraseña SMTP se borra de la copia). Sí lleva los datos de los
clientes y los hashes de las contraseñas, así que solo la ve un administrador.
"""
import json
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
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from .. import ajustes, config, database, models
from ..version import VERSION
from . import avisos, candado, copia_previa
from ..timeutils import iso_utc, now_local, to_utc_naive

log = logging.getLogger("uvicorn.error")

MANUAL, AUTOMATICO = "manual", "automatico"
MARGEN_BYTES = 50 * 1024 * 1024     # lo que tiene que quedar libre además de la copia
DIAS_SIN_COPIA = 3                  # desde cuándo una copia automática que falla llega a la campana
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


class BaseDanada(ErrorBackup):
    """SQLite no puede leer la base entera: una copia nueva saldría igual de rota."""


class _Dano(sqlite3.DatabaseError):
    """Lo que encontró quick_check."""


def _es_dano(e: Exception) -> bool:
    codigo = getattr(e, "sqlite_errorcode", None) or 0
    return isinstance(e, _Dano) or codigo & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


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
    """Copia consistente y revisada de la base, sin los ajustes secretos. Devuelve (ruta, versión de Alembic)."""
    cruda, limpia = carpeta / "cruda.db", carpeta / "limpia.db"
    with closing(sqlite3.connect(origen, timeout=30)) as viva, closing(sqlite3.connect(cruda)) as copia:
        viva.backup(copia)
        revision = copia.execute("PRAGMA quick_check(1)").fetchone()[0]
        if revision != "ok":
            raise _Dano(revision)
        secretos = [clave for clave, d in ajustes.DEFS.items() if d["tipo"] == "secret"]
        copia.executemany("DELETE FROM config_sistema WHERE clave = ?", [(c,) for c in secretos])
        copia.commit()
        version = copia.execute("SELECT version_num FROM alembic_version").fetchone()
        # Reescribe la base: lo borrado no queda en las páginas libres del archivo
        copia.execute("VACUUM INTO ?", (str(limpia),))
    cruda.unlink()
    return limpia, version[0] if version else "desconocida"


def _faltan(copia: Path, entraron: set) -> list:
    """El N° de RMA de cada adjunto que la base nombra y no entró en el zip."""
    raiz, faltan = Path(config.UPLOAD_DIR).resolve(), []
    with closing(sqlite3.connect(copia)) as c:
        for rma, ticket, guardado, ruta_vieja in c.execute(
                "SELECT t.numero_rma, a.ticket_id, a.nombre_guardado, a.ruta_archivo "
                "FROM adjuntos a LEFT JOIN tickets t ON t.id = a.ticket_id ORDER BY a.id"):
            if f"uploads/ticket_{ticket}/{guardado}" in entraron:
                continue
            vieja = Path(ruta_vieja or "").resolve()         # donde lo busca el ticket si no está en su carpeta
            if not (vieja.is_relative_to(raiz) and "uploads/" + vieja.relative_to(raiz).as_posix() in entraron):
                faltan.append(rma or "un ticket borrado")
    return faltan


def _renglon_faltan(faltan: list) -> str:
    if not faltan:
        return ""
    de = list(dict.fromkeys(faltan))
    cuales = ", ".join(de[:20]) + (f" y otros {len(de) - 20} tickets" if len(de) > 20 else "")
    cuantos = "Falta 1 adjunto" if len(faltan) == 1 else f"Faltan {len(faltan)} adjuntos"
    return f"\n  {cuantos}: la base lo nombra, pero no se encontró el archivo o no se pudo leer.\n  Tickets: {cuales}"


def _leeme(fecha: datetime, version: str, ruta_base: Path, faltan: list) -> str:
    base = ruta_base.name
    return f"""COPIA DE SEGURIDAD DE GEZARMA
Fecha: {fecha:%d/%m/%Y %H:%M:%S} ({config.TIMEZONE})
Versión de GEZARMA: {VERSION}
Versión de la base (Alembic): {version}

QUÉ INCLUYE
- {base}: la base de datos (tickets, clientes, stock, presupuestos, ajustes).
- uploads/: los archivos adjuntos y el logo del taller.{_renglon_faltan(faltan)}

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
- Antes de que entren los demás, revisá Administración → Usuarios y Power BI: vuelven a estar activos
  los que diste de baja y los accesos que revocaste después de esta copia. También vuelven como
  estaban los datos de clientes que corregiste después.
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
    _controlar_espacio(carpeta, base, _adjuntos(base))
    fecha = now_local().replace(microsecond=0)
    while (carpeta / fecha.strftime(_FORMATO)).exists():    # dos copias en el mismo segundo
        fecha += timedelta(seconds=1)
    with tempfile.TemporaryDirectory(prefix=_TEMPORAL, dir=carpeta, ignore_cleanup_errors=True) as tmp:
        copia, version = _copiar_base(base, Path(tmp))
        parcial = Path(tmp) / "copia.zip"
        entraron = set()
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            z.comment = motivo.encode()
            z.write(copia, base.name)
            for ruta, adentro in _adjuntos(base):       # otra vez: el que subieron mientras se copiaba la base
                tipo = zipfile.ZIP_STORED if ruta.suffix.lower() in _YA_COMPRIMIDOS else zipfile.ZIP_DEFLATED
                try:
                    z.write(ruta, adentro, compress_type=tipo)
                except OSError as e:         # lo borraron mientras se copiaba, o está bloqueado (Windows)
                    log.warning("Copia de seguridad: no se pudo incluir %s (%s)", adentro, e)
                    continue
                entraron.add(adentro)
            faltan = _faltan(copia, entraron)
            z.writestr("LEEME.txt", _leeme(fecha, version, base, faltan))
        try:
            parcial.chmod(0o600)
        except OSError:                      # carpetas de red que no lo permiten
            pass
        final = carpeta / fecha.strftime(_FORMATO)
        parcial.replace(final)
    if faltan:
        log.warning("Copia de seguridad: faltan %d adjunto(s) que la base nombra. Su LEEME.txt dice de qué tickets.", len(faltan))
    return {**_datos(final), "faltan": len(faltan)}


def crear(motivo: str = MANUAL) -> dict:
    """Hace una copia ahora y devuelve sus datos. Una a la vez."""
    if not _en_curso.acquire(blocking=False):
        raise ErrorBackup("Ya se está haciendo una copia de seguridad. Esperá a que termine.", 409)
    try:
        return _armar(motivo)
    except (OSError, sqlite3.Error) as e:
        log.exception("Error haciendo la copia de seguridad")
        if _es_dano(e):
            raise BaseDanada("La base de datos está dañada: no se guardó la copia, y las anteriores no se borran. "
                             "No sigas cargando datos: restaurá la última copia o pedí ayuda.", 500) from e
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


def _archivos(carpeta: Path = None) -> list:
    """Las copias que hay (en BACKUP_DIR si no se dice otra), de la más nueva a la más vieja."""
    validos = []
    for ruta in Path(carpeta or config.BACKUP_DIR).glob("gezarma-*.zip"):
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


# ── Cómo salió la última ─────────────────────────────────────────────────────
def _estado(db) -> dict:
    """{ultima, copia, faltan, fallo, fallo_fecha, avisado}: lo que haya."""
    try:
        return json.loads(ajustes.get(db, "copias_estado") or "{}")
    except ValueError:
        return {}


def _guardar_estado(db, estado: dict) -> None:
    ajustes.set(db, "copias_estado", json.dumps({k: v for k, v in estado.items() if v}, ensure_ascii=False))
    db.commit()
    ajustes.invalidar_cache()


def _avisar(db, titulo: str, mensaje: str) -> None:
    avisos.notificar(db, avisos.admins(db), models.TipoNotificacion.SISTEMA, titulo, mensaje)


def como_salio(db) -> dict:
    """Para la pantalla: por qué falló la última automática y cuántos adjuntos le faltan a la última copia."""
    e, archivos = _estado(db), _archivos()
    return {"fallo": {"motivo": e["fallo"], "fecha": e["fallo_fecha"]} if e.get("fallo") else None,
            "faltan": e.get("faltan", 0) if archivos and archivos[0].name == e.get("copia") else 0}


def anotar(db, copia: dict) -> None:
    """Después de una copia buena: se cierra el problema que hubiera, y si le faltan más adjuntos
    que a la anterior, se avisa (que falten no es una falla: la copia sirve igual)."""
    antes, faltan = _estado(db), copia["faltan"]
    if faltan > antes.get("faltan", 0):
        _avisar(db, "Faltan adjuntos en la copia de seguridad",
                (f"A la última copia le faltan {faltan} adjuntos: los tickets los nombran, pero no se encontró el archivo. "
                 if faltan > 1 else
                 "A la última copia le falta 1 adjunto: un ticket lo nombra, pero no se encontró el archivo. ")
                + "El LEEME.txt de la copia dice de qué tickets son. Si cambiaste de lugar la carpeta de adjuntos, volvé a ponerla.")
    hoy = now_local().date().isoformat()
    _guardar_estado(db, {"ultima": hoy if copia["motivo"] == AUTOMATICO else antes.get("ultima"),
                         "copia": copia["nombre"], "faltan": faltan})


def _ultima_automatica(estado: dict, hoy: date) -> date | None:
    """Según los archivos o según lo anotado: con el disco de las copias desenchufado no se ve ninguna."""
    dias = [_fecha(a.name).date() for a in _archivos() if _motivo(a) == AUTOMATICO]
    if estado.get("ultima"):
        dias.append(date.fromisoformat(estado["ultima"]))
    return max((d for d in dias if d <= hoy), default=None)


def _anotar_fallo(db, error: ErrorBackup, hoy: date) -> None:
    """Se reintenta en cada vuelta: al log va una vez por día, y a la campana una por problema."""
    al_log = _aviso.get("dia") != hoy
    _aviso["dia"] = hoy
    if al_log:
        log.warning("Copia de seguridad automática: %s", error)
    try:
        estado = _estado(db)
        ultima = _ultima_automatica(estado, hoy)
        cual = f"La última copia automática es del {ultima:%d/%m/%Y}." if ultima else ""
        if isinstance(error, BaseDanada):
            if estado.get("avisado") != "base":
                _avisar(db, "La base de datos está dañada", f"{error} {cual}".strip())
                estado["avisado"] = "base"
        elif not estado.get("avisado") and (ultima is None or (hoy - ultima).days >= DIAS_SIN_COPIA):
            _avisar(db, "No se están haciendo las copias de seguridad",
                    f"{cual or 'Todavía no se pudo hacer ninguna copia automática.'} El motivo: {error}")
            estado["avisado"] = "copia"
        _guardar_estado(db, {**estado, "fallo": str(error), "fallo_fecha": iso_utc(to_utc_naive(now_local()))})
    except SQLAlchemyError as e:       # con la base dañada o el disco lleno puede no entrar
        db.rollback()
        if al_log:
            log.warning("Copia de seguridad: no se pudo avisar en la campana (%s)", getattr(e, "orig", None) or type(e).__name__)


# ── Rotación y tarea diaria ──────────────────────────────────────────────────
def rotar(carpeta: Path = None, diarios: int = None, semanales: int = None) -> list:
    """Deja la última copia automática de cada uno de los últimos `diarios` días con copia y la
    última de cada una de las últimas `semanales` semanas (en BACKUP_DIR, lo que diga la
    configuración). Las manuales no se tocan. Devuelve los nombres borrados."""
    diarios = config.BACKUP_DIARIOS if diarios is None else diarios
    semanales = config.BACKUP_SEMANALES if semanales is None else semanales
    automaticas = [a for a in _archivos(carpeta) if _motivo(a) == AUTOMATICO]
    por_dia, por_semana = {}, {}
    for a in automaticas:           # de la más nueva a la más vieja: queda la última de cada período
        dia = _fecha(a.name).date()
        por_dia.setdefault(dia, a)
        por_semana.setdefault(dia.isocalendar()[:2], a)
    quedan = set(list(por_dia.values())[:diarios] + list(por_semana.values())[:semanales])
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


def tarea_diaria(db) -> int:
    """Para la tarea periódica: la copia del día, si todavía no está. Si falla, se
    vuelve a intentar en la próxima vuelta."""
    if not (config.BACKUP_AUTOMATICO and es_sqlite()):
        return 0
    hoy = now_local().date()
    if any(_fecha(a.name).date() == hoy and _motivo(a) == AUTOMATICO for a in _archivos()):
        return 0
    try:
        copia = crear(AUTOMATICO)
    except ErrorBackup as e:
        if e.status != 409:            # alguien está haciendo una a mano: la automática sale en la próxima vuelta
            _anotar_fallo(db, e, hoy)
        return 0
    rotar()
    anotar(db, copia)
    return 1
