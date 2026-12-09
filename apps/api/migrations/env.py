"""Entorno de Alembic. Migraciones SQL explicitas (fieles a db/schema.sql), sin autogenerate."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from erp.config import get_settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def _url() -> str:
    url = os.environ.get("ALEMBIC_URL")  # tests / CI
    if url:
        return url
    s = get_settings()
    return s.database_url_direct or s.database_url


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool, connect_args={"prepare_threshold": None})
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Modo offline no soportado: las migraciones ejecutan SQL de migrations/sql/")
run_migrations_online()
