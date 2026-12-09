"""Datos de DESARROLLO (equivalente a db/seed.sql para nucleo y maestros) con hashes reales.

Idempotente: si la empresa demo ya existe no hace nada. La contrasena de los usuarios demo se pasa
por parametro (variable DEV_ADMIN_PASSWORD); nunca se escribe en el codigo.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.company_service import create_company
from erp.modules.core.models import Company, CompanySettings, Membership, MembershipRole, Role, User
from erp.modules.core.schemas import CompanyCreate
from erp.modules.inventory.models import Warehouse
from erp.modules.masterdata.models import (
    CompanyCurrency,
    ExchangeRate,
    Partner,
    PartnerAddress,
    PartnerBankAccount,
    PartnerContact,
    PaymentMethod,
    PaymentTerm,
    PaymentTermLine,
    Product,
    ProductCategory,
    ProductTax,
    Tax,
    Uom,
    UomCategory,
)
from erp.seeds.reference import sync_reference_data
from erp.shared.context import RequestContext, set_ctx
from erp.shared.ids import uuid7
from erp.shared.passwords import hash_password, validate_password
from erp.shared.schemas import AddressIn

log = structlog.get_logger()
DEMO_TAX_ID = "B00000001"
DEMO_EMAIL_DOMAIN = "demo.erp.local"
USERS = [  # (email local, nombre, rol en la empresa 1)
    ("admin", "Alicia Admin", "Admin"),
    ("gerente", "Gonzalo Gerente", "Gerente"),
    ("ventas", "Valeria Ventas", "Ventas"),
    ("compras", "Carlos Compras", "Compras"),
    ("almacen", "Alberto Almacen", "Almacén"),
    ("contabilidad", "Constanza Contable", "Contabilidad"),
    ("rrhh", "Rosa RRHH", "RRHH"),
    ("empleado", "Emilio Empleado", "Empleado"),
]  # fmt: skip


def _ctx(db: Session, user_id: uuid.UUID | None, company_id: uuid.UUID | None) -> None:
    set_ctx(db, RequestContext(user_id=user_id, company_id=company_id, system=True, request_id="seed-dev"))


def seed_dev(db: Session, password: str) -> bool:
    """Devuelve True si ha sembrado, False si ya estaba sembrado."""
    validate_password(password, field="DEV_ADMIN_PASSWORD")
    sync_reference_data(db)
    db.flush()
    if db.execute(select(Company.id).where(Company.tax_id == DEMO_TAX_ID)).first():
        log.info("seed_dev_skipped", reason="ya existe la empresa demo")
        return False

    pw_hash = hash_password(password)
    _ctx(db, None, None)
    users: dict[str, User] = {}
    for local, name, _role in USERS:
        u = User(email=f"{local}@{DEMO_EMAIL_DOMAIN}", name=name, password_hash=pw_hash, is_active=True)
        db.add(u)
        users[local] = u
    db.flush()
    admin = users["admin"]
    _ctx(db, admin.id, None)

    addr = AddressIn(
        street="Calle Ficticia 1", city="Madrid", postal_code="28001", province="Madrid", country_code="ES"
    )
    c1 = create_company(
        db,
        CompanyCreate(legal_name="Demo Iberica S.L.", trade_name="Demo Iberica", tax_id=DEMO_TAX_ID, address=addr),
        admin.id,
    )
    c2 = create_company(
        db,
        CompanyCreate(
            legal_name="Ejemplo Norte S.A.", trade_name="Ejemplo Norte", tax_id="A00000002",
            address=AddressIn(street="Avenida Inventada 2", city="Bilbao", postal_code="48001", province="Bizkaia", country_code="ES"),
        ),
        admin.id,
    )  # fmt: skip

    # Membresias de la empresa 1 (el admin ya la tiene por create_company)
    _ctx(db, admin.id, c1.id)
    roles1 = {r.name: r for r in db.execute(select(Role).where(Role.company_id == c1.id)).scalars()}
    for local, _name, role in USERS[1:]:
        m = Membership(company_id=c1.id, user_id=users[local].id, is_default=True, is_active=True)
        db.add(m)
        db.flush()
        db.add(MembershipRole(company_id=c1.id, membership_id=m.id, role_id=roles1[role].id))
    # Gerente tambien opera en la empresa 2
    roles2 = {
        r.name: r
        for r in db.execute(select(Role).where(Role.company_id == c2.id).execution_options(skip_tenant=True)).scalars()
    }
    m2 = Membership(company_id=c2.id, user_id=users["gerente"].id, is_default=False, is_active=True)
    db.add(m2)
    db.flush()
    db.add(MembershipRole(company_id=c2.id, membership_id=m2.id, role_id=roles2["Gerente"].id))
    db.flush()

    _masters_company1(db, c1.id, admin.id, users["ventas"].id)
    _masters_company2(db, c2.id, admin.id)
    db.flush()
    log.info("seed_dev_done", companies=2, users=len(USERS))
    return True


def _masters_company1(db: Session, cid: uuid.UUID, admin_id: uuid.UUID, sales_id: uuid.UUID) -> None:
    _ctx(db, admin_id, cid)
    taxes: dict[str, Tax] = {}
    for key, name, rate, scope, acct in [
        ("iva21", "IVA 21%", "21", "sale", "477"), ("iva10", "IVA 10%", "10", "sale", "477"),
        ("iva4", "IVA 4%", "4", "sale", "477"), ("iva0", "IVA 0%", "0", "sale", "477"),
        ("re52", "Recargo de equivalencia 5,2%", "5.2", "sale", "477"),
        ("iva21s", "IVA soportado 21%", "21", "purchase", "472"), ("iva10s", "IVA soportado 10%", "10", "purchase", "472"),
        ("iva4s", "IVA soportado 4%", "4", "purchase", "472"), ("irpf15", "Retencion IRPF 15%", "-15", "purchase", "4751"),
    ]:  # fmt: skip
        tax = Tax(company_id=cid, name=name, rate=Decimal(rate), scope=scope, ledger_account_code=acct)
        db.add(tax)
        taxes[key] = tax

    uoms: dict[str, Uom] = {}
    for cat_name, items in [
        ("Unidad", [("UD", "Unidad", "1", "1", True), ("DOC", "Docena", "12", "1", False)]),
        ("Peso", [("KG", "Kilogramo", "1", "0.001", True), ("G", "Gramo", "0.001", "1", False)]),
        ("Tiempo", [("H", "Hora", "1", "0.25", True)]),
    ]:  # fmt: skip
        cat = UomCategory(id=uuid7(), company_id=cid, name=cat_name)
        db.add(cat)
        db.flush()
        for code, name, ratio, rounding, ref in items:
            u = Uom(
                company_id=cid,
                category_id=cat.id,
                code=code,
                name=name,
                ratio=Decimal(ratio),
                rounding=Decimal(rounding),
                is_reference=ref,
            )
            db.add(u)
            uoms[code] = u

    terms: dict[str, PaymentTerm] = {}
    for name, lines in [("Contado", [(100, 0)]), ("30 dias", [(100, 30)]), ("30/60 dias", [(50, 30), (50, 60)])]:
        t = PaymentTerm(id=uuid7(), company_id=cid, name=name, is_active=True)
        t.lines = [
            PaymentTermLine(id=uuid7(), company_id=cid, seq=i, percentage=Decimal(p), days=d)
            for i, (p, d) in enumerate(lines, 1)
        ]
        db.add(t)
        terms[name] = t
    methods = {}
    for code, name, kind in [
        ("EFE", "Efectivo", "cash"),
        ("TRF", "Transferencia", "transfer"),
        ("TAR", "Tarjeta", "card"),
    ]:
        m = PaymentMethod(company_id=cid, code=code, name=name, kind=kind)
        db.add(m)
        methods[code] = m

    wh1 = Warehouse(
        company_id=cid,
        code="CEN",
        name="Almacen Central",
        street="Poligono Industrial 5",
        city="Madrid",
        postal_code="28001",
        province="Madrid",
        country_code="ES",
    )
    db.add(wh1)
    db.add(
        Warehouse(
            company_id=cid,
            code="TIE",
            name="Tienda Barcelona",
            street="Carrer Inventat 7",
            city="Barcelona",
            postal_code="08001",
            province="Barcelona",
            country_code="ES",
        )
    )
    db.add(CompanyCurrency(company_id=cid, currency_code="USD", is_enabled=True))
    db.flush()
    db.add(ExchangeRate(company_id=cid, currency_code="USD", rate_date=date(2026, 12, 1), rate=Decimal("0.945")))

    s = db.get(CompanySettings, cid)
    assert s is not None
    s.tax_id_uniqueness = "block"
    s.default_warehouse_id = wh1.id
    s.default_payment_term_id = terms["30 dias"].id
    db.flush()

    def partner(
        code: str, name: str, tax_id: str, *, cust: bool, supp: bool, email: str, phone: str, **kw: Any
    ) -> Partner:
        p = Partner(
            id=uuid7(),
            company_id=cid,
            code=code,
            name=name,
            tax_id=tax_id,
            is_customer=cust,
            is_supplier=supp,
            email=email,
            phone=phone,
            **kw,
        )
        n = len(code)
        p.addresses = [
            PartnerAddress(
                id=uuid7(),
                company_id=cid,
                type="billing",
                label="Fiscal",
                street=f"Calle Ficticia {n * 10}",
                city="Madrid",
                postal_code="28001",
                province="Madrid",
                country_code="ES",
                is_default=True,
            )
        ]
        db.add(p)
        return p

    p1 = partner("C-00001", "Oficinas Mediterraneo S.L.", "B12345678", cust=True, supp=False, email="compras@oficinasmed.example", phone="+34 960 111 111",
                 trade_name="Oficinas Med", customer_payment_term_id=terms["30 dias"].id, customer_payment_method_id=methods["TRF"].id,
                 credit_limit=Decimal("20000"), salesperson_id=sales_id)  # fmt: skip
    partner("C-00002", "Clinica Dental Sol S.L.", "B23456789", cust=True, supp=False, email="admin@clinicasol.example", phone="+34 950 222 222",
            customer_payment_term_id=terms["30 dias"].id, customer_payment_method_id=methods["TRF"].id, credit_limit=Decimal("5000"), salesperson_id=sales_id)  # fmt: skip
    partner("C-00003", "Ana Ruiz Perez", "12345678Z", cust=True, supp=False, email="ana.ruiz@example.com", phone="+34 600 333 333",
            customer_payment_term_id=terms["Contado"].id, customer_payment_method_id=methods["EFE"].id, credit_limit=Decimal("0"), salesperson_id=sales_id)  # fmt: skip
    p4 = partner("P-00001", "Distribuciones Tech S.L.", "B34567890", cust=False, supp=True, email="pedidos@distech.example", phone="+34 910 444 444",
                 trade_name="DisTech", supplier_payment_term_id=terms["30 dias"].id, supplier_payment_method_id=methods["TRF"].id)  # fmt: skip
    partner("P-00002", "Papeleria Mayorista S.A.", "A45678901", cust=False, supp=True, email="ventas@papelmayor.example", phone="+34 910 555 555",
            supplier_payment_term_id=terms["30/60 dias"].id, supplier_payment_method_id=methods["TRF"].id)  # fmt: skip
    partner("T-00001", "Tecnoservicios Iberica S.A.", "A56789012", cust=True, supp=True, email="info@tecnoserv.example", phone="+34 910 666 666",
            customer_payment_term_id=terms["30 dias"].id, customer_payment_method_id=methods["TRF"].id,
            supplier_payment_term_id=terms["30 dias"].id, supplier_payment_method_id=methods["TRF"].id, credit_limit=Decimal("10000"), salesperson_id=sales_id)  # fmt: skip
    p1.addresses.append(
        PartnerAddress(
            id=uuid7(),
            company_id=cid,
            type="delivery",
            label="Almacen cliente",
            street="Poligono Sur 3",
            city="Valencia",
            postal_code="46001",
            province="Valencia",
            country_code="ES",
            is_default=True,
        )
    )
    p1.contacts = [
        PartnerContact(
            id=uuid7(),
            company_id=cid,
            name="Marta Lopez",
            role="Compras",
            email="marta@oficinasmed.example",
            phone="+34 960 111 112",
            is_primary=True,
        )
    ]
    p4.contacts = [
        PartnerContact(
            id=uuid7(),
            company_id=cid,
            name="Jorge Vidal",
            role="Comercial",
            email="jorge@distech.example",
            phone="+34 910 444 445",
            is_primary=True,
        )
    ]
    p4.bank_accounts = [
        PartnerBankAccount(
            id=uuid7(),
            company_id=cid,
            iban="ES9121000418450200051332",
            bic="CAIXESBBXXX",
            holder="Distribuciones Tech S.L.",
            is_default=True,
        )
    ]

    cats: dict[str, ProductCategory] = {}
    for key, name, parent in [
        ("inf", "Informatica", None),
        ("per", "Perifericos", "inf"),
        ("ofi", "Oficina", None),
        ("srv", "Servicios", None),
    ]:
        cid_ = uuid7()
        par = cats.get(parent) if parent else None
        c = ProductCategory(id=cid_, company_id=cid, parent_id=par.id if par else None, name=name,
                            path=f"{par.path if par else '/'}{cid_}/", depth=(par.depth + 1) if par else 1)  # fmt: skip
        db.add(c)
        cats[key] = c
    db.flush()

    for sku, name, typ, cat_key, uom, price, cost, barcode in [
        ("LAP-001", "Portatil 14 pulgadas", "storable", "inf", "UD", "749.00", "520.00", "8400000000017"),
        ("MON-001", "Monitor 24 pulgadas", "storable", "inf", "UD", "159.00", "105.00", "8400000000024"),
        ("TEC-001", "Teclado mecanico", "storable", "per", "UD", "49.90", "28.00", "8400000000031"),
        ("RAT-001", "Raton inalambrico", "storable", "per", "UD", "19.90", "9.50", "8400000000048"),
        ("PAP-A4", "Papel A4 (caja 5 resmas)", "storable", "ofi", "UD", "24.50", "15.00", None),
        ("SRV-INS", "Servicio de instalacion (hora)", "service", "srv", "H", "60.00", "0", None),
        ("TON-001", "Toner negro", "consumable", "ofi", "UD", "45.00", "30.00", None),
    ]:  # fmt: skip
        pr = Product(id=uuid7(), company_id=cid, sku=sku, name=name, type=typ, category_id=cats[cat_key].id, uom_id=uoms[uom].id,
                     sale_price=Decimal(price), standard_cost=Decimal(cost), barcode=barcode)  # fmt: skip
        pr.tax_links = [ProductTax(company_id=cid, tax_id=taxes["iva21"].id, scope="sale")]
        if typ != "service":
            pr.tax_links.append(ProductTax(company_id=cid, tax_id=taxes["iva21s"].id, scope="purchase"))
        db.add(pr)
    db.flush()


def _masters_company2(db: Session, cid: uuid.UUID, admin_id: uuid.UUID) -> None:
    _ctx(db, admin_id, cid)
    db.add(Tax(company_id=cid, name="IVA 21%", rate=Decimal(21), scope="sale"))
    cat = UomCategory(id=uuid7(), company_id=cid, name="Unidad")
    db.add(cat)
    db.flush()
    u = Uom(
        company_id=cid,
        category_id=cat.id,
        code="UD",
        name="Unidad",
        ratio=Decimal(1),
        rounding=Decimal(1),
        is_reference=True,
    )
    db.add(u)
    db.add(Warehouse(company_id=cid, code="PRIN", name="Almacen principal Norte"))
    # mismo NIF que un tercero de la empresa 1: permitido, la unicidad es por empresa (R-13/R-14)
    db.add(
        Partner(
            id=uuid7(),
            company_id=cid,
            code="C-00001",
            name="Oficinas Mediterraneo S.L.",
            tax_id="B12345678",
            is_customer=True,
        )
    )
    db.add(
        Partner(
            id=uuid7(), company_id=cid, code="C-00002", name="Cliente Norte S.L.", tax_id="B99999990", is_customer=True
        )
    )
    db.flush()
    db.add(
        Product(
            id=uuid7(),
            company_id=cid,
            sku="NRT-001",
            name="Producto demo Norte",
            type="storable",
            uom_id=u.id,
            sale_price=Decimal(30),
            standard_cost=Decimal(10),
        )
    )
