"""Fixtures de test: PostgreSQL real (PGlite por socket, o TEST_DATABASE_URL), aislamiento por transaccion.

Cada test corre dentro de una transaccion externa que se revierte al final (las sesiones de la app usan
SAVEPOINT), asi que no hace falta truncar tablas (audit_log es append-only y no admite TRUNCATE).
"""

import os
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
DEV_DB = ROOT.parents[1] / "tools" / "dev-db"
sys.path.insert(0, str(ROOT / "src"))

# Entorno de test ANTES de importar la app
os.environ.setdefault("ENVIRONMENT", "ci")
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789abcdef0123456789abcdef")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "1000")
os.environ.setdefault(
    "DEMO_ENABLED", "false"
)  # hermetico: el .env de desarrollo lo activa; test_demo.py lo enciende a mano
# hermetico: un .env local de desarrollo no debe afectar a los tests
for _k in ("CORS_ORIGINS", "TRUSTED_PROXIES", "SMTP_HOST", "COOKIE_SECURE"):
    os.environ.setdefault(_k, "false" if _k == "COOKIE_SECURE" else "")

from argon2 import PasswordHasher  # noqa: E402

from erp.main import create_app  # noqa: E402
from erp.modules.core.company_service import create_company  # noqa: E402
from erp.modules.core.models import Membership, MembershipRole, Role, User  # noqa: E402
from erp.modules.core.schemas import CompanyCreate  # noqa: E402
from erp.seeds.reference import sync_reference_data  # noqa: E402
from erp.shared import clock, passwords, rate_limit  # noqa: E402
from erp.shared.context import RequestContext, set_ctx  # noqa: E402
from erp.shared.db import get_db  # noqa: E402
from erp.shared.passwords import hash_password  # noqa: E402

# Argon2id con coste minimo en tests (en produccion se usan los parametros por defecto)
passwords._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
passwords._DUMMY_HASH = passwords._hasher.hash("dummy-password-for-timing")

PASSWORD = "Test-Password-123!"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    if not (DEV_DB / "node_modules").exists():
        pytest.exit(
            "Falta tools/dev-db/node_modules: ejecuta `npm install` en tools/dev-db (o define TEST_DATABASE_URL)", 2
        )
    port = _free_port()
    proc = subprocess.Popen(
        ["node", "server.mjs", "--port", str(port)],
        cwd=DEV_DB,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.time() + 90
    ready = False
    assert proc.stdout is not None
    while time.time() < deadline:
        line = proc.stdout.readline()
        if "PGLITE_READY" in line:
            ready = True
            break
        if proc.poll() is not None:
            break
    if not ready:
        proc.terminate()
        pytest.exit("PGlite no arranco", 2)
    yield f"postgresql+psycopg://postgres:test@127.0.0.1:{port}/postgres"
    proc.terminate()
    proc.wait(timeout=15)


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    os.environ["ALEMBIC_URL"] = database_url
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    eng = create_engine(
        database_url, connect_args={"prepare_threshold": None}, pool_size=1, max_overflow=0, pool_timeout=300
    )
    with Session(eng) as s:
        sync_reference_data(s)
        s.commit()
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    connection = engine.connect()
    outer = connection.begin()
    yield connection
    outer.rollback()
    connection.close()


@pytest.fixture
def db(conn: Connection) -> Iterator[Session]:
    s = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    yield s
    s.close()


@pytest.fixture
def app(conn: Connection) -> FastAPI:
    application = create_app()

    def _get_db() -> Iterator[Session]:
        session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    application.dependency_overrides[get_db] = _get_db
    return application


@pytest.fixture(autouse=True)
def _reset_globals() -> Iterator[None]:
    rate_limit.limiter.reset()
    clock.set_clock(None)
    yield
    clock.set_clock(None)


class Api(TestClient):
    """Cliente que envia el token CSRF tras iniciar sesion."""

    def login(self, email: str, password: str = PASSWORD, expect: int = 200) -> dict:  # type: ignore[type-arg]
        self.cookies.clear()
        self.headers.pop("X-CSRF-Token", None)
        r = self.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == expect, r.text
        if r.status_code == 200:
            self.headers["X-CSRF-Token"] = self.cookies.get("erp_csrf") or ""
        return r.json()  # type: ignore[no-any-return]


@pytest.fixture
def client(app: FastAPI) -> Api:
    return Api(app, base_url="http://testserver", raise_server_exceptions=False)


@dataclass
class World:
    """Dos empresas con usuarios y roles reales (creados con los servicios de la app)."""

    company_a: uuid.UUID
    company_b: uuid.UUID
    admin: User  # Admin en A y B
    seller: User  # Ventas en A
    admin_b: User  # Admin solo en B
    roles_a: dict[str, Role]
    roles_b: dict[str, Role]
    password: str = PASSWORD


def _member(db: Session, company: uuid.UUID, user: User, role: Role, default: bool = True) -> None:
    m = Membership(company_id=company, user_id=user.id, is_default=default, is_active=True)
    db.add(m)
    db.flush()
    db.add(MembershipRole(company_id=company, membership_id=m.id, role_id=role.id))
    db.flush()


@pytest.fixture
def world(db: Session) -> World:
    sync_reference_data(db)
    pw = hash_password(PASSWORD)
    set_ctx(db, RequestContext(system=True))
    admin = User(email="admin@a.test", name="Admin A", password_hash=pw)
    seller = User(email="ventas@a.test", name="Vendedora", password_hash=pw)
    admin_b = User(email="admin@b.test", name="Admin B", password_hash=pw)
    db.add_all([admin, seller, admin_b])
    db.flush()
    set_ctx(db, RequestContext(system=True, user_id=admin.id))
    ca = create_company(db, CompanyCreate(legal_name="Empresa A S.L.", tax_id="A-TAX-1"), admin.id)
    cb = create_company(db, CompanyCreate(legal_name="Empresa B S.L.", tax_id="B-TAX-1"), admin_b.id)
    roles_a = {r.name: r for r in db.query(Role).filter(Role.company_id == ca.id).execution_options(skip_tenant=True)}
    roles_b = {r.name: r for r in db.query(Role).filter(Role.company_id == cb.id).execution_options(skip_tenant=True)}
    _member(db, ca.id, seller, roles_a["Ventas"])
    _member(db, cb.id, admin, roles_b["Admin"], default=False)
    db.commit()
    return World(ca.id, cb.id, admin, seller, admin_b, roles_a, roles_b)


@pytest.fixture
def admin_api(client: Api, world: World) -> Api:
    client.login("admin@a.test")
    return client


def make_api(app: FastAPI) -> Api:
    return Api(app, base_url="http://testserver", raise_server_exceptions=False)
