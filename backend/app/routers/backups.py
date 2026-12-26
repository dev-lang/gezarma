"""
backups.py — Copias de seguridad de la base y los adjuntos (solo administradores).
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import auth, config, database, models
from ..services import auditoria, backups as svc, segunda_copia

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/backups", tags=["backups"])
ADMIN = auth.check_role([models.UserRole.ADMINISTRADOR])


def _error(e: svc.ErrorBackup) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.get("")
def listar(db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    """Las copias, de la más nueva a la más vieja (`motivo`: "manual" o "automatico"), `fallo`: por
    qué no salió la última automática, y `faltan`: los adjuntos que no entraron en la última copia."""
    return {"backups": svc.listar(), "carpeta": str(config.BACKUP_DIR), "automatico": svc.automatico(),
            **svc.como_salio(db), "segunda": segunda_copia.para_pantalla(db)}


class SegundaIn(BaseModel):
    carpeta: str = ""


@router.put("/segunda")
def elegir_segunda(data: SegundaIn, db: Session = Depends(database.get_db), usuario: models.Usuario = Depends(ADMIN)):
    """La carpeta donde queda también cada copia, en otro disco. Vacía: apagada."""
    try:
        segunda_copia.elegir(db, data.carpeta, usuario)
    except svc.ErrorBackup as e:
        raise _error(e)
    log.info("Segunda copia de seguridad: %s por %s", "carpeta elegida" if data.carpeta.strip() else "apagada", usuario.username)
    return segunda_copia.para_pantalla(db)


@router.post("")
def crear(db: Session = Depends(database.get_db), usuario: models.Usuario = Depends(ADMIN)):
    """Hace una copia ahora. Responde cuando terminó, con los datos de la copia. `segunda`: si llegó
    también a la segunda carpeta, espera unos segundos y si no sigue sola."""
    try:
        copia = svc.crear(svc.MANUAL)
    except svc.ErrorBackup as e:
        raise _error(e)
    svc.anotar(db, copia)
    log.info("Copia de seguridad %s creada por %s", copia["nombre"], usuario.username)
    return {**copia, "segunda": segunda_copia.llevar(db, segunda_copia.ESPERA_AL_CREAR)}


@router.get("/{nombre}/descargar")
def descargar(nombre: str, db: Session = Depends(database.get_db), usuario: models.Usuario = Depends(ADMIN)):
    try:
        archivo = svc.ruta(nombre)
    except svc.ErrorBackup as e:
        raise _error(e)
    log.info("Copia de seguridad %s descargada por %s", nombre, usuario.username)
    auditoria.registrar(db, usuario, "copia_descargada", nombre=nombre)
    db.commit()
    # application/zip: el middleware de gzip no lo vuelve a comprimir
    return FileResponse(archivo, media_type="application/zip", filename=nombre,
                        headers={"Cache-Control": "no-store"})


@router.delete("/{nombre}", status_code=204)
def borrar(nombre: str, db: Session = Depends(database.get_db), usuario: models.Usuario = Depends(ADMIN)):
    auditoria.registrar(db, usuario, "copia_borrada", nombre=nombre)
    db.flush()                                  # si no se puede anotar, no se borra
    try:
        svc.borrar(nombre)
    except svc.ErrorBackup as e:
        raise _error(e)
    db.commit()
    log.info("Copia de seguridad %s borrada por %s", nombre, usuario.username)
    return Response(status_code=204)
