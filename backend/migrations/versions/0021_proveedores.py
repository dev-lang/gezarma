"""proveedores: entidad Proveedor (con alias), enlace desde repuestos y pedidos,
precio real y factura al recibir

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-13 00:30:00

Los nombres que ya existían se agrupan por nombre normalizado (sin mayúsculas,
espacios, acentos ni signos: "Import GZ", "importgz" e "ImportGZ" son uno). Cada
grupo es un proveedor con el nombre más usado; las otras formas quedan como
alias. Los repuestos pasan a mostrar ese nombre; los pedidos conservan el texto
con el que salieron. Los parecidos que no son iguales ("Tecno Partes SRL" y
"Tecnopartes") no se juntan: los sugiere la pantalla de Proveedores.
"""
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0021'
down_revision: Union[str, None] = '0020'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _clave(texto):
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", t.lower())


def upgrade() -> None:
    op.create_table(
        "proveedores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nombre", sa.String(), nullable=False),
        sa.Column("clave", sa.String(), nullable=False),
        sa.Column("razon_social", sa.String(), nullable=True),
        sa.Column("cuit", sa.String(), nullable=True),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("telefono", sa.String(), nullable=True),
        sa.Column("condicion_pago", sa.String(), nullable=True),
        sa.Column("demora_dias", sa.Integer(), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("demo", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("fecha_creacion", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_proveedores_id", "proveedores", ["id"])
    op.create_index("ix_proveedores_clave", "proveedores", ["clave"], unique=True)
    op.create_table(
        "proveedor_alias",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("proveedor_id", sa.Integer(), sa.ForeignKey("proveedores.id", ondelete="CASCADE"), nullable=False),
        sa.Column("texto", sa.String(), nullable=False),
        sa.Column("clave", sa.String(), nullable=False),
    )
    op.create_index("ix_proveedor_alias_proveedor_id", "proveedor_alias", ["proveedor_id"])
    op.create_index("ix_proveedor_alias_clave", "proveedor_alias", ["clave"], unique=True)
    op.create_table(
        "proveedores_distintos",
        sa.Column("a_id", sa.Integer(), sa.ForeignKey("proveedores.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("b_id", sa.Integer(), sa.ForeignKey("proveedores.id", ondelete="CASCADE"), primary_key=True),
    )
    with op.batch_alter_table("repuestos") as b:
        b.add_column(sa.Column("proveedor_id", sa.Integer(), nullable=True))
        b.create_index("ix_repuestos_proveedor_id", ["proveedor_id"])
        b.create_foreign_key("fk_repuestos_proveedor", "proveedores", ["proveedor_id"], ["id"], ondelete="SET NULL")
    with op.batch_alter_table("pedidos_proveedor") as b:
        b.add_column(sa.Column("proveedor_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("factura_numero", sa.String(), nullable=True))
        b.add_column(sa.Column("factura_fecha", sa.DateTime(), nullable=True))
        b.create_index("ix_pedidos_proveedor_proveedor_id", ["proveedor_id"])
        b.create_foreign_key("fk_pedidos_proveedor_proveedor", "proveedores", ["proveedor_id"], ["id"], ondelete="SET NULL")
    with op.batch_alter_table("pedido_items") as b:
        b.add_column(sa.Column("precio_real", sa.Float(), nullable=True))

    # ── Agrupar los nombres existentes ───────────────────────────────────────
    conn = op.get_bind()
    usos = Counter()          # (clave, texto) → veces
    orden = {}                # clave → primer texto visto
    demo_de = {}              # clave → todos sus repuestos son de ejemplo
    for texto, demo in conn.execute(sa.text("SELECT proveedor, demo FROM repuestos")):
        t = " ".join((texto or "").split())
        k = _clave(t)
        if k:
            usos[(k, t)] += 1
            orden.setdefault(k, t)
            demo_de[k] = demo_de.get(k, True) and bool(demo)
    for (texto,) in conn.execute(sa.text("SELECT proveedor FROM pedidos_proveedor")):
        t = " ".join((texto or "").split())
        k = _clave(t)
        if k:
            usos[(k, t)] += 1
            orden.setdefault(k, t)
            demo_de[k] = False
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    for k in orden:
        variantes = sorted(((n, t) for (kk, t), n in usos.items() if kk == k), key=lambda x: (-x[0], x[1] != orden[k]))
        nombre = variantes[0][1]
        conn.execute(sa.text("INSERT INTO proveedores (nombre, clave, activo, demo, fecha_creacion) "
                             "VALUES (:n, :k, :a, :d, :f)"),
                     {"n": nombre, "k": k, "a": True, "d": demo_de.get(k, False), "f": ahora.isoformat(sep=" ")})
        pid = conn.execute(sa.text("SELECT id FROM proveedores WHERE clave = :k"), {"k": k}).scalar()
        textos = {t for _, t in variantes}
        for t in textos:
            conn.execute(sa.text("UPDATE repuestos SET proveedor_id = :p, proveedor = :n WHERE proveedor = :t "
                                 "OR TRIM(proveedor) = :t"), {"p": pid, "n": nombre, "t": t})
            conn.execute(sa.text("UPDATE pedidos_proveedor SET proveedor_id = :p WHERE proveedor = :t "
                                 "OR TRIM(proveedor) = :t"), {"p": pid, "t": t})
    # Por si quedó alguno con espacios raros que TRIM no cubre
    for rid, texto in conn.execute(sa.text("SELECT id, proveedor FROM repuestos WHERE proveedor_id IS NULL")).fetchall():
        k = _clave(texto)
        if k:
            pid, nombre = conn.execute(sa.text("SELECT id, nombre FROM proveedores WHERE clave = :k"), {"k": k}).one()
            conn.execute(sa.text("UPDATE repuestos SET proveedor_id = :p, proveedor = :n WHERE id = :i"),
                         {"p": pid, "n": nombre, "i": rid})
    for pid_, texto in conn.execute(sa.text("SELECT id, proveedor FROM pedidos_proveedor WHERE proveedor_id IS NULL")).fetchall():
        k = _clave(texto)
        if k:
            pid = conn.execute(sa.text("SELECT id FROM proveedores WHERE clave = :k"), {"k": k}).scalar()
            conn.execute(sa.text("UPDATE pedidos_proveedor SET proveedor_id = :p WHERE id = :i"), {"p": pid, "i": pid_})


def downgrade() -> None:
    with op.batch_alter_table("pedido_items") as b:
        b.drop_column("precio_real")
    with op.batch_alter_table("pedidos_proveedor") as b:
        b.drop_constraint("fk_pedidos_proveedor_proveedor", type_="foreignkey")
        b.drop_index("ix_pedidos_proveedor_proveedor_id")
        b.drop_column("factura_fecha")
        b.drop_column("factura_numero")
        b.drop_column("proveedor_id")
    with op.batch_alter_table("repuestos") as b:
        b.drop_constraint("fk_repuestos_proveedor", type_="foreignkey")
        b.drop_index("ix_repuestos_proveedor_id")
        b.drop_column("proveedor_id")
    op.drop_table("proveedores_distintos")
    op.drop_index("ix_proveedor_alias_clave", table_name="proveedor_alias")
    op.drop_index("ix_proveedor_alias_proveedor_id", table_name="proveedor_alias")
    op.drop_table("proveedor_alias")
    op.drop_index("ix_proveedores_clave", table_name="proveedores")
    op.drop_index("ix_proveedores_id", table_name="proveedores")
    op.drop_table("proveedores")
