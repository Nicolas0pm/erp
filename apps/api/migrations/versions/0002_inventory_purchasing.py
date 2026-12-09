"""Inventario + compras + tesoreria minima (S3.1 / S4.1)

Revision ID: 0002
Revises: 0001
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlfile import run_sql_file

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("0002_inventory_purchasing.sql")


def downgrade() -> None:
    raise NotImplementedError("Sin downgrade: usa una BD nueva (las migraciones de datos no se deshacen).")
