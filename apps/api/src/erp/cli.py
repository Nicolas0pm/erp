"""Comandos de administracion: `python -m erp.cli <comando>`."""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from erp.config import get_settings


def _sessionmaker(direct: bool = False) -> sessionmaker[Session]:
    """`direct=True`: conexion del propietario (`DATABASE_URL_DIRECT`, sin pooler) para tareas de administracion."""
    from erp.main import _install_hooks
    from erp.shared.db import get_sessionmaker, make_engine

    _install_hooks()
    url = get_settings().database_url_direct
    if direct and url:
        from sqlalchemy.pool import NullPool

        return sessionmaker(bind=make_engine(url, poolclass=NullPool), expire_on_commit=False)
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


def cmd_seed_demo(_: argparse.Namespace) -> int:
    """Empresa demo "Vivero Los Andes S.A.S." con historial (idempotente; valido en production, solo DML)."""
    from erp.seeds.demo import run_seed_demo

    sm = _sessionmaker(direct=True)
    bind = sm.kw["bind"]
    result = run_seed_demo(bind)
    if result is None:
        print("La empresa demo ya existe (o otro proceso la esta sembrando): sin cambios.")
        return 0
    print("Empresa demo creada: " + ", ".join(f"{k}={v}" for k, v in sorted(result.items())))
    return 0


def cmd_sync_reference(_: argparse.Namespace) -> int:
    from erp.seeds.reference import sync_reference_data

    with _sessionmaker()() as db:
        sync_reference_data(db)
        db.commit()
    print("Permisos y monedas sincronizados.")
    return 0


def _ask(label: str, value: str | None, *, default: str | None = None) -> str | None:
    """Valor del flag o, si falta y hay terminal, lo pregunta."""
    if value:
        return value
    if sys.stdin.isatty():
        suffix = f" [{default}]" if default else ""
        got = input(f"{label}{suffix}: ").strip()
        return got or default
    return default


def cmd_create_admin(args: argparse.Namespace) -> int:
    """Crea empresa + ajustes + series + permisos + roles de sistema + administrador (idempotente)."""
    import getpass
    import os

    from erp.seeds.bootstrap import create_admin

    email = _ask("Email del administrador", args.email or os.environ.get("ADMIN_EMAIL"))
    name = _ask("Nombre del administrador", args.name or os.environ.get("ADMIN_NAME"), default="Administrador")
    company = _ask("Razon social de la empresa", args.company_name or os.environ.get("COMPANY_NAME"))
    tax_id = _ask("NIF de la empresa", args.tax_id or os.environ.get("COMPANY_TAX_ID"))
    currency = args.base_currency or os.environ.get("COMPANY_CURRENCY") or "EUR"
    if not (email and name and company and tax_id):
        print("Faltan datos: --email, --name, --company-name y --tax-id (o ADMIN_EMAIL, ADMIN_NAME, COMPANY_NAME, "
              "COMPANY_TAX_ID)", file=sys.stderr)  # fmt: skip
        return 2
    # La contrasena NUNCA va como argumento (se veria en `ps` y en el historial): variable de entorno o getpass.
    password = os.environ.get(args.password_env) or None
    if password is None and not args.no_password and sys.stdin.isatty():
        password = getpass.getpass("Contrasena del administrador (vacio = generar enlace de alta): ") or None
        if password and getpass.getpass("Repite la contrasena: ") != password:
            print("Las contrasenas no coinciden", file=sys.stderr)
            return 2
    if args.no_password:
        password = None
    with _sessionmaker(direct=True)() as db:
        try:
            res = create_admin(
                db, email=email, name=name, company_legal_name=company, tax_id=tax_id, password=password,
                base_currency=currency.upper(), trade_name=args.trade_name,
            )  # fmt: skip
        except ValueError as exc:
            db.rollback()
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        db.commit()
    if not res.changed:
        print("Ya existian la empresa y el administrador: sin cambios.")
        return 0
    print(("Usuario creado. " if res.user_created else "Usuario ya existente (no se toca su contrasena). ")
          + ("Empresa creada." if res.company_created else "Empresa ya existente.")
          + (" Administrador asignado." if res.membership_added else ""))  # fmt: skip
    if res.reset_url:
        print(f"Enlace para establecer la contrasena (caduca en 1 hora):\n{res.reset_url}")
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
    sub.add_parser("seed-demo", help="Crea la empresa demo (vivero) con datos ficticios; idempotente").set_defaults(
        fn=cmd_seed_demo
    )
    sub.add_parser("sync-reference", help="Sincroniza permisos y monedas").set_defaults(fn=cmd_sync_reference)
    ca = sub.add_parser("create-admin", help="Crea la empresa y el primer administrador (valido en production)")
    ca.add_argument("--email")
    ca.add_argument("--name")
    ca.add_argument("--company-name", help="Razon social")
    ca.add_argument("--trade-name", help="Nombre comercial (opcional)")
    ca.add_argument("--tax-id", help="NIF de la empresa")
    ca.add_argument("--base-currency", default=None, help="Moneda base (por defecto EUR)")
    ca.add_argument("--password-env", default="ADMIN_PASSWORD", help="Variable de entorno con la contrasena")
    ca.add_argument("--no-password", action="store_true", help="No pedir contrasena: genera un enlace de alta")
    ca.set_defaults(fn=cmd_create_admin)
    ex = sub.add_parser("export-openapi", help="Escribe el OpenAPI en un archivo")
    ex.add_argument("-o", "--output", default="openapi.json")
    ex.set_defaults(fn=cmd_export_openapi)
    args = parser.parse_args()
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
