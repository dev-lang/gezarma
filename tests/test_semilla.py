"""Datos de fábrica (services/semilla.py + datos/semilla.json), en una base aparte.

FOTO se sacó de una base nueva creada con el código anterior (los datos estaban
escritos en main.py): una instalación nueva tiene que quedar igual. Si se cambia
a propósito un dato de fábrica, se cambia también acá.
"""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app import ajustes, auth, config, models
from backend.app.database import run_migrations
from backend.app.services import semilla
from backend.app.services.rubros import SEMILLA_PLANTILLAS

# tabla: (columnas, filas en orden de id)
FOTO = {
    "productos": ("id, marca, modelo, categoria, periodo_garantia_meses, numero_parte, demo", [
        (1, "ASUS", "X515 Laptop", "Notebooks", 12, None, 0),
        (2, "Logitech", "G502 Hero", "Periféricos", 24, None, 0),
        (3, "Samsung", "Odyssey G5", "Monitores", 36, None, 0),
    ]),
    "repuestos": ("id, nombre, codigo, stock, proveedor, proveedor_id, precio, categoria, stock_minimo, ubicacion_id, demo", [
        (1, "Pantalla LED 15.6", "LCD-156-01", 5, "ImportGZ", 1, 120.0, "General", 0, None, 0),
        (2, "Batería ASUS X515", "BAT-AS-515", 10, "ASUS Latam", 2, 45.0, "General", 0, None, 0),
    ]),
    "proveedores": ("id, nombre, clave, activo, demo", [
        (1, "ImportGZ", "importgz", 1, 0),
        (2, "ASUS Latam", "asuslatam", 1, 0),
    ]),
    "tags": ("id, nombre, color", [
        (1, "Garantía", "#3b82f6"),
        (2, "DOA", "#ef4444"),
        (3, "Falla Intermitente", "#f59e0b"),
        (4, "Daño Físico", "#8b5cf6"),
        (5, "Error Firmware", "#06b6d4"),
        (6, "Líquido", "#0ea5e9"),
        (7, "Sin falla", "#22c55e"),
    ]),
    "ticket_status_config": ("id, valor, etiqueta, color, orden, es_final, activo", [
        (1, "Nuevo", "Nuevo", "#3b82f6", 0, 0, 1),
        (2, "En revisión", "En revisión", "#f59e0b", 1, 0, 1),
        (3, "Aprobado para RMA", "Aprobado para RMA", "#10b981", 2, 0, 1),
        (4, "Equipo recibido", "Equipo recibido", "#6366f1", 3, 0, 1),
        (5, "En diagnóstico", "En diagnóstico", "#06b6d4", 4, 0, 1),
        (6, "En reparación", "En reparación", "#8b5cf6", 5, 0, 1),
        (7, "Esperando repuestos", "Esperando repuestos", "#f97316", 6, 0, 1),
        (8, "En servicio técnico oficial", "En servicio técnico oficial", "#d946ef", 6, 0, 1),
        (9, "Reparado", "Reparado", "#14b8a6", 7, 0, 1),
        (10, "Enviado al cliente", "Enviado al cliente", "#0ea5e9", 8, 0, 1),
        (11, "Cerrado", "Cerrado", "#6b7280", 9, 1, 1),
        (12, "Cancelado", "Cancelado", "#ef4444", 10, 1, 1),
    ]),
    "plantillas_presupuesto": ("id, nombre, descripcion, costo_interno, precio_cliente, categoria, orden, activo, producto_id", [
        (1, "Diagnóstico", "Diagnóstico técnico del equipo", 15.0, 30.0, "Servicio", 0, 1, None),
        (2, "Limpieza general", "Limpieza interna y externa del equipo", 10.0, 25.0, "Servicio", 1, 1, None),
        (3, "Cambio de pantalla", "Reemplazo de módulo LCD/pantalla", 80.0, 150.0, "Repuesto", 2, 1, None),
        (4, "Cambio de batería", "Reemplazo de batería", 30.0, 70.0, "Repuesto", 3, 1, None),
        (5, "Mano de obra", "Mano de obra por hora técnica", 20.0, 50.0, "Servicio", 4, 1, None),
        (6, "Cambio de teclado", "Reemplazo de teclado", 25.0, 60.0, "Repuesto", 5, 1, None),
        (7, "Reinstalación SO", "Reinstalación de sistema operativo", 5.0, 40.0, "Servicio", 6, 1, None),
    ]),
}


@pytest.fixture
def sesion(tmp_path):
    """Una base nueva, sin sembrar, separada de la de los demás tests."""
    eng = create_engine(f"sqlite:///{tmp_path / 'semilla.db'}")
    run_migrations(eng)
    ajustes.invalidar_cache()      # la caché de ajustes es una sola para todas las bases
    with sessionmaker(autoflush=False, bind=eng)() as db:
        yield db
    ajustes.invalidar_cache()
    eng.dispose()


def _todo(db) -> dict:
    """Todas las filas de todas las tablas."""
    return {t.name: [tuple(f) for f in db.execute(t.select())] for t in models.Base.metadata.sorted_tables}


def test_base_nueva_igual_a_la_foto(sesion):
    semilla.sembrar(sesion)
    for tabla, (columnas, filas) in FOTO.items():
        assert [tuple(f) for f in sesion.execute(text(f"select {columnas} from {tabla} order by id"))] == filas, tabla
    diagnostico = sesion.query(models.DiagnosticaPlantilla).order_by(models.DiagnosticaPlantilla.id)
    assert [(p.nombre, p.texto, p.orden) for p in diagnostico] == [
        (nombre, texto, i) for i, (nombre, texto) in enumerate(SEMILLA_PLANTILLAS)]

    admin = sesion.query(models.Usuario).one()
    assert (admin.username, admin.nombre, admin.email) == ("admin", "Administrador GEZARMA", config.ADMIN_EMAIL)
    assert (admin.rol, admin.tipo_cliente) == (models.UserRole.ADMINISTRADOR, models.UserType.EMPRESA)
    assert auth.verify_password(config.ADMIN_PASSWORD, admin.password_hash) and not admin.must_change_password
    # sin ADMIN_PASSWORD: tests/test_instalacion_nueva.py
    assert {f.clave: f.valor for f in sesion.query(models.ConfigSistema)} == {"registro_publico": "0", "admin_clave_generada": "0"}

    # Y nada más: ninguna otra tabla recibe datos
    con_datos = {t for t, filas in _todo(sesion).items() if filas}
    assert con_datos == set(FOTO) | {"usuarios", "diagnostica_plantillas", "config_sistema"}


def test_segunda_corrida_no_agrega_ni_cambia_nada(sesion):
    semilla.sembrar(sesion)
    antes = _todo(sesion)
    semilla.sembrar(sesion)
    assert _todo(sesion) == antes


def test_respeta_lo_que_el_taller_cambio(sesion):
    semilla.sembrar(sesion)
    sesion.query(models.TicketStatusConfig).filter_by(valor="Nuevo").update({"etiqueta": "Ingresado"})
    sesion.query(models.Producto).filter_by(marca="ASUS").delete()
    sesion.query(models.DiagnosticaPlantilla).filter_by(nombre="Disco").delete()
    sesion.query(models.Tag).filter_by(nombre="DOA").delete()
    sesion.query(models.Tag).filter_by(nombre="Líquido").update({"nombre": "Mojado"})
    sesion.query(models.PlantillaPresupuesto).filter_by(nombre="Reinstalación SO").delete()
    sesion.commit()
    semilla.sembrar(sesion)
    assert sesion.query(models.TicketStatusConfig).filter_by(valor="Nuevo").one().etiqueta == "Ingresado"
    # Nada de lo que el taller borró o renombró vuelve
    assert sesion.query(models.Producto).count() == 2
    assert sesion.query(models.DiagnosticaPlantilla).filter_by(nombre="Disco").count() == 0
    assert sesion.query(models.Tag).filter(models.Tag.nombre.in_(["DOA", "Líquido"])).count() == 0
    assert sesion.query(models.PlantillaPresupuesto).filter_by(nombre="Reinstalación SO").count() == 0


def test_ni_borrando_todo(sesion):
    semilla.sembrar(sesion)
    sesion.query(models.Tag).delete()
    sesion.query(models.PlantillaPresupuesto).delete()
    sesion.commit()
    semilla.sembrar(sesion)
    assert sesion.query(models.Tag).count() == 0 and sesion.query(models.PlantillaPresupuesto).count() == 0


def test_se_guarda_todo_junto_o_nada(sesion, monkeypatch):
    """Si se corta a la mitad, el próximo arranque la sigue viendo como una base nueva."""
    def cortar(*a, **k):
        raise RuntimeError("se cortó la luz")
    with monkeypatch.context() as m:
        m.setattr(sesion, "commit", cortar)
        with pytest.raises(RuntimeError):
            semilla.sembrar(sesion)
    sesion.rollback()
    assert sesion.query(models.Usuario).count() == 0
    semilla.sembrar(sesion)
    assert sesion.query(models.PlantillaPresupuesto).count() == 7


def test_las_plantillas_de_diagnostico_no_vuelven_con_el_rubro_elegido(sesion):
    semilla.sembrar(sesion)
    sesion.query(models.DiagnosticaPlantilla).delete()
    ajustes.set(sesion, "setup_rubros", "celulares")
    sesion.commit()
    semilla.sembrar(sesion)
    assert sesion.query(models.DiagnosticaPlantilla).count() == 0
