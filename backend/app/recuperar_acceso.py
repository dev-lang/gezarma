"""
recuperar_acceso.py — Volver a entrar cuando se perdió la clave.

    python -m backend.app.recuperar_acceso

Con la app cerrada. Pide un usuario del personal y muestra una clave temporal en la
ventana: no queda escrita en ningún lado y hay que cambiarla al entrar. Quien puede
correr esto ya tiene la base en la mano, así que no abre nada nuevo.
"""
import sys

from . import ajustes, auth, database, models
from .database import SessionLocal
from .services import backups, candado


class NoSePuede(Exception):
    pass


def _al_dia() -> bool:
    from alembic.migration import MigrationContext
    with database.engine.connect() as c:
        return MigrationContext.configure(c).get_current_revision() == database.ultima_version()


def recuperar(db, username: str) -> str:
    """Le pone una clave temporal y la devuelve."""
    u = db.query(models.Usuario).filter_by(username=username).first()
    if not u:
        raise NoSePuede(f"No hay ningún usuario «{username}» (las mayúsculas cuentan).")
    if u.rol == models.UserRole.CLIENTE:
        raise NoSePuede(f"«{username}» es un cliente. Su clave se cambia desde Administración → Usuarios.")
    if not u.activo:
        raise NoSePuede(f"La cuenta «{username}» está deshabilitada y así queda. Entrá con otro administrador para habilitarla.")
    clave = auth.clave_temporal(u)
    if username == "admin":
        ajustes.set(db, "admin_clave_generada", False)      # si no, al abrir se generaría otra
    db.query(models.LoginAttempt).filter_by(username=username, exitoso=False).delete()
    db.add(models.Auditoria(accion="RECUPERAR_ACCESO", ip_address="",
                            detalle=f"Clave temporal para «{username}» generada desde la PC del servidor"))
    db.commit()
    return clave


def main(preguntar=input) -> int:
    for salida in (sys.stdout, sys.stderr):
        if hasattr(salida, "reconfigure"):
            salida.reconfigure(errors="replace")
    base = database.engine.url.database if backups.es_sqlite() else None
    try:
        if base:
            if not backups._base().exists():
                raise NoSePuede(f"No hay ninguna base en {backups._base()}.")
            candado.tomar(base)
    except (candado.EnUso, NoSePuede) as e:
        print("GEZARMA está abierto. Cerralo (Ctrl+C en su ventana) y probá de nuevo."
              if isinstance(e, candado.EnUso) else e)
        return 1
    try:
        if base:
            candado.revisar_restauracion(base)
        if not _al_dia():
            raise NoSePuede("La base es de otra versión de GEZARMA. Abrí GEZARMA una vez, cerralo y probá de nuevo.")
        with SessionLocal() as db:
            personal = db.query(models.Usuario).filter(models.Usuario.rol != models.UserRole.CLIENTE,
                                                       models.Usuario.activo).order_by(models.Usuario.username)
            print("Personal: " + ", ".join(f"{u.username} ({u.rol})" for u in personal))
            username = preguntar("\n¿De qué usuario se perdió la clave? (solo Enter para salir): ").strip()
            if not username:
                print("No se cambió nada.")
                return 1
            clave = recuperar(db, username)
    except (NoSePuede, RuntimeError) as e:
        print(e)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nNo se cambió nada.")
        return 1
    finally:
        if base:
            candado.soltar(base)
    print(f"\nUsuario: {username}\nClave temporal: {clave}\n\n"
          "Abrí GEZARMA y entrá con esa clave: te pide poner una nueva. No quedó guardada en ningún lado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
