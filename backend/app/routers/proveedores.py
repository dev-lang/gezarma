"""
proveedores.py — Proveedores de repuestos (solo administradores).
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, database, models
from ..services import proveedores as svc
from ..timeutils import iso_utc

router = APIRouter(prefix="/proveedores", tags=["proveedores"])
ADMIN = auth.check_role([models.UserRole.ADMINISTRADOR])


class ProveedorIn(BaseModel):
    nombre:         str = Field(..., max_length=120)
    razon_social:   str = Field("", max_length=160)
    cuit:           str = Field("", max_length=20)
    email:          str = Field("", max_length=160)
    telefono:       str = Field("", max_length=60)
    condicion_pago: str = Field("", max_length=60)
    demora_dias:    Optional[int] = Field(None, ge=0, le=365)
    notas:          str = Field("", max_length=2000)
    activo:         bool = True


class UnificarIn(BaseModel):
    queda_id:  int
    se_va_id:  int


class DistintosIn(BaseModel):
    a_id: int
    b_id: int


def _out(p: models.Proveedor, m: dict | None = None) -> dict:
    return {
        "id": p.id, "nombre": p.nombre, "razon_social": p.razon_social, "cuit": p.cuit, "email": p.email,
        "telefono": p.telefono, "condicion_pago": p.condicion_pago, "demora_dias": p.demora_dias,
        "notas": p.notas, "activo": p.activo, "fecha_creacion": iso_utc(p.fecha_creacion) if p.fecha_creacion else None,
        "alias": [a.texto for a in p.alias],
        "faltan": [n for n, v in (("CUIT", p.cuit), ("email", p.email)) if not v],
        "metricas": m,
    }


def _prov(db: Session, pid: int) -> models.Proveedor:
    p = db.get(models.Proveedor, pid)
    if p is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return p


def _limpio(v: str) -> str | None:
    v = " ".join((v or "").split())
    return v or None


def _cargar(db: Session, p: models.Proveedor, data: ProveedorIn) -> None:
    email = _limpio(data.email)
    if email and ("@" not in email or " " in email):
        raise HTTPException(status_code=400, detail="Email inválido")
    for campo in ("razon_social", "cuit", "telefono", "condicion_pago"):
        setattr(p, campo, _limpio(getattr(data, campo)))
    p.email, p.demora_dias, p.activo = email, data.demora_dias, data.activo
    p.notas = (data.notas or "").strip() or None


@router.get("/")
def listar(activos: bool = Query(False), db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    q = db.query(models.Proveedor)
    if activos:
        q = q.filter(models.Proveedor.activo.is_(True))
    provs = q.order_by(models.Proveedor.nombre).all()
    m = svc.metricas(db, [p.id for p in provs])
    return [_out(p, m.get(p.id)) for p in provs]


@router.get("/parecidos")
def parecidos(db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    m = svc.metricas(db)
    vacio = {"repuestos": 0, "abiertos": {}}
    return [{"a": _out(a, m.get(a.id, vacio)), "b": _out(b, m.get(b.id, vacio))} for a, b in svc.parecidos(db)]


@router.post("/", status_code=201)
def crear(data: ProveedorIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    nombre = " ".join(data.nombre.split())
    if not svc.clave(nombre):
        raise HTTPException(status_code=400, detail="Falta el nombre del proveedor")
    existente = svc.buscar(db, nombre)
    if existente:
        raise HTTPException(status_code=400, detail=f"Ya existe el proveedor «{existente.nombre}»")
    p = models.Proveedor(nombre=nombre, clave=svc.clave(nombre))
    _cargar(db, p, data)
    db.add(p)
    db.commit()
    return _out(p, svc.metricas(db, [p.id])[p.id])


@router.get("/{pid}")
def ver(pid: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _prov(db, pid)
    return _out(p, svc.metricas(db, [p.id])[p.id])


@router.put("/{pid}")
def editar(pid: int, data: ProveedorIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _prov(db, pid)
    svc.renombrar(db, p, data.nombre)
    _cargar(db, p, data)
    db.commit()
    return _out(p, svc.metricas(db, [p.id])[p.id])


@router.delete("/{pid}", status_code=204)
def borrar(pid: int, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    p = _prov(db, pid)
    if (db.query(models.Repuesto.id).filter_by(proveedor_id=p.id).first()
            or db.query(models.PedidoProveedor.id).filter_by(proveedor_id=p.id).first()):
        raise HTTPException(status_code=400, detail="Tiene repuestos o pedidos: desactivalo o unificalo con otro")
    db.delete(p)
    db.commit()


@router.post("/unificar")
def unificar(data: UnificarIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    queda = _prov(db, data.queda_id)
    svc.unificar(db, queda, _prov(db, data.se_va_id))
    db.commit()
    return _out(queda, svc.metricas(db, [queda.id])[queda.id])


@router.post("/distintos", status_code=204)
def distintos(data: DistintosIn, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    _prov(db, data.a_id), _prov(db, data.b_id)
    if data.a_id == data.b_id:
        raise HTTPException(status_code=400, detail="Elegí dos proveedores distintos")
    svc.marcar_distintos(db, data.a_id, data.b_id)
    db.commit()
