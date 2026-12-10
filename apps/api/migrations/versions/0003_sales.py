"""Ventas + reservas + cobros (FK a sales_invoices) + aplicacion de abonos (S5.1 / S6)

Revision ID: 0003
Revises: 0002
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlfile import run_sql_file

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0003_sales.sql")


def downgrade() -> None:
    raise NotImplementedError("Sin downgrade: usa una BD nueva (las migraciones de datos no se deshacen).")
