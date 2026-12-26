"""
bi.py — Conexión para Power BI y Tableau.

- /bi/v1/…: feed OData de solo lectura. Se entra con un token (autenticación
  Básica: usuario cualquiera y el token como contraseña, o "Bearer <token>").
- /bi/tokens, /bi/tablas: administración de tokens (solo administradores).
"""
import base64
import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, database, models
from ..services import auditoria, bi
from ..timeutils import iso_utc, utcnow

router = APIRouter(prefix="/bi", tags=["bi"])
ADMIN = auth.check_role([models.UserRole.ADMINISTRADOR])
PREFIJO = "gzbi_"
CABECERAS = {"OData-Version": "4.0"}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _no_autorizado(mensaje="Falta el token de Power BI / Tableau"):
    return JSONResponse({"error": {"code": "401", "message": mensaje}}, status_code=401,
                        headers={**CABECERAS, "WWW-Authenticate": 'Basic realm="GEZARMA BI", charset="UTF-8"'})


def _token_de(request: Request) -> str | None:
    h = request.headers.get("authorization") or ""
    tipo, _, valor = h.partition(" ")
    if tipo.lower() == "bearer":
        return valor.strip() or None
    if tipo.lower() == "basic":
        try:
            usuario, _, clave = base64.b64decode(valor.strip()).decode("utf-8").partition(":")
        except Exception:
            return None
        return (clave or usuario).strip() or None   # el token va en la contraseña (o, si no, en el usuario)
    return None


def _validar(request: Request, db: Session) -> models.BiToken | None:
    token = _token_de(request)
    if not token or not token.startswith(PREFIJO):
        return None
    t = db.query(models.BiToken).filter_by(hash=_hash(token)).first()
    if t is None or t.revocado_en is not None:
        return None
    ahora = utcnow()
    ip = request.client.host if request.client else None
    if t.ultimo_uso is None or ahora - t.ultimo_uso > timedelta(minutes=1) or t.ultimo_ip != ip:
        t.ultimo_uso, t.ultimo_ip = ahora, ip
        db.commit()
    return t


def _base(request: Request) -> str:
    return str(request.url_for("bi_servicio"))


def _error(e: bi.ErrorOData):
    return JSONResponse({"error": {"code": str(e.status), "message": str(e)}}, status_code=e.status, headers=CABECERAS)


@router.get("/v1", include_in_schema=False)
@router.get("/v1/", name="bi_servicio")
def servicio(request: Request, db: Session = Depends(database.get_db)):
    if _validar(request, db) is None:
        return _no_autorizado()
    return JSONResponse(bi.servicio(_base(request)), headers=CABECERAS)


@router.get("/v1/$metadata")
def metadata(request: Request, db: Session = Depends(database.get_db)):
    t = _validar(request, db)
    if t is None:
        return _no_autorizado()
    return Response(bi.metadata(bi.Contexto(db, t.incluir_clientes)), media_type="application/xml", headers=CABECERAS)


@router.get("/v1/{tabla}")
def tabla(tabla: str, request: Request, db: Session = Depends(database.get_db)):
    t = _validar(request, db)
    if t is None:
        return _no_autorizado()
    try:
        datos = bi.leer(bi.Contexto(db, t.incluir_clientes), tabla, dict(request.query_params), _base(request))
    except bi.ErrorOData as e:
        return _error(e)
    return JSONResponse(datos, headers=CABECERAS, media_type="application/json;odata.metadata=minimal")


# ── Administración de tokens ─────────────────────────────────────────────────
class TokenIn(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=80)
    incluir_clientes: bool = False


def _out(t: models.BiToken) -> dict:
    return {"id": t.id, "nombre": t.nombre, "muestra": f"{t.prefijo}…{t.sufijo}", "incluir_clientes": t.incluir_clientes,
            "creado_por": t.creador.nombre if t.creador else None,
            "fecha_creacion": iso_utc(t.fecha_creacion) if t.fecha_creacion else None,
            "ultimo_uso": iso_utc(t.ultimo_uso) if t.ultimo_uso else None, "ultimo_ip": t.ultimo_ip,
            "revocado_en": iso_utc(t.revocado_en) if t.revocado_en else None}


def _anotar(db: Session, quien: models.Usuario, accion: str, t: models.BiToken) -> None:
    auditoria.registrar(db, quien, accion, id=t.id, nombre=t.nombre, con_clientes=t.incluir_clientes)


@router.get("/tokens")
def tokens(db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    lista = db.query(models.BiToken).order_by(models.BiToken.revocado_en.isnot(None), models.BiToken.id.desc()).all()
    return [_out(t) for t in lista]


@router.post("/tokens", status_code=201)
def crear_token(data: TokenIn, db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    nombre = " ".join(data.nombre.split())
    if not nombre:
        raise HTTPException(status_code=400, detail="Poné un nombre para reconocer el token")
    token = PREFIJO + secrets.token_urlsafe(24).replace("-", "x").replace("_", "y")
    t = models.BiToken(nombre=nombre, hash=_hash(token), prefijo=token[:8], sufijo=token[-2:],
                       incluir_clientes=data.incluir_clientes, creado_por=u.id)
    db.add(t)
    db.flush()
    _anotar(db, u, "bi_token_creado", t)
    db.commit()
    return {**_out(t), "token": token}


@router.delete("/tokens/{tid}", status_code=204)
def revocar(tid: int, db: Session = Depends(database.get_db), u: models.Usuario = Depends(ADMIN)):
    t = db.get(models.BiToken, tid)
    if t is None:
        raise HTTPException(status_code=404, detail="Token no encontrado")
    if t.revocado_en is None:
        t.revocado_en = utcnow()
        _anotar(db, u, "bi_token_revocado", t)
        db.commit()


@router.get("/tablas")
def tablas(request: Request, db: Session = Depends(database.get_db), _: models.Usuario = Depends(ADMIN)):
    from .. import ajustes
    cuentas = bi.contar(db)
    return {"url": ajustes.public_url(db, request) + "/bi/v1/",
            "tablas": [{"nombre": t.nombre, "grupo": t.grupo, "descripcion": t.descripcion,
                        "filas": cuentas.get(t.nombre, 0)} for t in bi.TABLAS]}
