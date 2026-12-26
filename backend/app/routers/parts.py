from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import List, Optional

from pydantic import BaseModel, Field
from .. import database, models, schemas, auth
from ..services import auditoria, catalogo, stock_service, ubicaciones

router = APIRouter(prefix="/parts", tags=["parts"])

@router.get("/", response_model=List[schemas.SparePart])
def list_parts(
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([
        models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO
    ]))
):
    from sqlalchemy.orm import joinedload
    return db.query(models.Repuesto).options(joinedload(models.Repuesto.ubicacion)).all()


class UbicacionLote(BaseModel):
    ids: List[int] = Field(..., min_length=1, max_length=1000)
    ubicacion_id: Optional[int] = None


@router.post("/ubicacion")
def mover_lote(
    data: UbicacionLote,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR, models.UserRole.TECNICO])),
):
    """Guarda varios repuestos en una ubicación (o los deja sin ubicación)."""
    n = ubicaciones.mover_repuestos(db, data.ids, data.ubicacion_id, current_user, motivo="lote")
    db.commit()
    return {"movidos": n}

def _proveedor_elegido(db: Session, datos: dict) -> None:
    """Proveedor elegido de la lista → su nombre; si no se eligió, se usa (o crea) el del nombre escrito."""
    pid = datos.pop("proveedor_id", None)
    if pid:
        prov = db.get(models.Proveedor, pid)
        if prov is None:
            raise HTTPException(status_code=400, detail="Proveedor inexistente")
        datos["proveedor_id"], datos["proveedor"] = prov.id, prov.nombre


@router.post("/", response_model=schemas.SparePart, status_code=status.HTTP_201_CREATED)
def create_part(
    part: schemas.SparePartCreate,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR]))
):
    existing = db.query(models.Repuesto).filter(models.Repuesto.codigo == part.codigo).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Ya existe un repuesto con el código '{part.codigo}'")
    datos = part.model_dump()
    ubic = datos.pop("ubicacion_id", None)
    _proveedor_elegido(db, datos)
    datos["categoria"] = catalogo.categoria(db, models.Repuesto, datos.get("categoria"))
    db_part = models.Repuesto(**datos)
    db.add(db_part)
    db.flush()
    if ubic:
        ubicaciones.mover_repuestos(db, [db_part.id], ubic, current_user, motivo="alta")
    db.commit()
    db.refresh(db_part)
    return db_part

class Precio(BaseModel):
    precio: float = Field(..., ge=0)


@router.put("/{part_id}/precio", response_model=schemas.SparePart)
def corregir_precio(
    part_id: int,
    data: Precio,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR]))
):
    """Solo el precio de compra: lo usa el aviso que sale al anular una recepción."""
    rep = db.get(models.Repuesto, part_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Repuesto no encontrado")
    antes, rep.precio = rep.precio, round(data.precio, 2)
    auditoria.precio(db, current_user, rep, antes)
    db.commit()
    db.refresh(rep)
    return rep


@router.put("/{part_id}", response_model=schemas.SparePart)
def update_part(
    part_id: int,
    part: schemas.SparePartEdit,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR]))
):
    db_part = db.query(models.Repuesto).filter(models.Repuesto.id == part_id).first()
    if not db_part:
        raise HTTPException(status_code=404, detail="Repuesto no encontrado")
    database.bloquear(db, db_part)
    if "stock" in part.model_fields_set and part.stock_visto is not None and part.stock_visto != db_part.stock:
        raise HTTPException(status_code=409, detail=f"El stock cambió mientras editabas: ahora hay {db_part.stock}")

    if part.codigo != db_part.codigo:
        existing = db.query(models.Repuesto).filter(
            models.Repuesto.codigo == part.codigo,
            models.Repuesto.id != part_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Ya existe un repuesto con el código '{part.codigo}'")

    if part.stock_minimo < 0:
        raise HTTPException(status_code=400, detail="El stock mínimo no puede ser negativo")
    stock_anterior, precio_anterior = db_part.stock, db_part.precio
    datos = part.model_dump(exclude={"stock_visto", "motivo_stock"})
    ubic = datos.pop("ubicacion_id", None)
    _proveedor_elegido(db, datos)
    if "ubicacion_id" in part.model_fields_set:      # si no viene en el pedido, la ubicación no se toca
        ubicaciones.mover_repuestos(db, [db_part.id], ubic, current_user)
    nuevo_stock = datos.pop("stock", None)
    if "precio" not in part.model_fields_set:
        datos.pop("precio")
    if "stock" not in part.model_fields_set:         # ídem el stock: quien edita el precio no lo pisa
        nuevo_stock = None
    if datos.get("categoria"):
        datos["categoria"] = catalogo.categoria(db, models.Repuesto, datos["categoria"], db_part)
    for key, value in datos.items():
        setattr(db_part, key, value)
    auditoria.precio(db, current_user, db_part, precio_anterior)
    # Un cambio de stock a mano queda como movimiento de ajuste (si no, el
    # historial no cierra con el stock real)
    if nuevo_stock is not None and nuevo_stock != stock_anterior:
        anterior, nuevo = stock_service.ajustar(db, db_part, nuevo_stock - stock_anterior)
        motivo = part.motivo_stock.strip()
        db.add(models.StockMovimiento(repuesto_id=db_part.id, usuario_id=current_user.id, tipo="ajuste",
                                      cantidad=nuevo - anterior, stock_anterior=anterior, stock_nuevo=nuevo,
                                      nota=f"Ajuste manual de stock por {current_user.nombre}" + (f" · {motivo}" if motivo else "")))
    stock_service.revisar_minimo(db, db_part, stock_anterior)

    db.commit()
    db.refresh(db_part)
    return db_part

@router.delete("/{part_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_part(
    part_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR]))
):
    db_part = db.query(models.Repuesto).filter(models.Repuesto.id == part_id).first()
    if not db_part:
        raise HTTPException(status_code=404, detail="Repuesto no encontrado")

    in_use = db.query(models.TicketRepuesto).filter(models.TicketRepuesto.repuesto_id == part_id).first()
    if in_use:
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar: el repuesto está asociado a uno o más tickets"
        )

    auditoria.repuesto(db, current_user, "repuesto_borrado", db_part, descripcion=db_part.nombre)
    db.delete(db_part)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="El repuesto tiene movimientos de stock, presupuestos o pedidos: "
                                                    "no se puede eliminar (podés dejarlo con stock 0).")
    return None
