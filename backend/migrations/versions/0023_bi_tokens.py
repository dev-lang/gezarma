"""bi_tokens: tokens de solo lectura para el feed de Power BI / Tableau

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-13 19:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0023'
down_revision: Union[str, None] = '0022'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bi_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nombre", sa.String(), nullable=False),
        sa.Column("hash", sa.String(), nullable=False),
        sa.Column("prefijo", sa.String(), nullable=False),
        sa.Column("sufijo", sa.String(), nullable=False),
        sa.Column("incluir_clientes", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("creado_por", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("fecha_creacion", sa.DateTime(), nullable=True),
        sa.Column("ultimo_uso", sa.DateTime(), nullable=True),
        sa.Column("ultimo_ip", sa.String(), nullable=True),
        sa.Column("revocado_en", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_bi_tokens_hash", "bi_tokens", ["hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_bi_tokens_hash", table_name="bi_tokens")
    op.drop_table("bi_tokens")
