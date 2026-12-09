"""Nucleo + maestros + almacenes + ajustes (S0.5 / S2.1 / parte de S1)

Revision ID: 0001
Revises:
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlfile import run_sql_file

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from alembic import op

    from erp.seeds.reference import sync_reference_data

    run_sql_file("0001_core_masterdata.sql")
    # Catalogos globales (permisos y monedas ISO): idempotente; la app tambien lo repite al arrancar.
    sync_reference_data(op.get_bind())


def downgrade() -> None:
    raise NotImplementedError("Sin downgrade: el esquema base no se retira (usa una BD nueva).")
