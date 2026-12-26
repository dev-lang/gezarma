"""
segunda_copia.py — Cada copia de seguridad, también en otro disco (un pendrive, un disco externo o un NAS).

La carpeta se elige en Administración → Copias de seguridad. GEZARMA no la crea: deja en ella una marca, y
sin la marca no escribe. Un NAS sin montar deja una carpeta vacía en el mismo disco, y parecería que hay
una segunda copia.

El envío va en un hilo aparte, con su propia sesión: con un NAS colgado se traba cualquier acceso, hasta
mirar si existe la carpeta, y eso no puede frenar la copia local ni las demás tareas. Lo que se muestra y
el aviso de los tres días salen de lo anotado en la base («copia_segunda_estado»), sin tocar el disco.

Solo escribe la marca y archivos gezarma-FECHA.zip, y solo borra las automáticas viejas que llevó.
"""
import json
import logging
import re
import secrets
import shutil
import threading
from datetime import date
from pathlib import Path

from .. import ajustes, config, database, models
from ..timeutils import iso_utc, now_local, to_utc_naive
from . import auditoria, avisos, backups
from .backups import ErrorBackup

log = logging.getLogger("uvicorn.error")
MARCA = "gezarma-segunda-copia.txt"
QUEDAN = 3                      # automáticas en la segunda carpeta
DIAS_SIN_LLEGAR = 3
ESPERA_AL_GUARDAR, ESPERA_AL_CREAR = 10, 8          # segundos
_MB = 1024 * 1024
_NO_RESPONDE = "La carpeta no responde: puede que el disco o el NAS esté apagado o desconectado."
_lanzando = threading.Lock()
_hilo: threading.Thread | None = None
_ultimo = {}                    # cómo salió el último envío de este arranque: {"estado", "motivo"}


# ── La carpeta ───────────────────────────────────────────────────────────────
def _codigo_de(texto: str) -> str | None:
    m = re.search(r"^Código: (\w+)", texto, re.M)
    return m and m[1]


def _revisar(carpeta: Path) -> None:
    """Las carpetas que no pueden ser. Se mira al elegirla y antes de cada envío: BACKUP_DIR puede cambiar
    después, y rotar en la de siempre borraría copias."""
    if not carpeta.is_absolute():
        raise ErrorBackup("Escribí la ruta completa, como la ve la PC del servidor. Por ejemplo: E:\\copias-gezarma")
    if not carpeta.is_dir():
        raise ErrorBackup(f"No existe la carpeta {carpeta}. Creala primero: GEZARMA no la crea, para no escribir en un "
                          "disco que no está conectado.")
    real = carpeta.resolve()
    if real.is_relative_to(Path(config.BACKUP_DIR).resolve()):
        raise ErrorBackup("En esa carpeta ya se guardan las copias. Elegí una en otro disco: un pendrive, un disco "
                          "externo o una carpeta de red.")
    if real.is_relative_to(Path(config.UPLOAD_DIR).resolve()):
        raise ErrorBackup("Esa carpeta es la de los adjuntos: cada copia llevaría adentro a las anteriores. Elegí otra.")
    if real.is_relative_to((config.ROOT_DIR / "frontend").resolve()):
        raise ErrorBackup("Lo que hay en esa carpeta se puede bajar sin iniciar sesión. Elegí otra.")


def _preparar(carpeta: Path, codigo: str) -> bool:
    """Deja la marca. Devuelve si está en el mismo disco que la base."""
    _revisar(carpeta)
    marca = carpeta / MARCA
    try:
        if marca.exists():
            if _codigo_de(marca.read_text(encoding="utf-8")) != codigo:
                raise ErrorBackup("Esa carpeta ya recibe las copias de otra instalación de GEZARMA, y se borrarían una a la "
                                  f"otra. Elegí otra, o borrá de ahí el archivo {MARCA} si esa instalación ya no se usa.")
        else:
            marca.write_text("En esta carpeta GEZARMA guarda una segunda copia de seguridad.\n"
                             "No borres este archivo: si no está, GEZARMA deja de guardar acá.\n"
                             "Las copias llevan datos de tus clientes, sin cifrar.\n"
                             f"Código: {codigo}\n", encoding="utf-8")
        return carpeta.stat().st_dev == backups._base().parent.stat().st_dev
    except OSError as e:
        raise ErrorBackup(f"No se puede escribir en {carpeta}: {e.strerror or e}") from e


def _con_limite(funcion, *args):
    """El resultado, o un error si tarda: la pantalla no se queda esperando a un NAS colgado."""
    salida = {}

    def _correr():
        try:
            salida["valor"] = funcion(*args)
        except Exception as e:
            salida["error"] = e
    hilo = threading.Thread(target=_correr, daemon=True)
    hilo.start()
    hilo.join(ESPERA_AL_GUARDAR)
    if hilo.is_alive():
        raise ErrorBackup(_NO_RESPONDE)
    if "error" in salida:
        raise salida["error"]
    return salida["valor"]


def elegir(db, carpeta: str, quien: models.Usuario) -> None:
    """Guarda la carpeta (vacía = apagada) y ya lleva la última copia."""
    carpeta = carpeta.strip().strip('"').strip()         # «Copiar como ruta de acceso» la da entre comillas
    antes = _estado(db)
    codigo = antes.get("codigo") or secrets.token_hex(4)
    mismo_disco = _con_limite(_preparar, Path(carpeta), codigo) if carpeta else False
    _ultimo.clear()
    vieja = ajustes.get(db, "copia_segunda_carpeta")
    if carpeta != vieja:
        antes = {}                                       # en la nueva todavía no hay ninguna
    auditoria.cambios_de_ajustes(db, quien, {"copia_segunda_carpeta": vieja}, {"copia_segunda_carpeta": carpeta})
    ajustes.set(db, "copia_segunda_carpeta", carpeta)
    _guardar_estado(db, {**antes, "codigo": codigo, "mismo_disco": mismo_disco, "fallo": None, "pendiente": None, "avisado": None})
    llevar(db)


# ── Lo anotado ───────────────────────────────────────────────────────────────
def _estado(db) -> dict:
    """{codigo, mismo_disco, copia, ultima, pendiente, fallo, fallo_fecha, avisado}: lo que haya."""
    try:
        return json.loads(ajustes.get(db, "copia_segunda_estado") or "{}")
    except ValueError:
        return {}


def _guardar_estado(db, estado: dict) -> None:
    ajustes.set(db, "copia_segunda_estado", json.dumps({k: v for k, v in estado.items() if v}, ensure_ascii=False))
    db.commit()
    ajustes.invalidar_cache()


def para_pantalla(db) -> dict:
    e = _estado(db)
    return {"carpeta": ajustes.get(db, "copia_segunda_carpeta"), "mismo_disco": bool(e.get("mismo_disco")),
            "copia": e.get("copia"), "ultima": e.get("ultima"), "en_camino": _andando(),
            "fallo": {"motivo": e["fallo"], "fecha": e["fallo_fecha"]} if e.get("fallo") else None}


# ── Llevar ───────────────────────────────────────────────────────────────────
def _andando() -> bool:
    return _hilo is not None and _hilo.is_alive()


def esperar(segundos: float) -> None:
    if _hilo is not None:
        _hilo.join(segundos)


def _falta(estado: dict) -> str | None:
    """La última copia local, si es más nueva que la última que llegó."""
    locales = backups._archivos()
    return locales[0].name if locales and locales[0].name > estado.get("copia", "") else None


def _copiar(nombre: str, carpeta: Path, codigo: str) -> None:
    if not carpeta.is_dir():
        raise ErrorBackup(f"No está la carpeta {carpeta}. Conectá el disco o el NAS.")
    _revisar(carpeta)
    marca = carpeta / MARCA
    if not marca.is_file() or _codigo_de(marca.read_text(encoding="utf-8")) != codigo:
        raise ErrorBackup(f"En {carpeta} no está la marca de GEZARMA ({MARCA}): puede ser otro disco, o un NAS sin conectar. "
                          "Si es la carpeta correcta, volvé a guardarla.")
    origen, destino = backups.ruta(nombre), carpeta / nombre
    tamano, libre = origen.stat().st_size, shutil.disk_usage(carpeta).free
    if libre < tamano:
        raise ErrorBackup(f"No hay espacio en {carpeta}: hacen falta {-(-tamano // _MB)} MB y quedan {libre // _MB} MB libres.")
    for resto in carpeta.glob(".tmp-gezarma-*.zip"):         # de un envío cortado (sacaron el pendrive, se cortó la luz)
        resto.unlink(missing_ok=True)
    parcial = carpeta / f".tmp-{nombre}"
    try:
        shutil.copyfile(origen, parcial)
        try:
            parcial.chmod(0o600)            # como la local
        except OSError:                     # pendrives y carpetas de red que no lo permiten
            pass
        parcial.replace(destino)
    finally:
        parcial.unlink(missing_ok=True)
    _revisar(carpeta)
    backups.rotar(carpeta, diarios=QUEDAN, semanales=0)


def _llevar(nombre: str, carpeta: str, codigo: str) -> None:
    """Lo que corre en el hilo."""
    motivo = None
    try:
        _copiar(nombre, Path(carpeta), codigo)
    except ErrorBackup as e:
        motivo = str(e)
    except OSError as e:
        motivo = f"No se pudo escribir en {carpeta}: {e.strerror or e}"
    with database.SessionLocal() as db:
        ajustes.invalidar_cache()
        if ajustes.get(db, "copia_segunda_carpeta") != carpeta:        # la cambiaron mientras tanto
            return
        estado, ahora = _estado(db), iso_utc(to_utc_naive(now_local()))
        if motivo:
            if _ultimo.get("motivo") != motivo:                        # se reintenta en cada vuelta: al registro, una vez
                log.warning("Segunda copia: %s", motivo)
            estado |= {"fallo": motivo, "fallo_fecha": ahora}
        else:
            estado = {"codigo": codigo, "mismo_disco": estado.get("mismo_disco"), "copia": nombre, "ultima": ahora}
        _guardar_estado(db, estado)
    _ultimo.clear()
    _ultimo.update({"estado": "fallo", "motivo": motivo} if motivo else {"estado": "llego"})


def _lanzar(db, estado: dict, nombre: str) -> None:
    global _hilo
    with _lanzando:
        if _andando():
            return
        if not estado.get("pendiente"):                                # desde cuándo hay una que no llega
            _guardar_estado(db, {**estado, "pendiente": now_local().date().isoformat()})
        # daemon: un envío colgado no impide cerrar GEZARMA
        _hilo = threading.Thread(target=_llevar, args=(nombre, ajustes.get(db, "copia_segunda_carpeta"), estado["codigo"]),
                                 name="segunda-copia", daemon=True)
        _hilo.start()


def llevar(db, segundos: float = 0) -> dict | None:
    """Lleva la última que falte y espera un poco para poder decir cómo salió. None si está apagada."""
    if not ajustes.get(db, "copia_segunda_carpeta"):
        return None
    estado = _estado(db)
    nombre = _falta(estado)
    if nombre:
        _lanzar(db, estado, nombre)
    esperar(segundos)
    return {"estado": "en_camino"} if _andando() else dict(_ultimo)


def revisar(db) -> int:
    """En cada vuelta de la tarea periódica: lleva la última que falte, aunque la local del día ya esté
    hecha, y avisa si hace tres días que no llega ninguna. No espera ni toca el disco."""
    if not ajustes.get(db, "copia_segunda_carpeta"):
        return 0
    estado = _estado(db)
    nombre = _falta(estado)
    if not nombre:
        return 0
    trabado, avisados = _andando(), 0
    # Con lo que pasó desde que se abrió GEZARMA: si la PC estuvo apagada, primero se intenta
    if (trabado or _ultimo.get("estado") == "fallo") and not estado.get("avisado"):
        dias = (now_local().date() - date.fromisoformat(estado["pendiente"])).days
        if dias >= DIAS_SIN_LLEGAR:
            avisos.notificar(db, avisos.admins(db), models.TipoNotificacion.SISTEMA, "La segunda copia no está llegando",
                             f"Hace {dias} días que no llega ninguna copia a {ajustes.get(db, 'copia_segunda_carpeta')}. El motivo: "
                             f"{_NO_RESPONDE if trabado else estado['fallo']} Revisá el disco y reiniciá GEZARMA.")
            estado["avisado"], avisados = True, 1
            _guardar_estado(db, estado)
    if not trabado:
        _lanzar(db, estado, nombre)
    return avisados
