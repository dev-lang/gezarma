"""pedidos_proveedor.demo: pedidos de la historia de ejemplo (se borran con los datos de ejemplo)

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-13 20:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0024'
down_revision: Union[str, None] = '0023'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("pedidos_proveedor") as b:
        b.add_column(sa.Column("demo", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("pedidos_proveedor") as b:
        b.drop_column("demo")
