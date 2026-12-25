"""
importes.py — Cuánto paga el cliente: neto, IVA y total final, en un solo lugar.

Lo usan el papel, los mails, la API, la lista de pendientes y el historial: todos dicen el
mismo número. El IVA se suma solo si los precios se cargan sin IVA y el taller prendió
«Sumar el IVA al total que ve el cliente».

En un borrador valen los ajustes de hoy. Al enviarlo se guardan en `Presupuesto.condiciones`,
y desde ahí cambiar un ajuste no lo mueve. Los enviados antes de que existiera la columna la
tienen vacía: se muestran como siempre, sin sumar nada.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from .. import ajustes, models
from ..timeutils import iso_utc, utcnow

_CENTAVO = Decimal("0.01")


@dataclass(frozen=True)
class Importes:
    neto: float
    iva: float | None          # None = no se suma aparte
    final: float
    alicuota: int | None


def _redondear(n: Decimal) -> Decimal:
    return n.quantize(_CENTAVO, rounding=ROUND_HALF_UP)


def calcular(neto: float, sumar: bool, alicuota: int) -> Importes:
    """El neto se redondea a centavos antes de sumar, y el IVA una sola vez, sobre ese neto:
    neto + IVA da siempre el total impreso."""
    n = _redondear(Decimal(str(round(neto or 0, 6))))
    if not sumar:
        return Importes(float(n), None, float(n), None)
    iva = _redondear(n * Decimal(alicuota) / 100)
    return Importes(float(n), float(iva), float(n + iva), alicuota)


def criterio(db: Session) -> dict:
    """Los ajustes de hoy: cómo se cargan los precios y si al cliente se le suma el IVA."""
    precios = ajustes.get(db, "precios_con_iva")
    return {"precios": precios, "suma_iva": precios == "sin" and bool(ajustes.get(db, "sumar_iva")),
            "alicuota": ajustes.get(db, "alicuota_iva") or 0}


def va_sin_iva(db: Session) -> bool:
    """El cliente va a leer un total sin IVA y nada se lo aclara."""
    c = criterio(db)
    return c["precios"] == "sin" and not c["suma_iva"]


def al_enviar(db: Session, p: models.Presupuesto) -> None:
    """Fija con qué condiciones se le envía. Reenviar las guarda de nuevo."""
    p.condiciones = {**criterio(db), "enviado": iso_utc(utcnow())}


def del_presupuesto(db: Session, p: models.Presupuesto) -> Importes:
    if p.estado == models.PresupuestoEstado.BORRADOR:
        c = criterio(db)
    else:
        c = p.condiciones or {}
    return calcular(p.precio_total, bool(c.get("suma_iva")), c.get("alicuota") or 0)
