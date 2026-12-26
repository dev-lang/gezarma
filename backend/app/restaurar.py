"""
restaurar.py — Vuelve a poner una copia de seguridad.

    python -m backend.app.restaurar ARCHIVO

ARCHIVO es el zip de Administración → Copias de seguridad, o una copia .db de
antes-de-actualizar/. En Windows alcanza con arrastrarlo sobre GEZARMA.bat.

Primero prepara y revisa todo aparte. Recién con la confirmación toca lo actual, y no lo
borra: lo mueve a antes-de-restaurar-FECHA/. Si algo falla lo devuelve; si se corta la
luz, queda la marca «.restaurando» y la próxima vez se devuelve antes de empezar.

No actualiza la base: eso lo hace la app al arrancar. Así también sirve para volver a una
versión anterior del programa.
"""
import errno
import json
import os
import re
import shutil
import sqlite3
import sys
import zipfile
import zlib
from contextlib import closing
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import config
from .database import versiones_conocidas
from .services import backups, candado
from .services.ticket_service import ROLE_PREFIX, pasar_serie
from .timeutils import now_local, utcnow

APARTADO = "antes-de-restaurar-"
SALTO = 100                      # números de RMA que se saltean: los dados después de la copia ya tienen etiqueta
_AUXILIARES = ("-wal", "-shm", "-journal")
_MB = 1024 * 1024


class NoSeRestaura(Exception):
    """No se cambió nada. El mensaje dice por qué."""


# ── Mover y marcar ───────────────────────────────────────────────────────────
def _mover(origen: Path, destino: Path) -> None:
    """Un archivo con su nombre final está siempre completo, también entre discos distintos."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(origen, destino)
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, "winerror", None) != 17:    # 17: otra unidad de Windows
            raise
        parcial = destino.with_name(destino.name + ".parte")
        shutil.copy2(origen, parcial)
        os.replace(parcial, destino)
        origen.unlink()


def _marcar(base: Path, **datos) -> None:
    marca = candado.archivo(base, candado.RESTAURANDO)
    parcial = marca.with_name(marca.name + ".parte")
    with open(parcial, "w", encoding="utf-8") as f:
        json.dump(datos, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(parcial, marca)


def _lo_actual(base: Path, con_adjuntos: bool, menos: Path = None) -> list:
    """[(dónde está, dónde va dentro de la carpeta apartada)]"""
    lista = [(r, r.name) for r in (base, *(base.with_name(base.name + s) for s in _AUXILIARES)) if r.exists()]
    if con_adjuntos:
        lista += [(r, adentro) for r, adentro in backups._adjuntos(base) if r != menos]
    return lista


def _devolver(base: Path) -> None:
    """Deja todo como estaba antes de empezar. Se puede cortar y volver a correr."""
    marca = candado.archivo(base, candado.RESTAURANDO)
    datos = json.loads(marca.read_text(encoding="utf-8"))
    carpeta = base.parent / datos["carpeta"]
    if datos["fase"] == "poniendo":              # lo que hay en su lugar es de la copia: se saca
        for ruta, _ in _lo_actual(base, datos["adjuntos"], Path(datos["archivo"])):
            ruta.unlink()
        _marcar(base, **{**datos, "fase": "apartando"})
    raiz = Path(config.UPLOAD_DIR).resolve()
    for ruta in sorted(carpeta.rglob("*")):
        adentro = ruta.relative_to(carpeta)
        if ruta.is_dir() or adentro.parts[0] == "nuevo" or ruta.name.endswith(".parte"):
            continue
        en_uploads = adentro.parts[0] == "uploads" and len(adentro.parts) > 1
        _mover(ruta, raiz.joinpath(*adentro.parts[1:]) if en_uploads else base.parent / adentro)
    marca.unlink()
    shutil.rmtree(carpeta, ignore_errors=True)


# ── Preparar la copia ────────────────────────────────────────────────────────
def _ruta_sana(nombre: str) -> bool:
    partes = PurePosixPath(nombre).parts
    return (len(partes) > 1 and partes[0] == "uploads" and ".." not in partes
            and not any(c in nombre for c in '\\:\0') and partes[-1] not in ("secret_key", ".env"))


def _controlar_espacio(donde: Path, bytes_: int) -> None:
    libre = shutil.disk_usage(donde).free
    if libre < bytes_ + backups.MARGEN_BYTES:
        falta = -(-(bytes_ + backups.MARGEN_BYTES - libre) // _MB)
        raise NoSeRestaura(f"No hay espacio en {donde}: faltan {falta} MB.")


def _abrir_zip(archivo: Path, nuevo: Path, extra: int) -> tuple:
    """Extrae el zip en `nuevo` (base.db y uploads/). Devuelve (trae adjuntos, fecha)."""
    with zipfile.ZipFile(archivo) as z:
        entradas = [e for e in z.infolist() if not e.is_dir()]
        sueltas = [e for e in entradas if "/" not in e.filename and e.filename != "LEEME.txt"]
        adjuntos = [e for e in entradas if e.filename != "LEEME.txt" and e not in sueltas]
        if len(sueltas) != 1 or not all(_ruta_sana(e.filename) for e in adjuntos):
            raise NoSeRestaura("Este zip no es una copia de seguridad de GEZARMA.")
        subidos = sum(e.file_size for e in adjuntos)
        _controlar_espacio(nuevo, sueltas[0].file_size + subidos + extra)
        for e in [*sueltas, *adjuntos]:          # leer cada archivo entero también controla que esté sano
            destino = nuevo / "base.db" if e in sueltas else nuevo.joinpath(*PurePosixPath(e.filename).parts)
            destino.parent.mkdir(parents=True, exist_ok=True)
            with z.open(e) as desde, open(destino, "wb") as hacia:
                shutil.copyfileobj(desde, hacia, _MB)
        fecha = None
        if "LEEME.txt" in z.namelist():
            fecha = re.search(r"^Fecha: (\S+ \S+)", z.read("LEEME.txt").decode("utf-8", "replace"), re.M)
        fecha = datetime.strptime(fecha[1], "%d/%m/%Y %H:%M:%S") if fecha else datetime(*sueltas[0].date_time)
    return bool(adjuntos), fecha


def _abrir_db(archivo: Path, nuevo: Path) -> datetime:
    _controlar_espacio(nuevo, archivo.stat().st_size)
    with closing(sqlite3.connect(f"{archivo.as_uri()}?mode=ro", uri=True)) as desde, \
            closing(sqlite3.connect(nuevo / "base.db")) as hacia:
        desde.backup(hacia)
    fecha = re.search(r"-(\d{8}-\d{6})x*$", archivo.stem)
    return datetime.strptime(fecha[1], "%Y%m%d-%H%M%S") if fecha else datetime.fromtimestamp(archivo.stat().st_mtime)


def _revisar_base(ruta: Path) -> dict:
    with closing(sqlite3.connect(ruta)) as c:
        if c.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise NoSeRestaura("La base de la copia está dañada.")
        tablas = {t for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not {"usuarios", "tickets"} <= tablas:
            raise NoSeRestaura("Este archivo no es una base de GEZARMA.")
        version = c.execute("SELECT version_num FROM alembic_version").fetchone() if "alembic_version" in tablas else None
        if version and version[0] not in versiones_conocidas():
            raise NoSeRestaura("La copia es de una versión más nueva de GEZARMA. Actualizá el programa y probá de nuevo.")
        ultimo = c.execute("SELECT numero_rma FROM tickets ORDER BY id DESC LIMIT 1").fetchone()
        return {"tickets": c.execute("SELECT count(*) FROM tickets").fetchone()[0], "ultimo": ultimo and ultimo[0]}


def _ajustar_base(ruta: Path) -> list:
    """Lo que no puede volver atrás con los datos. Devuelve el próximo N° de RMA de cada prefijo."""
    proximos = []
    with closing(sqlite3.connect(ruta)) as c:
        if c.execute("SELECT 1 FROM sqlite_master WHERE name = 'rma_counters'").fetchone():
            anio = now_local().year
            hay = set(c.execute("SELECT year, rol_prefix FROM rma_counters"))
            for id_, serie, seq in c.execute("SELECT id, serie, last_seq FROM rma_counters").fetchall():
                c.execute("UPDATE rma_counters SET serie = ?, last_seq = ? WHERE id = ?",
                          (*pasar_serie(serie, seq + SALTO), id_))
            for prefijo in [*ROLE_PREFIX.values(), "OT"]:      # en enero, una copia de diciembre no los trae
                if (anio, prefijo) not in hay:
                    c.execute("INSERT INTO rma_counters (year, rol_prefix, serie, last_seq) VALUES (?, ?, 'AA', ?)",
                              (anio, prefijo, SALTO))
            for prefijo, serie, seq in c.execute("SELECT rol_prefix, serie, last_seq FROM rma_counters "
                                                 "WHERE year = ? ORDER BY rol_prefix", (anio,)):
                serie, seq = pasar_serie(serie, seq + 1)
                proximos.append(f"RMA-{anio}-{prefijo}{serie}{seq:03d}")
        if any(col[1] == "retiro_ultimo_aviso" for col in c.execute("PRAGMA table_info(tickets)")):
            # Los entregados después de la copia vuelven a «para retirar»: que no salga un aviso apenas abra
            c.execute("UPDATE tickets SET retiro_ultimo_aviso = ? WHERE retiro_ultimo_aviso IS NOT NULL",
                      (utcnow().strftime("%Y-%m-%d %H:%M:%S.%f"),))
        c.commit()
    return proximos


# ── Cambiar una por otra ─────────────────────────────────────────────────────
def _cambiar(base: Path, carpeta: Path, archivo: Path, con_adjuntos: bool) -> None:
    datos = {"carpeta": carpeta.name, "adjuntos": con_adjuntos, "archivo": str(archivo)}
    nuevo, raiz = carpeta / "nuevo", Path(config.UPLOAD_DIR).resolve()
    _marcar(base, fase="apartando", **datos)
    try:
        for ruta, adentro in _lo_actual(base, con_adjuntos, archivo):
            _mover(ruta, carpeta / adentro)
        _marcar(base, fase="poniendo", **datos)
        for ruta in sorted((nuevo / "uploads").rglob("*")):
            if ruta.is_file():
                destino = raiz / ruta.relative_to(nuevo / "uploads")
                if destino.exists():
                    raise NoSeRestaura(f"La copia pisaría un archivo que no es un adjunto: {destino}")
                _mover(ruta, destino)
        _mover(nuevo / "base.db", base)
    except BaseException:
        _devolver(base)
        raise
    candado.archivo(base, candado.RESTAURANDO).unlink()


def _limpiar(base: Path) -> None:
    """Restos de una preparación cortada: todavía no se había tocado nada."""
    for carpeta in base.parent.glob(APARTADO + "*"):
        shutil.rmtree(carpeta / "nuevo", ignore_errors=True)
        if carpeta.is_dir() and not any(carpeta.iterdir()):
            carpeta.rmdir()


def _final(fecha: datetime, carpeta: Path, proximos: list, es_zip: bool) -> str:
    pasos = [f"Cargá de nuevo lo que se haya ingresado después del {fecha:%d/%m/%Y a las %H:%M}."]
    if proximos:
        pasos.append(f"Los números de RMA saltan {SALTO}, para no repetir etiquetas ya pegadas. Los próximos son "
                     f"{', '.join(proximos)}. Comparalos con la última etiqueta: si la etiqueta es mayor, pedí ayuda "
                     "antes de cargar equipos.")
    pasos.append("En los próximos días revisá los equipos entregados después de la copia: figuran otra vez para "
                 "retirar y al cliente le puede llegar un recordatorio. Pasa lo mismo con los presupuestos ya "
                 "respondidos, si tenés prendido ese recordatorio.")
    pasos.append("Usuarios: los que diste de baja y los accesos de reportes que revocaste después de la copia "
                 "vuelven a estar activos.")
    if es_zip:
        pasos.append("Si la contraseña del correo estaba cargada en Ajustes, volvé a ponerla.")
    if carpeta.exists():
        pasos.append(f"Lo que había antes quedó en {carpeta}. Cuando veas que está todo bien, podés borrar esa carpeta.")
    return "\nListo, la copia está restaurada. Ya podés abrir GEZARMA.\n\nLo que falta revisar:\n" \
        + "\n".join(f"  {i}. {p}" for i, p in enumerate(pasos, 1))


def restaurar(archivo: Path, preguntar=input, decir=print) -> bool:
    """Devuelve False si la persona no confirmó. Lanza NoSeRestaura si no se puede."""
    if not backups.es_sqlite():
        raise NoSeRestaura("Este comando solo sirve con SQLite.")
    base, archivo = backups._base(), Path(archivo).expanduser().resolve()
    if not archivo.is_file():
        raise NoSeRestaura(f"No existe el archivo {archivo}")
    if archivo == base:
        raise NoSeRestaura("Ese archivo es la base que se está usando, no una copia.")
    try:
        archivo.open("rb").close()
    except OSError as e:            # si sigue, parece que la copia está dañada
        raise NoSeRestaura(f"No se puede leer {archivo} ({e.strerror or e}): falta permiso, la copia no se llegó a mirar. "
                           "Con Docker la tiene que poder leer el usuario 10001: chmod a+r RUTA_DEL_ZIP") from e
    try:
        if not candado.tomar(base):
            decir("No se pudo comprobar si GEZARMA está abierto: asegurate de que no lo esté.")
    except candado.EnUso:
        raise NoSeRestaura("GEZARMA está abierto. Cerralo (Ctrl+C en su ventana) y probá de nuevo.") from None
    try:
        return _con_candado(base, archivo, preguntar, decir)
    finally:
        candado.soltar(base)


def _con_candado(base: Path, archivo: Path, preguntar, decir) -> bool:
    if candado.archivo(base, candado.RESTAURANDO).exists():
        decir("Había quedado una restauración a medias: se devuelve lo que había antes de empezar de nuevo.")
        _devolver(base)
    _limpiar(base)
    carpeta = base.parent / f"{APARTADO}{now_local():%Y%m%d-%H%M%S}"
    while carpeta.exists():
        carpeta = carpeta.with_name(carpeta.name + "x")
    nuevo = carpeta / "nuevo"
    nuevo.mkdir(parents=True, mode=0o700)
    try:
        decir(f"Revisando {archivo.name}...")
        try:
            es_zip = zipfile.is_zipfile(archivo)
            if es_zip:
                raiz = Path(config.UPLOAD_DIR).resolve()
                otro_disco = raiz.exists() and raiz.stat().st_dev != nuevo.stat().st_dev
                extra = sum(r.stat().st_size for r, _ in _lo_actual(base, True)) if otro_disco else 0
                con_adjuntos, fecha = _abrir_zip(archivo, nuevo, extra)
                if otro_disco:
                    _controlar_espacio(raiz, sum(r.stat().st_size for r in (nuevo / "uploads").rglob("*") if r.is_file()))
            else:
                con_adjuntos, fecha = False, _abrir_db(archivo, nuevo)
            datos = _revisar_base(nuevo / "base.db")
            proximos = _ajustar_base(nuevo / "base.db")
        except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, sqlite3.DatabaseError) as e:
            raise NoSeRestaura(f"La copia está dañada o no es de GEZARMA ({e}).") from e
        decir(f"\nCopia del {fecha:%d/%m/%Y a las %H:%M}: {datos['tickets']} ticket{'' if datos['tickets'] == 1 else 's'}"
              + (f", el último {datos['ultimo']}." if datos["ultimo"] else "."))
        decir("Los adjuntos también se reemplazan por los de la copia." if con_adjuntos
              else "La copia no trae adjuntos: los actuales no se tocan.")
        decir("Lo que hay ahora no se borra: queda aparte, en una carpeta al lado de la base.")
        try:
            respuesta = preguntar("\nPara seguir escribí RESTAURAR y Enter. Para salir sin cambiar nada, solo Enter: ")
        except (EOFError, KeyboardInterrupt):
            respuesta = ""
        if respuesta.strip().upper() != "RESTAURAR":
            decir("No se cambió nada.")
            return False
        _cambiar(base, carpeta, archivo, con_adjuntos)
    finally:
        if not candado.archivo(base, candado.RESTAURANDO).exists():
            _limpiar(base)
    decir(_final(fecha, carpeta, proximos, es_zip))
    return True


def main(argv: list = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for salida in (sys.stdout, sys.stderr):      # consolas de Windows sin todas las letras
        if hasattr(salida, "reconfigure"):
            salida.reconfigure(errors="replace")
    if len(argv) != 1:
        print("Uso: python -m backend.app.restaurar ARCHIVO   (el .zip de la copia, o un .db de antes-de-actualizar)")
        return 1
    try:
        return 0 if restaurar(argv[0]) else 1
    except (NoSeRestaura, OSError) as e:
        print(f"\nNo se restauró: {e}")
        from .services.backups import _base
        if candado.archivo(_base(), candado.RESTAURANDO).exists():
            print("Quedó a medias. No abras GEZARMA: volvé a correr esto mismo y primero devuelve lo que había.")
        else:
            print("Lo que había quedó igual.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
