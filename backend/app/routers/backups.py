"""
backups.py — Copias de seguridad de la base y los adjuntos (solo administradores).
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from .. import auth, config, models
from ..services import backups as svc

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/backups", tags=["backups"])
ADMIN = auth.check_role([models.UserRole.ADMINISTRADOR])


def _error(e: svc.ErrorBackup) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.get("")
def listar(_: models.Usuario = Depends(ADMIN)):
    """Las copias, de la más nueva a la más vieja. `motivo`: "manual" o "automatico"."""
    return {"backups": svc.listar(), "carpeta": str(config.BACKUP_DIR), "automatico": svc.automatico()}


@router.post("")
def crear(usuario: models.Usuario = Depends(ADMIN)):
    """Hace una copia ahora. Responde cuando terminó, con los datos de la copia."""
    try:
        copia = svc.crear(svc.MANUAL)
    except svc.ErrorBackup as e:
        raise _error(e)
    log.info("Copia de seguridad %s creada por %s", copia["nombre"], usuario.username)
    return copia


@router.get("/{nombre}/descargar")
def descargar(nombre: str, usuario: models.Usuario = Depends(ADMIN)):
    try:
        archivo = svc.ruta(nombre)
    except svc.ErrorBackup as e:
        raise _error(e)
    log.info("Copia de seguridad %s descargada por %s", nombre, usuario.username)
    # application/zip: el middleware de gzip no lo vuelve a comprimir
    return FileResponse(archivo, media_type="application/zip", filename=nombre,
                        headers={"Cache-Control": "no-store"})


@router.delete("/{nombre}", status_code=204)
def borrar(nombre: str, usuario: models.Usuario = Depends(ADMIN)):
    try:
        svc.borrar(nombre)
    except svc.ErrorBackup as e:
        raise _error(e)
    log.info("Copia de seguridad %s borrada por %s", nombre, usuario.username)
    return Response(status_code=204)
