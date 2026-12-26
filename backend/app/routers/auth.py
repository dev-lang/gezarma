import threading
import time

from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import Optional
from .. import ajustes, database, models, schemas, idiomas, auth as auth_module
from ..services import auditoria, ingresos

router = APIRouter(tags=["auth"])

# ── Helpers ────────────────────────────────────────────────────────────────────

def email_en_uso(db: Session, email: str, excepto_id: int = None) -> bool:
    """Sin distinguir mayúsculas (USER@x.com y user@x.com son el mismo email)."""
    from sqlalchemy import func
    if not email:
        return False
    q = db.query(models.Usuario).filter(func.lower(models.Usuario.email) == email.strip().lower())
    if excepto_id is not None:
        q = q.filter(models.Usuario.id != excepto_id)
    return q.first() is not None


# Altas públicas por IP (en memoria, por proceso): frena la creación masiva de cuentas
_REGISTROS_MAX, _REGISTROS_VENTANA = 10, 3600
_REGISTROS_LIMPIEZA = 60   # cada cuántos segundos se sacan, como mucho, las IPs ya vencidas
_registros = {}
_proxima_limpieza = 0.0
_registros_lock = threading.Lock()


def _limpiar_registros(ahora: float) -> None:
    """Saca las IPs cuya última alta ya venció. Se llama con el lock tomado."""
    global _proxima_limpieza
    if ahora < _proxima_limpieza:
        return
    _proxima_limpieza = ahora + _REGISTROS_LIMPIEZA
    for ip in [ip for ip, altas in _registros.items() if ahora - altas[-1] >= _REGISTROS_VENTANA]:
        del _registros[ip]


def _check_registro(ip: str):
    with _registros_lock:
        ahora = time.monotonic()
        _limpiar_registros(ahora)
        recientes = [t for t in _registros.get(ip, []) if ahora - t < _REGISTROS_VENTANA]
        if len(recientes) >= _REGISTROS_MAX:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                detail="Demasiadas cuentas creadas desde esta conexión. Probá más tarde.")
        recientes.append(ahora)
        _registros[ip] = recientes


def reiniciar_limites() -> None:   # para tests
    global _proxima_limpieza
    with _registros_lock:
        _registros.clear()
        _proxima_limpieza = 0.0


# ── Login ──────────────────────────────────────────────────────────────────────

@router.post("/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(database.get_db)
):
    ip = request.client.host if request.client else "unknown"

    ingresos.revisar_proxy(request)
    clave = ingresos.clave_de(db, form_data.username)
    ingresos.controlar(db, ip, clave)          # antes de mirar la clave

    user = db.query(models.Usuario).filter(models.Usuario.username == form_data.username).first()
    if not ingresos.clave_correcta(user, form_data.password):
        ingresos.anotar(db, ip, clave, exitoso=False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos",
        )
    if not user.activo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cuenta deshabilitada. Contactá al administrador.",
        )

    if user.username == "admin" and ajustes.get(db, "admin_clave_generada"):
        ajustes.set(db, "admin_clave_generada", False)      # ya entró: al reiniciar no se genera otra
    ingresos.anotar(db, ip, clave, exitoso=True)

    token = auth_module.token_para(user)
    return {
        "access_token": token,
        "token_type":   "bearer",
        "role":         user.rol,
        "username":     user.username,
        "nombre":       user.nombre,
        "user_id":      user.id,
        "must_change_password": user.must_change_password,
        "idioma":       user.idioma,
    }

@router.post("/register", response_model=schemas.User)
def register(
    user_data: schemas.UserCreate,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.Usuario] = Depends(auth_module.get_current_user_optional),
):
    """Public self-registration always creates a 'cliente'.
    Only a logged-in administrator (admin panel → Nuevo usuario) may set another role."""
    if current_user is not None and current_user.rol == models.UserRole.ADMINISTRADOR:
        valid_roles = {r.value for r in models.UserRole}
        if user_data.rol not in valid_roles:
            raise HTTPException(status_code=400, detail=f"Rol inválido: {sorted(valid_roles)}")
        rol = user_data.rol
    else:
        rol = models.UserRole.CLIENTE.value
    valid_tipos = {t.value for t in models.UserType}
    if user_data.tipo_cliente not in valid_tipos:
        raise HTTPException(status_code=400, detail=f"Tipo de cliente inválido: {sorted(valid_tipos)}")

    es_admin = current_user is not None and current_user.rol == models.UserRole.ADMINISTRADOR
    if not es_admin:
        if not ajustes.get(db, "registro_publico"):
            raise HTTPException(status_code=403, detail="El registro de clientes está desactivado: pedile al taller que te cree la cuenta.")
        _check_registro(request.client.host if request.client else "desconocida")
    user_data.email = (user_data.email or "").strip().lower()
    if db.query(models.Usuario).filter_by(username=user_data.username).first():
        raise HTTPException(status_code=400, detail="El nombre de usuario ya está en uso")
    if email_en_uso(db, user_data.email):
        raise HTTPException(status_code=400, detail="El email ya está registrado")
    new_user = models.Usuario(
        username=user_data.username,
        password_hash=auth_module.get_password_hash(user_data.password),
        nombre=user_data.nombre,
        email=user_data.email,
        rol=rol,
        tipo_cliente=user_data.tipo_cliente,
        idioma=idiomas.normalizar(user_data.idioma),
        must_change_password=bool(es_admin and user_data.cambiar_clave),
    )
    db.add(new_user)
    if es_admin:                    # el que se registra solo no cambia nada de nadie
        db.flush()
        auditoria.cuenta(db, current_user, "usuario_alta", new_user, despues=rol)
    db.commit()
    db.refresh(new_user)
    return new_user
