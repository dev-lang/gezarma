"""pedido_facturas: todas las facturas de cada pedido (se copia la que hoy guarda cada uno)

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-25 16:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0029'
down_revision: Union[str, None] = '0028'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    facturas = op.create_table(
        "pedido_facturas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pedido_id", sa.Integer(), sa.ForeignKey("pedidos_proveedor.id", ondelete="CASCADE"), nullable=False),
        sa.Column("numero", sa.String(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=True),
        sa.Column("total", sa.Float(), nullable=True),
    )
    op.create_index("ix_pedido_facturas_id", "pedido_facturas", ["id"])
    op.create_index("ix_pedido_facturas_pedido_id", "pedido_facturas", ["pedido_id"])

    pedidos = sa.table("pedidos_proveedor", sa.column("id", sa.Integer), sa.column("factura_numero", sa.String),
                       sa.column("factura_fecha", sa.DateTime))
    filas = op.get_bind().execute(sa.select(pedidos).where(sa.func.trim(sa.func.coalesce(pedidos.c.factura_numero, "")) != "")
                                  .order_by(pedidos.c.id)).fetchall()
    if filas:
        op.bulk_insert(facturas, [{"pedido_id": p.id, "numero": p.factura_numero.strip(),
                                   "fecha": p.factura_fecha.date() if p.factura_fecha else None, "total": None} for p in filas])


def downgrade() -> None:
    op.drop_table("pedido_facturas")
