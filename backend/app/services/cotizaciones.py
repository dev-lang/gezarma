"""
cotizaciones.py — Cotización diaria del dólar, para ver montos en dólares
(Finanzas y Power BI).

Fuente por defecto: la API pública de Estadísticas Cambiarias del BCRA (sin token
ni registro), que publica un tipo de cambio de referencia por día hábil. También
se puede cargar a mano. Se guardan solo los días con dato; para un fin de semana
o feriado se usa la cotización anterior más cercana.
"""
import json
import logging
import ssl
import urllib.error
import urllib.parse
import urllib.request
from bisect import bisect_right
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import ajustes, models

log = logging.getLogger("uvicorn.error")

BCRA_URL = "https://api.bcra.gob.ar/estadisticascambiarias/v1.0/Cotizaciones/{moneda}"
LIMITE = 1000            # máximo de la API por página
MAX_HISTORIA_DIAS = 5 * 365
_intento = {}            # moneda → último día en que se intentó traer (una vez por día)


class ErrorCotizacion(Exception):
    pass


def _pedir(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "GEZARMA"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detalle = "; ".join(json.loads(e.read().decode("utf-8")).get("errorMessages") or [])
        except Exception:
            detalle = ""
        raise ErrorCotizacion(f"El BCRA respondió {e.code}{': ' + detalle if detalle else ''}")
    except (urllib.error.URLError, ssl.SSLError, TimeoutError, OSError) as e:
        raise ErrorCotizacion(f"No se pudo conectar con el BCRA ({getattr(e, 'reason', e)})")
    except ValueError:
        raise ErrorCotizacion("El BCRA devolvió una respuesta que no se entiende")


def traer_bcra(desde: date, hasta: date, moneda: str = "USD") -> list:
    """[(fecha, valor)] de la API del BCRA entre esas fechas (paginado)."""
    filas, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"fechadesde": desde.isoformat(), "fechahasta": hasta.isoformat(),
                                    "limit": LIMITE, "offset": offset})
        datos = _pedir(BCRA_URL.format(moneda=moneda) + "?" + q)
        resultados = datos.get("results") or []
        for r in resultados:
            if not r.get("fecha"):
                continue
            for d in r.get("detalle") or []:
                if d.get("codigoMoneda") == moneda and d.get("tipoCotizacion"):
                    filas.append((date.fromisoformat(r["fecha"][:10]), float(d["tipoCotizacion"])))
        total = ((datos.get("metadata") or {}).get("resultset") or {}).get("count", len(resultados))
        offset += len(resultados)
        if not resultados or offset >= total:
            return filas


def guardar(db: Session, filas: list, fuente: str = "bcra", moneda: str = "USD", pisar_manual: bool = False) -> int:
    """Guarda [(fecha, valor)]. Lo cargado a mano no lo pisa una carga automática."""
    existentes = {c.fecha: c for c in db.query(models.Cotizacion).filter(
        models.Cotizacion.moneda == moneda, models.Cotizacion.fecha.in_([f for f, _ in filas]))} if filas else {}
    n = 0
    for fecha, valor in filas:
        if valor is None or valor <= 0:
            continue
        c = existentes.get(fecha)
        if c is None:
            db.add(models.Cotizacion(fecha=fecha, moneda=moneda, valor=round(valor, 4), fuente=fuente))
            n += 1
        elif c.fuente != "manual" or pisar_manual or fuente == "manual":
            if c.valor != round(valor, 4) or c.fuente != fuente:
                c.valor, c.fuente = round(valor, 4), fuente
                n += 1
    return n


def _primera_fecha_de_datos(db: Session):
    """La fecha más vieja con algo para convertir (tickets, pedidos, movimientos)."""
    from ..timeutils import utc_to_local
    candidatas = [db.query(func.min(models.Ticket.fecha_creacion)).scalar(),
                  db.query(func.min(models.PedidoProveedor.fecha_creacion)).scalar(),
                  db.query(func.min(models.StockMovimiento.fecha)).scalar()]
    candidatas = [utc_to_local(c).date() for c in candidatas if c]
    return min(candidatas) if candidatas else None


def actualizar(db: Session, hoy: date | None = None, moneda: str = "USD", forzar: bool = False) -> int:
    """Trae del BCRA lo que falta hasta hoy (la primera vez, desde el dato más viejo
    del sistema). Una vez por día salvo `forzar`. Devuelve cuántas guardó."""
    from .horas import hoy as hoy_local
    hoy = hoy or hoy_local()
    if ajustes.get(db, "cotizacion_fuente") != "bcra":
        return 0
    if not forzar and _intento.get(moneda) == hoy:
        return 0
    _intento[moneda] = hoy
    q = db.query(func.min(models.Cotizacion.fecha), func.max(models.Cotizacion.fecha)).filter(models.Cotizacion.moneda == moneda)
    primera, ultima = q.one()
    # Desde una semana antes del dato más viejo: así un fin de semana o feriado
    # al principio también tiene la cotización hábil anterior
    inicio = max(min(_primera_fecha_de_datos(db) or hoy, hoy - timedelta(days=30)) - timedelta(days=7),
                 hoy - timedelta(days=MAX_HISTORIA_DIAS))
    tramos = []
    if ultima is None:
        tramos.append((inicio, hoy))
    else:
        if inicio < primera:                       # aparecieron datos más viejos (p. ej. una importación)
            tramos.append((inicio, primera - timedelta(days=1)))
        if ultima < hoy:
            tramos.append((ultima + timedelta(days=1), hoy))
    n = 0
    for desde, hasta in tramos:
        if desde <= hasta:
            n += guardar(db, traer_bcra(desde, hasta, moneda), "bcra", moneda)
    db.commit()
    return n


def tarea_diaria(db: Session) -> int:
    """Para la tarea periódica: si el BCRA no responde, avisa en el log y sigue."""
    try:
        return actualizar(db)
    except ErrorCotizacion as e:
        db.rollback()
        log.warning("Cotización del dólar: %s (se vuelve a intentar mañana o con «Actualizar ahora»)", e)
        return 0


class Conversor:
    """Pasa montos en pesos a dólares con la cotización de cada fecha (la del día o
    la anterior más cercana). Carga las cotizaciones una sola vez."""

    def __init__(self, db: Session, moneda: str = "USD"):
        filas = (db.query(models.Cotizacion.fecha, models.Cotizacion.valor)
                 .filter(models.Cotizacion.moneda == moneda).order_by(models.Cotizacion.fecha).all())
        self.fechas = [f for f, _ in filas]
        self.valores = [v for _, v in filas]

    def valor(self, fecha: date):
        i = bisect_right(self.fechas, fecha)
        return self.valores[i - 1] if i else None

    def a_dolares(self, pesos: float, fecha: date):
        v = self.valor(fecha)
        return pesos / v if v else None


def resumen(db: Session, moneda: str = "USD") -> dict:
    ult = (db.query(models.Cotizacion).filter(models.Cotizacion.moneda == moneda)
           .order_by(models.Cotizacion.fecha.desc()).first())
    primera = db.query(func.min(models.Cotizacion.fecha)).filter(models.Cotizacion.moneda == moneda).scalar()
    return {"fuente": ajustes.get(db, "cotizacion_fuente"), "moneda": moneda,
            "ultima_fecha": ult.fecha.isoformat() if ult else None, "ultimo_valor": ult.valor if ult else None,
            "ultima_fuente": ult.fuente if ult else None,
            "desde": primera.isoformat() if primera else None,
            "cantidad": db.query(func.count(models.Cotizacion.id)).filter(models.Cotizacion.moneda == moneda).scalar()}
