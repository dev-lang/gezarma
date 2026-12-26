"""
auditoria.py — GET /auditoria: el registro (services/auditoria.py). Solo administradores y solo lectura.
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import auth, database, models
from ..services import auditoria

router = APIRouter(tags=["auditoria"])


@router.get("/auditoria")
def listar(usuario_id: Optional[int] = None, tema: Optional[str] = Query(None, pattern=f"^({'|'.join(auditoria.TEMAS)})$"),
           dias: int = Query(30, ge=0, le=auditoria.DIAS_GUARDADOS), antes_de: Optional[int] = None,
           db: Session = Depends(database.get_db), _: models.Usuario = Depends(auth.check_role([models.UserRole.ADMINISTRADOR]))):
    return auditoria.listar(db, usuario_id, tema, dias, antes_de)
