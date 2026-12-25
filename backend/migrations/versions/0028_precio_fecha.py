"""precio_fecha: repuestos.precio_fecha (cuándo se escribió o confirmó el precio; vacía en lo viejo)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-25 15:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0028'
down_revision: Union[str, None] = '0027'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("repuestos") as b:
        b.add_column(sa.Column("precio_fecha", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("repuestos") as b:
        b.drop_column("precio_fecha")
