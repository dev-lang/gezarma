from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

SQLALCHEMY_DATABASE_URL = DATABASE_URL

# check_same_thread solo aplica (y solo es necesario) con SQLite. timeout: cuánto
# espera una escritura a que termine otra (p. ej. dos altas de ticket a la vez)
# antes de fallar con "database is locked".
_connect_args = {"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite") else {}
# hide_parameters: un error de la base no repite los valores (nombres, mails, teléfonos) en el registro
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args=_connect_args, hide_parameters=True)

if DATABASE_URL.startswith("sqlite"):
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _claves_foraneas(conexion, _registro):
        """SQLite no controla las claves foráneas si no se lo pide: sin esto se
        podían borrar filas dejando referencias rotas, y los ON DELETE CASCADE no
        actuaban (en PostgreSQL sí, así que el comportamiento cambiaba al migrar).
        Las migraciones usan su propia conexión, sin esto (Alembic recrea tablas)."""
        cur = conexion.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def bloquear(db, fila) -> None:
    """Candado sobre una fila hasta el commit: si dos pedidos llegan juntos (doble clic,
    dos personas), el segundo espera y después lee lo que dejó el primero.

    Se llama ANTES de validar y antes de cambiar nada en la sesión: descarta lo leído
    (expire_all) para que lo que se valide sea lo vigente. Es un UPDATE que no cambia nada
    porque SQLite no tiene SELECT … FOR UPDATE; en PostgreSQL bloquea solo esa fila."""
    from fastapi import HTTPException
    from sqlalchemy import update
    modelo = type(fila)
    r = db.execute(update(modelo).where(modelo.id == fila.id).values(id=modelo.id)
                   .execution_options(synchronize_session=False))
    if not r.rowcount:
        raise HTTPException(status_code=404, detail="Ese registro ya no existe")
    db.expire_all()


def _avisar_referencias_rotas(eng, log) -> None:
    """Las migraciones recrean tablas sin controlar las claves foráneas: se revisa al final.
    Solo avisa; no frena el arranque."""
    if eng.dialect.name != "sqlite":
        return
    with eng.connect() as conn:
        rotas = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    if rotas:
        tablas = sorted({f"{f[0]} → {f[2]}" for f in rotas})
        log.warning("Hay %d fila(s) con una referencia a algo que ya no existe: %s", len(rotas), ", ".join(tablas))


def _alembic(url: str):
    """(configuración, versiones que conoce este programa)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from .config import ROOT_DIR
    cfg = Config(str(ROOT_DIR / "alembic.ini"))
    cfg.attributes["configure_logger"] = False   # no pisar la config de logs de uvicorn
    cfg.attributes["url"] = url
    return cfg, ScriptDirectory.from_config(cfg)


def versiones_conocidas() -> set:
    return {r.revision for r in _alembic("")[1].walk_revisions()}


def ultima_version() -> str:
    return _alembic("")[1].get_current_head()


def run_migrations(bind=None) -> list:
    """Lleva la base a la última versión con Alembic (se llama al arrancar la app).

    - Base nueva: se crea entera con las migraciones.
    - Base creada antes de usar Alembic (sin tabla alembic_version): se marca en
      la versión que corresponde a su esquema y desde ahí se aplican las demás.
    - Base con cambios pendientes: antes se copia (services/copia_previa.py). Si no se
      puede copiar, no se actualiza.
    - Base más nueva que el programa: se corta sin tocarla.
    Al final se compara el esquema real con los modelos y se avisa si difieren.
    """
    import logging
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import inspect

    from .services import copia_previa

    log = logging.getLogger("uvicorn.error")
    eng = bind if bind is not None else engine   # `bind` permite migrar otra base (tests)
    cfg, programa = _alembic(eng.url.render_as_string(hide_password=False))
    ultima = programa.get_current_head()

    insp = inspect(eng)
    tables = set(insp.get_table_names())
    with eng.connect() as conn:
        actual = MigrationContext.configure(conn).get_current_revision()
    if actual and actual not in {r.revision for r in programa.walk_revisions()}:
        raise copia_previa.NoSeActualiza("Esta base es de una versión más nueva de GEZARMA. Actualizá el programa; "
                                         f"los datos no se tocaron. (Base: {actual}; programa: {ultima})")
    archivo = eng.url.database if eng.dialect.name == "sqlite" and eng.url.database not in (None, "", ":memory:") else None
    copia = None
    if archivo and actual != ultima and "usuarios" in tables:
        copia = copia_previa.preparar(archivo, actual, ultima)

    try:
        if "alembic_version" not in tables and "usuarios" in tables:
            cols = {c["name"] for c in insp.get_columns("usuarios")}
            # 0002 quitó usuarios.temp_password_plain: si ya no está, la base es de después
            base_rev = "0001" if "temp_password_plain" in cols else "0002"
            log.info("Base existente sin historial de migraciones: se marca en la versión %s", base_rev)
            command.stamp(cfg, base_rev)
        command.upgrade(cfg, "head")
    except BaseException:
        if copia:
            copia_previa.fallo(archivo, copia)
        raise
    if archivo:
        copia_previa.cerrar(archivo)
    _avisar_referencias_rotas(eng, log)

    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    if diff:
        log.warning("El esquema de la base no coincide del todo con los modelos (%d diferencias). "
                    "Revisá con: alembic check. Detalle: %s", len(diff), diff[:5])
    return diff
