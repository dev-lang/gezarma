"""
cotizaciones.py — Cotización del dólar (solo administradores).
"""
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, database, models
from ..services import cotizaciones as svc

router = APIRouter(prefix="/cotizaciones", tags=["cotizaciones"])
ADMIN = auth.check_role([models.UserRole.ADMINISTRADOR])


class CotizacionIn(BaseModel):
    fecha: date
    valor: float = Field(..., gt=0)


class LoteIn(BaseModel):
    filas: List[CotizacionIn] = Field(..., max_length=5000)


@router.get("/")
def listar(desde: Optional[date] = Query(None), hasta: Optional[date] = Query(None), limite: int = Query(60, ge=1, le=5000),
           db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    q = db.query(models.Cotizacion).filter(models.Cotizacion.moneda == "USD")
    if desde:
        q = q.filter(models.Cotizacion.fecha >= desde)
    if hasta:
        q = q.filter(models.Cotizacion.fecha <= hasta)
    filas = q.order_by(models.Cotizacion.fecha.desc()).limit(limite).all()
    return {"resumen": svc.resumen(db),
            "filas": [{"fecha": c.fecha.isoformat(), "valor": c.valor, "fuente": c.fuente} for c in filas]}


@router.post("/actualizar")
def actualizar(db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    """Trae ya del BCRA lo que falte (no espera a la vuelta diaria)."""
    from .. import ajustes
    if ajustes.get(db, "cotizacion_fuente") != "bcra":
        raise HTTPException(status_code=400, detail="La cotización está en carga manual (Ajustes → Taller).")
    try:
        n = svc.actualizar(db, forzar=True)
    except svc.ErrorCotizacion as e:
        db.rollback()
        raise HTTPException(status_code=502, detail=str(e))
    return {"nuevas": n, "resumen": svc.resumen(db)}


@router.post("/")
def cargar(data: LoteIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    """Carga a mano (una o varias). Pisa lo que hubiera esos días."""
    from ..services.horas import hoy
    if any(f.fecha > hoy() for f in data.filas):
        raise HTTPException(status_code=400, detail="No se puede cargar una cotización de un día futuro")
    n = svc.guardar(db, [(f.fecha, f.valor) for f in data.filas], fuente="manual")
    db.commit()
    return {"guardadas": n, "resumen": svc.resumen(db)}


@router.delete("/{fecha}", status_code=204)
def borrar(fecha: date, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    c = db.query(models.Cotizacion).filter_by(fecha=fecha, moneda="USD").first()
    if c is None:
        raise HTTPException(status_code=404, detail="No hay cotización ese día")
    db.delete(c)
    db.commit()
