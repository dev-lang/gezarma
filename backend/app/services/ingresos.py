"""
ingresos.py — Límites de ingreso: frenar al que prueba claves sin dejar afuera al taller.

Tres topes, todos derivados de `login_max_intentos` (Administración → Seguridad):
- por conexión y usuario (el valor): el que se equivoca se frena solo a sí mismo. Un ingreso
  correcto lo pone en cero;
- por cuenta (el triple): probar claves de una cuenta desde muchas conexiones;
- por conexión (seis veces): probar muchas cuentas desde una conexión.

Un tope bloquea si los últimos N fallos entran en una misma ventana (`login_ventana_segundos`)
y desde el último no pasó `login_bloqueo_segundos`. Lo usan igual el ingreso y la pantalla.
Lo que se intenta durante un bloqueo no se anota: insistir no lo alarga.

Si el usuario no existe no se guarda lo escrito (a veces es la clave): va un código que sale
de eso y de SECRET_KEY, para que un nombre inventado se cuente y responda igual que uno real.
"""
import hashlib
import hmac
import logging
from collections import defaultdict
from datetime import timedelta
from functools import lru_cache
from math import ceil

from fastapi import HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import auth, config, models
from ..timeutils import utcnow

log = logging.getLogger("uvicorn.error")
POR_CUENTA, POR_CONEXION = 3, 6     # veces login_max_intentos
DIAS_GUARDADOS = 90
# Lo que se cambia en Administración → Seguridad e ingresos
LIMITES = {"login_max_intentos": {"default": 5, "label": "Máx. intentos de login fallidos"},
           "login_ventana_segundos": {"default": 300, "label": "Ventana de tiempo (segundos)",
                                      "en_registro": "Ventana de tiempo de los intentos de ingreso (segundos)"},
           "login_bloqueo_segundos": {"default": 600, "label": "Tiempo de bloqueo (segundos)",
                                      "en_registro": "Tiempo de bloqueo del ingreso (segundos)"}}
_aviso_proxy: set = set()           # una sola vez por proceso


def _limites(db: Session) -> tuple[int, int, int]:
    """(máximo de intentos, segundos de la ventana, segundos de bloqueo)"""
    C = models.ConfigSistema
    v = {c: d["default"] for c, d in LIMITES.items()}
    v.update({c: int(x) for c, x in db.query(C.clave, C.valor).filter(C.clave.in_(v))})
    return tuple(v.values())


def clave_de(db: Session, username: str) -> str:
    """Con qué nombre se anota un intento: el usuario si existe; si no, un código."""
    if db.query(models.Usuario.id).filter_by(username=username).first():
        return username
    return "?" + hmac.new(config.SECRET_KEY.encode(), b"ingreso:" + username.encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:20]


def _restante(fechas: list, tope: int, ventana: int, bloqueo: int, ahora) -> int:
    """Segundos que faltan para poder probar de nuevo (0 = no está bloqueado).
    `fechas`: los fallos, del más nuevo al más viejo."""
    if len(fechas) < tope or (fechas[0] - fechas[tope - 1]).total_seconds() > ventana:
        return 0
    return max(0, ceil(bloqueo - (ahora - fechas[0]).total_seconds()))


def _fallos(db: Session, ahora, ventana: int, bloqueo: int, *filtro) -> list:
    A = models.LoginAttempt
    return (db.query(A.id, A.fecha, A.ip_address, A.username)
            .filter(A.exitoso.is_(False), A.fecha >= ahora - timedelta(seconds=ventana + bloqueo), *filtro)
            .order_by(A.fecha.desc(), A.id.desc()).all())


def _ultimo_bueno(db: Session, ip: str, clave: str):
    A = models.LoginAttempt
    return db.query(func.max(A.id)).filter(A.exitoso.is_(True), A.ip_address == ip, A.username == clave).scalar()


def _de_ingreso(db: Session, fallos: list, ip: str, clave: str) -> list:
    """Los fallos de esa conexión con ese usuario, desde su último ingreso correcto."""
    bueno = _ultimo_bueno(db, ip, clave)
    return [f.fecha for f in fallos if f.ip_address == ip and f.username == clave and (bueno is None or f.id > bueno)]


def controlar(db: Session, ip: str, clave: str) -> None:
    """429 con la espera real si esa conexión, esa cuenta o las dos juntas están bloqueadas."""
    n, ventana, bloqueo = _limites(db)
    A, ahora = models.LoginAttempt, utcnow()
    fallos = _fallos(db, ahora, ventana, bloqueo, (A.ip_address == ip) | (A.username == clave))
    espera = max(_restante(_de_ingreso(db, fallos, ip, clave), n, ventana, bloqueo, ahora),
                 _restante([f.fecha for f in fallos if f.username == clave], n * POR_CUENTA, ventana, bloqueo, ahora),
                 _restante([f.fecha for f in fallos if f.ip_address == ip], n * POR_CONEXION, ventana, bloqueo, ahora))
    if espera:
        raise HTTPException(status_code=429, detail=f"Demasiados intentos fallidos. Intentá de nuevo en {espera} segundos.",
                            headers={"Retry-After": str(espera)})


def anotar(db: Session, ip: str, clave: str, exitoso: bool) -> None:
    db.add(models.LoginAttempt(ip_address=ip, username=clave, exitoso=exitoso, fecha=utcnow()))
    db.commit()


@lru_cache(maxsize=1)
def _hash_de_relleno() -> str:
    import secrets
    return auth.get_password_hash(secrets.token_hex(16))


def clave_correcta(usuario, password: str) -> bool:
    """Compara siempre contra un hash: si no, por lo que tarda se sabría qué usuarios existen."""
    guardado = usuario.password_hash if usuario else None
    return auth.verify_password(password, guardado or _hash_de_relleno()) and bool(guardado)


# ── Pantalla «Intentos de login» ─────────────────────────────────────────────
def listado(db: Session) -> list:
    """Los fallos recientes por conexión y usuario, y las cuentas y conexiones bloqueadas.
    Primero lo bloqueado. `clave` es lo que hay que mandar para desbloquear."""
    n, ventana, bloqueo = _limites(db)
    ahora = utcnow()
    fallos = _fallos(db, ahora, ventana, bloqueo)
    pares, cuentas, conexiones = defaultdict(list), defaultdict(list), defaultdict(list)
    for f in fallos:
        pares[f.ip_address, f.username].append(f.fecha)
        cuentas[f.username].append(f.fecha)
        conexiones[f.ip_address].append(f.fecha)

    def fila(tipo, ip, clave, fechas, restante):
        return {"tipo": tipo, "ip": ip, "clave": clave, "usuario": None if not clave or clave.startswith("?") else clave,
                "intentos": len(fechas), "bloqueado": restante > 0, "restante": restante}
    filas = [fila("cuenta", None, c, f, r) for c, f in cuentas.items()
             if (r := _restante(f, n * POR_CUENTA, ventana, bloqueo, ahora))]
    filas += [fila("conexion", ip, None, f, r) for ip, f in conexiones.items()
              if (r := _restante(f, n * POR_CONEXION, ventana, bloqueo, ahora))]
    for ip, c in pares:
        f = _de_ingreso(db, fallos, ip, c)
        if f:
            filas.append(fila("ingreso", ip, c, f, _restante(f, n, ventana, bloqueo, ahora)))
    return sorted(filas, key=lambda x: (not x["bloqueado"], -x["intentos"]))


def desbloquear(db: Session, ip: str = None, clave: str = None) -> int:
    """Borra los fallos de esa conexión, de esa cuenta o de las dos juntas (sin nada: todos)."""
    A = models.LoginAttempt
    q = db.query(A).filter(A.exitoso.is_(False))
    if ip:
        q = q.filter(A.ip_address == ip)
    if clave:
        q = q.filter(A.username == clave)
    n = q.delete(synchronize_session=False)
    db.commit()
    return n


# ── Limpieza diaria ──────────────────────────────────────────────────────────
def limpiar(db: Session) -> int:
    """A los 90 días se borran, salvo el último ingreso correcto de cada usuario que todavía
    existe. Y los fallos viejos con un usuario que no existe, que guardaban lo escrito, ya."""
    A, U = models.LoginAttempt, models.Usuario
    existe = A.username.in_(db.query(U.username))
    ultimos = (db.query(func.max(A.id)).filter(A.exitoso.is_(True), existe).group_by(A.username))
    viejos = (A.fecha < utcnow() - timedelta(days=DIAS_GUARDADOS)) & A.id.notin_(ultimos)
    en_claro = A.exitoso.is_(False) & ~existe & ~A.username.like("?%")
    n = db.query(A).filter(viejos | en_claro).delete(synchronize_session=False)
    db.commit()
    return n


# ── Proxy sin configurar ─────────────────────────────────────────────────────
def revisar_proxy(request: Request) -> None:
    """Si llega X-Forwarded-For y la conexión sigue siendo la del proxy, no se confía en él: para
    los límites, todos son la misma conexión. Va al registro del servidor, una vez."""
    reenviado = request.headers.get("x-forwarded-for")
    ip = request.client.host if request.client else ""
    if reenviado and ip not in [x.strip() for x in reenviado.split(",")] and not _aviso_proxy:
        _aviso_proxy.add(ip)
        log.warning("GEZARMA parece estar detrás de un proxy (%s) que no está en FORWARDED_ALLOW_IPS: todos los que entran "
                    "cuentan como una sola conexión, y los límites de ingreso y del seguimiento público pueden frenar a "
                    "todos juntos. Ver «Deploy» en el README.", ip)
