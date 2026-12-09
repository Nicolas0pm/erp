"""Comandos de administracion: `python -m erp.cli <comando>`."""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from erp.config import get_settings


def _sessionmaker() -> sessionmaker[Session]:
    from erp.main import _install_hooks
    from erp.shared.db import get_sessionmaker

    _install_hooks()
    return get_sessionmaker()


def cmd_seed_dev(_: argparse.Namespace) -> int:
    from erp.seeds.dev import seed_dev

    s = get_settings()
    if s.environment == "production":
        print("seed-dev esta desactivado en production", file=sys.stderr)
        return 2
    if not s.dev_admin_password:
        print("Define DEV_ADMIN_PASSWORD (ver .env.example) para sembrar los usuarios demo", file=sys.stderr)
        return 2
    with _sessionmaker()() as db:
        done = seed_dev(db, s.dev_admin_password)
        db.commit()
    from erp.seeds.dev_ops import seed_operations

    ops = seed_operations(s.dev_admin_password)  # inventario y compras demo (idempotente)
    print("Datos de desarrollo creados (admin@demo.erp.local)." if done else "Ya estaba sembrado: sin cambios.")
    if ops:
        print("Datos demo de inventario y compras creados.")
    return 0


def cmd_sync_reference(_: argparse.Namespace) -> int:
    from erp.seeds.reference import sync_reference_data

    with _sessionmaker()() as db:
        sync_reference_data(db)
        db.commit()
    print("Permisos y monedas sincronizados.")
    return 0


def cmd_export_openapi(args: argparse.Namespace) -> int:
    from erp.main import create_app

    app = create_app()
    out = Path(args.output)
    out.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"OpenAPI escrito en {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="erp.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed-dev", help="Crea empresas, usuarios y maestros de desarrollo").set_defaults(fn=cmd_seed_dev)
    sub.add_parser("sync-reference", help="Sincroniza permisos y monedas").set_defaults(fn=cmd_sync_reference)
    ex = sub.add_parser("export-openapi", help="Escribe el OpenAPI en un archivo")
    ex.add_argument("-o", "--output", default="openapi.json")
    ex.set_defaults(fn=cmd_export_openapi)
    args = parser.parse_args()
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
