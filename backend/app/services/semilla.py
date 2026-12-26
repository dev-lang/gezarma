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
from . import ventana
from .rubros import SEMILLA_PLANTILLAS

ARCHIVO = Path(__file__).resolve().parent.parent / "datos" / "semilla.json"


def sembrar(db: Session) -> bool:
    """Crea lo que falte de los datos de fábrica, todo junto: si se corta a la mitad, la base
    sigue siendo nueva para el próximo arranque. La sesión la cierra quien llama. Devuelve si
    la base era nueva."""
    config.warn_insecure_defaults()
    datos = json.loads(ARCHIVO.read_text(encoding="utf-8"))

    nueva = not db.query(models.Usuario.id).first()      # antes de crear al admin
    clave = _admin(db)
    _si_esta_vacia(db, models.Producto, datos["productos"])
    _si_esta_vacia(db, models.Repuesto, datos["repuestos"])
    if nueva:
        db.add_all(models.Tag(**fila) for fila in datos["etiquetas"])
        db.add_all(models.PlantillaPresupuesto(**fila, activo=True) for fila in datos["plantillas_presupuesto"])
        # Las cuentas las crea el taller hasta que decida otra cosa. El valor por defecto del ajuste
        # sigue siendo que sí: una base en uso que nunca lo tocó no cambia.
        ajustes.set(db, "registro_publico", False)
    _plantillas_diagnostico(db)
    _estados(db, datos["estados"])
    db.commit()
    if nueva or clave:
        url = db.get_bind().url
        donde = Path(url.database).resolve() if url.database else url
        ventana.primer_ingreso(clave, str(donde) if nueva else None)
    return nueva


def _admin(db: Session) -> str | None:
    """Crea al admin con ADMIN_PASSWORD o, si no está definida, con una clave temporal al azar, que
    devuelve para mostrarla. Mientras nadie haya entrado con ella, cada arranque pone otra: la
    ventana donde salió la anterior se pudo cerrar."""
    admin = db.query(models.Usuario).filter_by(username="admin").first()
    if admin and not ajustes.get(db, "admin_clave_generada"):
        return None
    if not admin:
        admin = models.Usuario(username="admin", nombre="Administrador GEZARMA", email=config.ADMIN_EMAIL,
                               rol=models.UserRole.ADMINISTRADOR, tipo_cliente=models.UserType.EMPRESA)
        db.add(admin)
    elegida = config.ADMIN_PASSWORD
    ajustes.set(db, "admin_clave_generada", not elegida)
    if not elegida:
        return auth.clave_temporal(admin)
    admin.password_hash = auth.get_password_hash(elegida)
    admin.must_change_password = elegida == config.CLAVE_PUBLICADA
    return None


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
