"""vistas_guardadas: filtros de la lista guardados con nombre; usuarios.vista_defecto_id

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-13 22:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0025'
down_revision: Union[str, None] = '0024'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "vistas_guardadas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nombre", sa.String(60), nullable=False),
        sa.Column("filtros", sa.JSON(), nullable=False),
        sa.Column("orden", sa.String(30), nullable=False, server_default="fecha_desc"),
        sa.Column("compartida", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("posicion", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fecha_creacion", sa.DateTime(), nullable=True),
        sa.Column("fecha_actualizacion", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_vistas_guardadas_id", "vistas_guardadas", ["id"])
    op.create_index("ix_vistas_guardadas_usuario_id", "vistas_guardadas", ["usuario_id"])
    op.create_index("ix_vistas_guardadas_compartida", "vistas_guardadas", ["compartida"])
    with op.batch_alter_table("usuarios") as b:
        b.add_column(sa.Column("vista_defecto_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as b:
        b.drop_column("vista_defecto_id")
    op.drop_table("vistas_guardadas")
