"""condiciones_presupuesto: presupuestos.condiciones (con qué IVA y cuándo se le envió al cliente)

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-25 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0027'
down_revision: Union[str, None] = '0026'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("presupuestos") as b:
        b.add_column(sa.Column("condiciones", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("presupuestos") as b:
        b.drop_column("condiciones")
