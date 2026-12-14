"""
vistas.py — Vistas guardadas de la lista de tickets (pestañas).

Una vista guarda los filtros (services/filtros.py) y el orden de la lista con un
nombre. Son personales, o del taller (compartidas: las crea, cambia y borra un
administrador; las ven todos). Cada usuario elige una que se abre al entrar.

  GET    /vistas                   mis vistas + las del taller, y cuál es la predeterminada
  POST   /vistas                   crear
  PUT    /vistas/{id}              cambiar nombre, filtros, orden o si es compartida
  DELETE /vistas/{id}
  PUT    /vistas/predeterminada    {"id": n | null}
"""
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from .. import auth, database, models
from ..services import filtros

router = APIRouter(prefix="/vistas", tags=["vistas"])
TALLER = auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])
ORDEN = re.compile(r"^(fecha|rma|producto|cliente|tecnico|estado|prioridad|dias)_(asc|desc)$")
MAX_POR_USUARIO = 30


class VistaIn(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=60)
    filtros: dict = Field(default_factory=dict)
    orden: str = "fecha_desc"
    compartida: bool = False
    predeterminada: bool = False


class VistaEdit(BaseModel):
    nombre: Optional[str] = Field(None, min_length=1, max_length=60)
    filtros: Optional[dict] = None
    orden: Optional[str] = None
    compartida: Optional[bool] = None


class Predeterminada(BaseModel):
    id: Optional[int] = None


def _es_admin(u: models.Usuario) -> bool:
    return u.rol == models.UserRole.ADMINISTRADOR


def _puede_editar(v: models.VistaGuardada, u: models.Usuario) -> bool:
    return _es_admin(u) if v.compartida else v.usuario_id == u.id


def _out(v: models.VistaGuardada, u: models.Usuario) -> dict:
    return {"id": v.id, "nombre": v.nombre, "filtros": v.filtros or {}, "orden": v.orden, "compartida": v.compartida,
            "propia": v.usuario_id == u.id, "autor": v.autor.nombre if v.autor else None,
            "puede_editar": _puede_editar(v, u)}


def _visibles(db: Session, u: models.Usuario):
    V = models.VistaGuardada
    return (db.query(V).options(joinedload(V.autor)).filter(or_(V.usuario_id == u.id, V.compartida.is_(True)))
            .order_by(V.compartida.desc(), V.posicion, V.id))


def _vista(db: Session, u: models.Usuario, vid: int) -> models.VistaGuardada:
    v = _visibles(db, u).filter(models.VistaGuardada.id == vid).first()
    if not v:
        raise HTTPException(404, "Vista no encontrada")
    return v


def _orden(o: str) -> str:
    if not ORDEN.match(o or ""):
        raise HTTPException(400, "Orden inválido.")
    return o


def _nombre(n: str) -> str:
    n = " ".join(n.split())
    if not n:
        raise HTTPException(400, "Poné un nombre a la vista.")
    return n


@router.get("")
def listar(db: Session = Depends(database.get_db), u: models.Usuario = Depends(TALLER)):
    vistas = _visibles(db, u).all()
    defecto = u.vista_defecto_id if any(v.id == u.vista_defecto_id for v in vistas) else None
    return {"vistas": [_out(v, u) for v in vistas], "predeterminada": defecto, "puede_compartir": _es_admin(u)}


@router.post("", status_code=201)
def crear(data: VistaIn, db: Session = Depends(database.get_db), u: models.Usuario = Depends(TALLER)):
    V = models.VistaGuardada
    if data.compartida and not _es_admin(u):
        raise HTTPException(403, "Solo un administrador puede compartir vistas con el taller.")
    if db.query(V).filter(V.usuario_id == u.id).count() >= MAX_POR_USUARIO:
        raise HTTPException(400, f"Llegaste al máximo de {MAX_POR_USUARIO} vistas: borrá alguna que no uses.")
    ultima = db.query(V.posicion).filter(V.usuario_id == u.id).order_by(V.posicion.desc()).first()
    v = V(usuario_id=u.id, nombre=_nombre(data.nombre), filtros=filtros.normalizar(data.filtros),
          orden=_orden(data.orden), compartida=data.compartida, posicion=(ultima[0] + 1) if ultima else 0)
    db.add(v)
    db.flush()
    if data.predeterminada:
        u.vista_defecto_id = v.id
    db.commit()
    db.refresh(v)
    return _out(v, u)


@router.put("/predeterminada")
def predeterminada(data: Predeterminada, db: Session = Depends(database.get_db), u: models.Usuario = Depends(TALLER)):
    if data.id is not None:
        _vista(db, u, data.id)
    u.vista_defecto_id = data.id
    db.commit()
    return {"predeterminada": data.id}


@router.put("/{vid}")
def editar(vid: int, data: VistaEdit, db: Session = Depends(database.get_db), u: models.Usuario = Depends(TALLER)):
    v = _vista(db, u, vid)
    if not _puede_editar(v, u):
        raise HTTPException(403, "Solo un administrador puede cambiar las vistas del taller.")
    if data.compartida is not None and data.compartida != v.compartida and not _es_admin(u):
        raise HTTPException(403, "Solo un administrador puede compartir vistas con el taller.")
    if data.nombre is not None:
        v.nombre = _nombre(data.nombre)
    if data.filtros is not None:
        v.filtros = filtros.normalizar(data.filtros)
    if data.orden is not None:
        v.orden = _orden(data.orden)
    if data.compartida is not None:
        v.compartida = data.compartida
    db.commit()
    db.refresh(v)
    return _out(v, u)


@router.delete("/{vid}", status_code=204)
def borrar(vid: int, db: Session = Depends(database.get_db), u: models.Usuario = Depends(TALLER)):
    v = _vista(db, u, vid)
    if not _puede_editar(v, u):
        raise HTTPException(403, "Solo un administrador puede borrar las vistas del taller.")
    db.query(models.Usuario).filter(models.Usuario.vista_defecto_id == v.id).update({"vista_defecto_id": None})
    db.delete(v)
    db.commit()
    return Response(status_code=204)
