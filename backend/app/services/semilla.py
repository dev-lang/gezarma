"""
semilla.py — Lo que trae una instalación nueva: el usuario admin, productos y
repuestos de ejemplo, etiquetas, estados y plantillas.

Los datos están en datos/semilla.json; acá solo está cómo se cargan. Corre en
cada arranque y no duplica nada: etiquetas, estados y plantillas de presupuesto
se crean si falta su nombre; productos y repuestos, solo con la tabla vacía.
(Las plantillas de diagnóstico están en rubros.py: el setup las cambia según el
rubro. Los datos de ejemplo que se pueden borrar son otros: datos_demo/.)
"""
import json
from pathlib import Path

from sqlalchemy.orm import Session

from .. import ajustes, auth, config, models
from .rubros import SEMILLA_PLANTILLAS

ARCHIVO = Path(__file__).resolve().parent.parent / "datos" / "semilla.json"


def sembrar(db: Session) -> None:
    """Crea lo que falte de los datos de fábrica. La sesión la cierra quien llama."""
    config.warn_insecure_defaults()
    datos = json.loads(ARCHIVO.read_text(encoding="utf-8"))

    _admin(db)
    _si_esta_vacia(db, models.Producto, datos["productos"])
    _si_esta_vacia(db, models.Repuesto, datos["repuestos"])
    _los_que_faltan(db, models.Tag, "nombre", datos["etiquetas"])
    _plantillas_diagnostico(db)
    _los_que_faltan(db, models.TicketStatusConfig, "valor", datos["estados"], activo=True)
    db.commit()

    _los_que_faltan(db, models.PlantillaPresupuesto, "nombre", datos["plantillas_presupuesto"], activo=True)
    db.commit()


def _admin(db: Session) -> None:
    if db.query(models.Usuario).filter_by(username="admin").first():
        return
    db.add(models.Usuario(
        username="admin",
        password_hash=auth.get_password_hash(config.ADMIN_PASSWORD),
        nombre="Administrador GEZARMA",
        email=config.ADMIN_EMAIL,
        rol=models.UserRole.ADMINISTRADOR,
        tipo_cliente=models.UserType.EMPRESA,
        # Con la clave por defecto del repo, se obliga a cambiarla en el primer login
        must_change_password=config.USING_DEFAULT_ADMIN_PASSWORD,
    ))


def _si_esta_vacia(db: Session, modelo, filas: list) -> None:
    if not db.query(modelo).first():
        db.add_all(modelo(**fila) for fila in filas)


def _los_que_faltan(db: Session, modelo, clave: str, filas: list, **fijos) -> None:
    for fila in filas:
        if not db.query(modelo).filter_by(**{clave: fila[clave]}).first():
            db.add(modelo(**fila, **fijos))


def _plantillas_diagnostico(db: Session) -> None:
    """Las de Computación; el setup las cambia por las del rubro elegido.
    Solo en una base nueva: si el taller las borró, no vuelven."""
    nueva = not db.query(models.Ticket.id).first() and not db.query(models.DiagnosticaPlantilla.id).first() \
        and not ajustes.get(db, "setup_rubros")
    if nueva:
        db.add_all(models.DiagnosticaPlantilla(nombre=nombre, texto=texto, orden=orden)
                   for orden, (nombre, texto) in enumerate(SEMILLA_PLANTILLAS))
