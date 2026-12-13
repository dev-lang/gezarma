"""cotizaciones: cotización diaria del dólar (BCRA o carga manual)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-13 01:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0022'
down_revision: Union[str, None] = '0021'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cotizaciones",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("moneda", sa.String(), nullable=False, server_default="USD"),
        sa.Column("valor", sa.Float(), nullable=False),
        sa.Column("fuente", sa.String(), nullable=False, server_default="bcra"),
        sa.Column("fecha_carga", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("fecha", "moneda", name="uq_cotizacion_fecha_moneda"),
    )
    op.create_index("ix_cotizaciones_fecha", "cotizaciones", ["fecha"])


def downgrade() -> None:
    op.drop_index("ix_cotizaciones_fecha", table_name="cotizaciones")
    op.drop_table("cotizaciones")
