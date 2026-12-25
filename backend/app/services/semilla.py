"""
semilla.py — Lo que trae una instalación nueva: el usuario admin, productos y
repuestos de ejemplo, etiquetas, estados y plantillas.

Los datos están en datos/semilla.json; acá solo está cómo se cargan. Corre en
cada arranque y no trae de vuelta lo que el taller borró: etiquetas y plantillas de
presupuesto se crean solo en una base nueva (sin ningún usuario); productos y
repuestos, solo con la tabla vacía. Los estados del sistema, si falta alguno.
Si algún día se suma una etiqueta de fábrica, va por migración.
(Las plantillas de diagnóstico están en rubros.py: el setup las cambia según el
rubro. Los datos de ejemplo que se pueden borrar son otros: datos_demo/.)
"""
import json
from pathlib import Path

from sqlalchemy.orm import Session

from .. import ajustes, auth, config, models
from .rubros import SEMILLA_PLANTILLAS

ARCHIVO = Path(__file__).resolve().parent.parent / "datos" / "semilla.json"


def sembrar(db: Session) -> bool:
    """Crea lo que falte de los datos de fábrica, todo junto: si se corta a la mitad, la base
    sigue siendo nueva para el próximo arranque. La sesión la cierra quien llama. Devuelve si
    la base era nueva."""
    config.warn_insecure_defaults()
    datos = json.loads(ARCHIVO.read_text(encoding="utf-8"))

    nueva = not db.query(models.Usuario.id).first()      # antes de crear al admin
    _admin(db)
    _si_esta_vacia(db, models.Producto, datos["productos"])
    _si_esta_vacia(db, models.Repuesto, datos["repuestos"])
    if nueva:
        db.add_all(models.Tag(**fila) for fila in datos["etiquetas"])
        db.add_all(models.PlantillaPresupuesto(**fila, activo=True) for fila in datos["plantillas_presupuesto"])
    _plantillas_diagnostico(db)
    _estados(db, datos["estados"])
    db.commit()
    return nueva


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


def _estados(db: Session, filas: list) -> None:
    hay = {v for v, in db.query(models.TicketStatusConfig.valor)}
    db.add_all(models.TicketStatusConfig(**fila, activo=True) for fila in filas if fila["valor"] not in hay)


def _plantillas_diagnostico(db: Session) -> None:
    """Las de Computación; el setup las cambia por las del rubro elegido.
    Solo en una base nueva: si el taller las borró, no vuelven."""
    nueva = not db.query(models.Ticket.id).first() and not db.query(models.DiagnosticaPlantilla.id).first() \
        and not ajustes.get(db, "setup_rubros")
    if nueva:
        db.add_all(models.DiagnosticaPlantilla(nombre=nombre, texto=texto, orden=orden)
                   for orden, (nombre, texto) in enumerate(SEMILLA_PLANTILLAS))
