"""costos históricos: costo unitario en cada movimiento de stock, tarifa en cada
tramo de trabajo y foto diaria del stock

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-12 21:30:00

Lo que ya existía se completa con lo mejor que se sabe:
- movimientos de una recepción: el precio del ítem del pedido;
- otros: el último precio pedido de ese repuesto hasta esa fecha o, si nunca se
  pidió, el precio actual del repuesto;
- anulaciones: el costo del movimiento que anulan;
- tramos de trabajo: la tarifa por hora actual de Ajustes (si hay una).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0020'
down_revision: Union[str, None] = '0019'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("stock_movimientos") as b:
        b.add_column(sa.Column("costo_unitario", sa.Float(), nullable=True))
    with op.batch_alter_table("tiempos_trabajo") as b:
        b.add_column(sa.Column("tarifa_hora", sa.Float(), nullable=True))
    op.create_table(
        "stock_diario",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("repuesto_id", sa.Integer(), sa.ForeignKey("repuestos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("costo_unitario", sa.Float(), nullable=True),
        sa.UniqueConstraint("fecha", "repuesto_id", name="uq_stock_diario_fecha_repuesto"),
    )
    op.create_index("ix_stock_diario_fecha", "stock_diario", ["fecha"])
    op.create_index("ix_stock_diario_repuesto_id", "stock_diario", ["repuesto_id"])

    # Recepciones de pedidos: el precio del ítem
    op.execute("""
        UPDATE stock_movimientos SET costo_unitario =
            (SELECT pi.precio FROM pedido_items pi WHERE pi.id = stock_movimientos.pedido_item_id)
        WHERE pedido_item_id IS NOT NULL""")
    # El resto (menos anulaciones): último precio pedido hasta esa fecha
    op.execute("""
        UPDATE stock_movimientos SET costo_unitario =
            (SELECT pi.precio FROM pedido_items pi JOIN pedidos_proveedor p ON p.id = pi.pedido_id
              WHERE pi.repuesto_id = stock_movimientos.repuesto_id AND pi.precio IS NOT NULL
                AND p.fecha_creacion <= stock_movimientos.fecha
              ORDER BY p.fecha_creacion DESC, pi.id DESC LIMIT 1)
        WHERE costo_unitario IS NULL AND anula_id IS NULL""")
    # … o el precio actual del repuesto
    op.execute("""
        UPDATE stock_movimientos SET costo_unitario =
            (SELECT r.precio FROM repuestos r WHERE r.id = stock_movimientos.repuesto_id)
        WHERE costo_unitario IS NULL AND anula_id IS NULL""")
    # Anulaciones: el costo del movimiento anulado
    op.execute("""
        UPDATE stock_movimientos SET costo_unitario =
            (SELECT o.costo_unitario FROM stock_movimientos o WHERE o.id = stock_movimientos.anula_id)
        WHERE anula_id IS NOT NULL""")

    # Tramos de trabajo: la tarifa actual (si el taller cargó una)
    conn = op.get_bind()
    valor = conn.execute(sa.text("SELECT valor FROM config_sistema WHERE clave = 'tarifa_hora'")).scalar()
    try:
        tarifa = float(valor) if valor not in (None, "") else 0.0
    except ValueError:
        tarifa = 0.0
    if tarifa > 0:
        conn.execute(sa.text("UPDATE tiempos_trabajo SET tarifa_hora = :t"), {"t": tarifa})


def downgrade() -> None:
    op.drop_index("ix_stock_diario_repuesto_id", table_name="stock_diario")
    op.drop_index("ix_stock_diario_fecha", table_name="stock_diario")
    op.drop_table("stock_diario")
    with op.batch_alter_table("tiempos_trabajo") as b:
        b.drop_column("tarifa_hora")
    with op.batch_alter_table("stock_movimientos") as b:
        b.drop_column("costo_unitario")
