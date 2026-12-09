"""Ayuda para ejecutar un archivo SQL completo (varias sentencias) dentro de la transaccion de Alembic."""

from pathlib import Path

from alembic import op

SQL_DIR = Path(__file__).parent / "sql"


def run_sql_file(name: str) -> None:
    sql = (SQL_DIR / name).read_text(encoding="utf-8")
    conn = op.get_bind()
    # Conexion DBAPI (psycopg 3): sin parametros usa el protocolo simple y admite varias
    # sentencias; evita que SQLAlchemy interprete ':' o '%' del SQL (format(), dollar-quoting).
    raw = conn.connection.driver_connection  # type: ignore[union-attr]
    raw.execute(sql)  # type: ignore[union-attr]
