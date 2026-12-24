"""Entorno de Alembic: usa los modelos de la app y la DATABASE_URL de config."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, event, pool

from backend.app import models  # noqa: F401  (registra todas las tablas en Base.metadata)
from backend.app.config import DATABASE_URL
from backend.app.database import Base

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _url() -> str:
    # Permite que la app (o los tests) pasen una URL/conexión propia
    return config.attributes.get("url") or DATABASE_URL


def run_migrations_offline() -> None:
    context.configure(
        url=_url(), target_metadata=target_metadata, literal_binds=True,
        dialect_opts={"paramstyle": "named"}, render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    connectable = engine_from_config(
        {"sqlalchemy.url": _url()}, prefix="sqlalchemy.", poolclass=pool.NullPool,
        hide_parameters=True,      # un error no repite datos de clientes en el registro
    )
    if connectable.dialect.name == "sqlite":
        _transaccion_de_verdad(connectable)
    with connectable.connect() as conn:
        _run(conn)


def _transaccion_de_verdad(eng) -> None:
    """Todo o nada: si la actualización se corta (la luz, un error), la base queda como estaba.

    El módulo sqlite3 de Python no abre la transacción antes de un CREATE o un ALTER, así que
    cada cambio se confirmaba solo. Se le saca ese manejo y el BEGIN lo manda SQLAlchemy al
    empezar la suya. Tiene que ir en este evento: puesto a mano, Alembic no se entera de la
    transacción, no confirma y se pierde todo sin ningún error."""
    @event.listens_for(eng, "connect")
    def _sin_transaccion_implicita(conexion, _registro):
        conexion.isolation_level = None

    @event.listens_for(eng, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")


def _run(connection) -> None:
    # render_as_batch: SQLite no soporta la mayoría de los ALTER TABLE;
    # el modo batch de Alembic recrea la tabla cuando hace falta.
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True,
                      transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
