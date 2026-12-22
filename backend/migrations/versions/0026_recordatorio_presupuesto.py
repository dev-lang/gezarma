"""recordatorio_presupuesto: presupuestos.recordatorios y presupuestos.recordatorio_ultimo

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-22 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0026'
down_revision: Union[str, None] = '0025'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("presupuestos") as b:
        b.add_column(sa.Column("recordatorios", sa.Integer(), server_default="0", nullable=False))
        b.add_column(sa.Column("recordatorio_ultimo", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("presupuestos") as b:
        b.drop_column("recordatorio_ultimo")
        b.drop_column("recordatorios")
