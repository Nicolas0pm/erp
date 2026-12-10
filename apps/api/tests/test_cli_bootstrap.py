"""D1: `python -m erp.cli create-admin` (primer administrador y empresa en un entorno vacio)."""

import argparse

import pytest
from sqlalchemy import select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from erp import cli
from erp.config import get_settings
from erp.modules.core.models import Company, User
from erp.seeds.bootstrap import create_admin
from tests.conftest import Api, make_api

API = "/api/v1"
GOOD = "Clave-de-produccion-77"


def _args(**kw: object) -> argparse.Namespace:
    base = {
        "email": "dueno@pyme.test", "name": "Dueno", "company_name": "Pyme Real S.L.", "tax_id": "B12345674",
        "trade_name": None, "base_currency": None, "password_env": "ADMIN_PASSWORD", "no_password": False,
    }  # fmt: skip
    return argparse.Namespace(**{**base, **kw})


@pytest.fixture
def cli_db(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> sessionmaker[Session]:
    sm = sessionmaker(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    monkeypatch.setattr(cli, "_sessionmaker", lambda direct=False: sm)
    monkeypatch.setattr(get_settings(), "environment", "production")  # debe funcionar en produccion
    return sm


def test_create_admin_crea_empresa_roles_y_admin_que_puede_entrar(
    cli_db: sessionmaker[Session], app: object, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", GOOD)
    assert cli.cmd_create_admin(_args()) == 0
    out = capsys.readouterr()
    assert GOOD not in out.out + out.err and "Empresa creada" in out.out
    api: Api = make_api(app)  # type: ignore[arg-type]
    me = api.login("dueno@pyme.test", GOOD)
    assert me["active_company"]["name"] == "Pyme Real S.L." and me["active_company"]["base_currency"] == "EUR"
    assert "core.user.edit" in me["permissions"] and "core.company.edit" in me["permissions"]
    assert api.get(f"{API}/document-series").json()  # series creadas
    roles = {r["name"] for r in api.get(f"{API}/roles").json()}
    assert {"Admin", "Gerente", "Ventas", "Compras"} <= roles


def test_create_admin_es_idempotente_y_no_toca_la_clave(
    cli_db: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], conn: Connection
) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", GOOD)
    assert cli.cmd_create_admin(_args()) == 0
    monkeypatch.setenv("ADMIN_PASSWORD", "Otra-clave-diferente-88")
    capsys.readouterr()
    assert cli.cmd_create_admin(_args()) == 0
    assert "sin cambios" in capsys.readouterr().out
    with Session(bind=conn) as s:
        assert s.execute(select(User).where(User.email == "dueno@pyme.test")).scalars().one()
        assert (
            len(
                s.execute(select(Company).where(Company.tax_id == "B12345674").execution_options(skip_tenant=True))
                .scalars()
                .all()
            )
            == 1
        )


def test_create_admin_sin_clave_genera_enlace_de_alta(
    cli_db: sessionmaker[Session], app: object, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    assert cli.cmd_create_admin(_args(no_password=True)) == 0
    out = capsys.readouterr().out
    token = out.split("token=")[1].split()[0]
    api: Api = make_api(app)  # type: ignore[arg-type]
    assert api.post(f"{API}/auth/password/reset", json={"token": token, "new_password": GOOD}).status_code == 204
    api.login("dueno@pyme.test", GOOD)


def test_create_admin_rechaza_clave_debil_y_datos_incompletos(
    cli_db: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", "123")
    assert cli.cmd_create_admin(_args()) == 2
    assert "contrasena" in capsys.readouterr().err
    monkeypatch.delenv("ADMIN_PASSWORD")
    assert cli.cmd_create_admin(_args(tax_id=None)) == 2  # sin terminal no se puede preguntar


def test_create_admin_con_empresa_existente_anade_al_usuario_como_admin(db: Session) -> None:
    first = create_admin(db, email="a@pyme.test", name="A", company_legal_name="X S.L.", tax_id="B1", password=GOOD)
    second = create_admin(db, email="b@pyme.test", name="B", company_legal_name="X S.L.", tax_id="B1", password=GOOD)
    assert first.company_created and not second.company_created and second.user_created and second.membership_added
    again = create_admin(db, email="b@pyme.test", name="B", company_legal_name="X S.L.", tax_id="B1", password=None)
    assert not again.changed
