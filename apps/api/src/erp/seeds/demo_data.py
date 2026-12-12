"""Datos maestros ficticios del vivero demo "Vivero Los Andes S.A.S." (Bogotá, COP). Todo es inventado.

NIT, telefonos (rango 555), correos (.example) y nombres son ficticios; cualquier parecido con empresas reales es casual.
"""

from typing import NamedTuple

CATEGORIES = [
    "Plantas de interior",
    "Plantas de exterior",
    "Suculentas y cactus",
    "Frutales",
    "Orquídeas",
    "Macetas",
    "Sustratos y abonos",
    "Herramientas",
    "Servicios de paisajismo",
]

# (codigo, nombre, porcentaje, días) ; el primer plazo es el de por defecto
PAYMENT_TERMS = [("Contado", 0), ("30 días", 30), ("60 días", 60)]
PAYMENT_METHODS = [
    ("EFE", "Efectivo", "cash"),
    ("TRF", "Transferencia bancaria", "transfer"),
    ("TAR", "Tarjeta débito/crédito", "card"),
    ("PSE", "PSE / Nequi", "other"),
]
# clave -> (nombre venta, nombre compra, tasa)
TAXES = {
    "19": ("IVA 19%", "IVA soportado 19%", "19"),
    "5": ("IVA 5%", "IVA soportado 5%", "5"),
    "0": ("Exento (0%)", "Compra exenta (0%)", "0"),
}


class Product(NamedTuple):
    sku: str
    name: str
    type: str  # storable | service
    cat: str
    uom: str  # UD | BOLSA | KG | H
    price: int  # COP, sin IVA
    cost: int
    tax: str  # clave de TAXES
    supplier: str | None  # codigo de proveedor
    init_qty: int  # stock inicial a comprar (0 = no se compra nunca)
    desc: str = ""


# fmt: off
PRODUCTS: list[Product] = [
    # --- plantas de interior (Semillero El Retiro)
    Product("INT-001", "Monstera deliciosa maceta 25 cm", "storable", "Plantas de interior", "UD", 68000, 32000, "19", "P-00001", 30, "Hoja grande perforada. Luz indirecta, riego cada 7 días."),
    Product("INT-002", "Ficus lyrata (hoja de violín) 40 cm", "storable", "Plantas de interior", "UD", 120000, 62000, "19", "P-00001", 18, "Planta de porte alto para salas luminosas."),
    Product("INT-003", "Sansevieria trifasciata maceta 14 cm", "storable", "Plantas de interior", "UD", 28000, 12000, "19", "P-00001", 60, "Muy resistente, poca agua. Purifica el aire."),
    Product("INT-004", "Pothos dorado colgante maceta 12 cm", "storable", "Plantas de interior", "UD", 18000, 7500, "19", "P-00001", 70, "Enredadera de fácil cuidado."),
    Product("INT-005", "Calathea orbifolia maceta 17 cm", "storable", "Plantas de interior", "UD", 55000, 27000, "19", "P-00001", 25, "Requiere humedad alta y sombra."),
    Product("INT-006", "Philodendron Brasil maceta 14 cm", "storable", "Plantas de interior", "UD", 22000, 9000, "19", "P-00001", 45, "Hojas bicolor, crecimiento rápido."),
    Product("INT-007", "Zamioculca (ZZ) maceta 21 cm", "storable", "Plantas de interior", "UD", 58000, 28000, "19", "P-00001", 22, "Tolera poca luz y olvidos de riego."),
    Product("INT-008", "Helecho Boston maceta 17 cm", "storable", "Plantas de interior", "UD", 24000, 10500, "19", "P-00001", 35, "Ideal para colgar en espacios húmedos."),
    # --- plantas de exterior (Semillero El Retiro)
    Product("EXT-001", "Lavanda maceta 14 cm", "storable", "Plantas de exterior", "UD", 16000, 6500, "19", "P-00001", 80, "Aromática, pleno sol."),
    Product("EXT-002", "Hortensia azul maceta 21 cm", "storable", "Plantas de exterior", "UD", 42000, 20000, "19", "P-00001", 40, "Floración abundante en clima frío."),
    Product("EXT-003", "Buganvilia maceta 25 cm", "storable", "Plantas de exterior", "UD", 35000, 15000, "19", "P-00001", 50, "Trepadora de flor intensa, pleno sol."),
    Product("EXT-004", "Palma areca 1,2 m", "storable", "Plantas de exterior", "UD", 95000, 48000, "19", "P-00001", 24, "Palma ornamental para entradas y patios."),
    Product("EXT-005", "Jazmín del cabo maceta 21 cm", "storable", "Plantas de exterior", "UD", 28000, 12000, "19", "P-00001", 45, "Arbusto perfumado para setos."),
    Product("EXT-006", "Geranio maceta 14 cm", "storable", "Plantas de exterior", "UD", 12000, 5000, "19", "P-00001", 90, "Color todo el año en balcones."),
    Product("EXT-007", "Papiro (Cyperus) maceta 21 cm", "storable", "Plantas de exterior", "UD", 20000, 8000, "19", "P-00001", 30, "Planta acuática para estanques y fuentes."),
    # --- suculentas y cactus (Flores y Orquídeas del Valle)
    Product("SUC-001", "Echeveria elegans maceta 8 cm", "storable", "Suculentas y cactus", "UD", 8500, 3200, "19", "P-00002", 120, "Roseta azulada, riego escaso."),
    Product("SUC-002", "Aloe vera maceta 14 cm", "storable", "Suculentas y cactus", "UD", 18000, 7000, "19", "P-00002", 50, "Medicinal y ornamental."),
    Product("SUC-003", "Cactus bola de oro maceta 10 cm", "storable", "Suculentas y cactus", "UD", 12000, 4500, "19", "P-00002", 70, "Globular, espinas doradas."),
    Product("SUC-004", "Haworthia maceta 8 cm", "storable", "Suculentas y cactus", "UD", 9500, 3800, "19", "P-00002", 80, "Tolera semisombra."),
    Product("SUC-005", "Kit 6 suculentas mini", "storable", "Suculentas y cactus", "UD", 45000, 20000, "19", "P-00002", 14, "Seis variedades surtidas en macetas de 5 cm."),
    # --- frutales (Viveros La Ceiba) - plantas para siembra, exentas en esta demo
    Product("FRU-001", "Limón Tahití injertado 60 cm", "storable", "Frutales", "UD", 38000, 17000, "0", "P-00003", 35, "Produce desde el segundo año."),
    Product("FRU-002", "Mango injertado 80 cm", "storable", "Frutales", "UD", 45000, 20000, "0", "P-00003", 24, "Clima cálido y pleno sol."),
    Product("FRU-003", "Aguacate Hass injertado 80 cm", "storable", "Frutales", "UD", 55000, 26000, "0", "P-00003", 6, "Variedad Hass certificada."),
    Product("FRU-004", "Mora de Castilla bolsa 3 L", "storable", "Frutales", "UD", 14000, 6000, "0", "P-00003", 40, "Planta de clima frío para cerca viva."),
    # --- orquideas (Flores y Orquídeas del Valle)
    Product("ORQ-001", "Orquídea Phalaenopsis 2 varas", "storable", "Orquídeas", "UD", 75000, 38000, "19", "P-00002", 28, "Floración de 3 a 4 meses."),
    Product("ORQ-002", "Orquídea Cattleya", "storable", "Orquídeas", "UD", 85000, 42000, "19", "P-00002", 16, "Flor fragante, flor nacional."),
    Product("ORQ-003", "Orquídea Dendrobium nobile", "storable", "Orquídeas", "UD", 65000, 32000, "19", "P-00002", 0, "Agotada: pendiente de reposición por el proveedor."),
    # --- macetas (Cerámicas y Barro Artesanales)
    Product("MAC-001", "Maceta de barro N.° 14", "storable", "Macetas", "UD", 9000, 4200, "19", "P-00004", 150, "Barro cocido artesanal."),
    Product("MAC-002", "Maceta cerámica esmaltada 20 cm", "storable", "Macetas", "UD", 38000, 19000, "19", "P-00004", 60, "Esmaltada en verde, azul o blanco."),
    Product("MAC-003", "Maceta plastica colgante 20 cm", "storable", "Macetas", "UD", 12000, 5500, "19", "P-00004", 90, "Con gancho y plato."),
    Product("MAC-004", "Jardinera rectangular 60 cm", "storable", "Macetas", "UD", 48000, 24000, "19", "P-00004", 35, "Para balcones y terrazas."),
    Product("MAC-005", "Plato para maceta 20 cm", "storable", "Macetas", "UD", 6500, 2800, "19", "P-00004", 120, "Plato de barro."),
    # --- sustratos y abonos (AgroInsumos del Centro) - IVA 5%
    Product("SUS-001", "Tierra negra abonada bolsa 10 kg", "storable", "Sustratos y abonos", "BOLSA", 14000, 7000, "5", "P-00005", 120, "Mezcla de tierra y compost."),
    Product("SUS-002", "Sustrato para orquideas (corteza) bolsa 5 L", "storable", "Sustratos y abonos", "BOLSA", 22000, 11000, "5", "P-00005", 40, "Corteza de pino calibrada."),
    Product("SUS-003", "Humus de lombriz a granel", "storable", "Sustratos y abonos", "KG", 4500, 2200, "5", "P-00005", 400, "Venta por kilogramo."),
    Product("SUS-004", "Fertilizante 10-30-10 bolsa 1 kg", "storable", "Sustratos y abonos", "BOLSA", 16000, 8500, "5", "P-00005", 80, "Para enraizamiento y floración."),
    Product("SUS-005", "Perlita agrícola bolsa 3 L", "storable", "Sustratos y abonos", "BOLSA", 12500, 6000, "5", "P-00005", 50, "Mejora el drenaje del sustrato."),
    # --- herramientas (Herramientas Agrícolas Ferrero)
    Product("HER-001", "Tijera de podar", "storable", "Herramientas", "UD", 42000, 22000, "19", "P-00006", 25, "Acero con mango antideslizante."),
    Product("HER-002", "Pala de mano de jardinería", "storable", "Herramientas", "UD", 18000, 8500, "19", "P-00006", 30, "Hoja de acero inoxidable."),
    Product("HER-003", "Regadera 5 L", "storable", "Herramientas", "UD", 24000, 11500, "19", "P-00006", 28, "Plástico reforzado con roseta."),
    Product("HER-004", "Atomizador 1 L", "storable", "Herramientas", "UD", 9500, 4000, "19", "P-00006", 40, "Para fungicidas y humedad foliar."),
    # --- servicios de paisajismo
    Product("SRV-001", "Diseño de jardín (proyecto)", "service", "Servicios de paisajismo", "UD", 650000, 0, "19", None, 0, "Visita, planos y propuesta de especies."),
    Product("SRV-002", "Mantenimiento de jardín (hora)", "service", "Servicios de paisajismo", "H", 45000, 0, "19", None, 0, "Cuadrilla de jardinería, por hora."),
    Product("SRV-003", "Instalación de jardín vertical", "service", "Servicios de paisajismo", "UD", 380000, 0, "19", None, 0, "Estructura, riego y plantas aparte."),
    Product("SRV-004", "Poda y fertilizacion (hora)", "service", "Servicios de paisajismo", "H", 50000, 0, "19", None, 0, "Poda de formación y abonado."),
]
# fmt: on

WAREHOUSES = [
    ("INV", "Invernadero principal", "Carrera 100 # 18-50, Fontibón", "110931"),
    ("PDV", "Punto de venta", "Calle 85 # 15-20, Chicó", "110221"),
]


class Partner(NamedTuple):
    code: str
    name: str
    kind: str  # persona | empresa
    tax_id: str
    email: str
    phone: str
    street: str
    zip_: str
    term: str  # condicion de pago
    method: str  # codigo del metodo de pago
    credit: int = 0
    contact: str | None = None
    salesperson: int = 0  # indice de vendedor (0/1)
    city: str = "Bogotá"
    province: str = "Bogotá D.C."


# fmt: off
CUSTOMERS: list[Partner] = [
    Partner("C-00001", "Conjunto Residencial Los Cedros P.H.", "empresa", "900.000.101-1", "administracion@loscedros.example", "+57 601 555 0101", "Carrera 15 # 127-40", "110121", "30 días", "TRF", 20000000, "Marta Lucía Caro"),
    Partner("C-00002", "Conjunto Residencial Torres del Parque P.H.", "empresa", "900.000.102-2", "admin@torresdelparque.example", "+57 601 555 0102", "Calle 26 # 5-30", "110311", "60 días", "TRF", 30000000, "Jorge Iván Rueda"),
    Partner("C-00003", "Restaurante La Hacienda Verde S.A.S.", "empresa", "900.000.103-3", "compras@haciendaverde.example", "+57 601 555 0103", "Carrera 7 # 72-10", "110231", "30 días", "TRF", 8000000, "Sandra Milena Pardo"),
    Partner("C-00004", "Restaurante Sabor Andino S.A.S.", "empresa", "900.000.104-4", "gerencia@saborandino.example", "+57 601 555 0104", "Calle 116 # 18-25", "110111", "30 días", "PSE", 6000000, "Felipe Ortiz"),
    Partner("C-00005", "Constructora Altos del Norte S.A.S.", "empresa", "900.000.105-5", "obras@altosdelnorte.example", "+57 601 555 0105", "Autopista Norte # 190-50", "110121", "60 días", "TRF", 60000000, "Ing. Diana Carolina Vega", 1),
    Partner("C-00006", "Constructora Bosques de Suba Ltda.", "empresa", "900.000.106-6", "contabilidad@bosquesdesuba.example", "+57 601 555 0106", "Avenida Suba # 115-60", "111111", "60 días", "TRF", 40000000, "Ing. Hernán Duarte", 1),
    Partner("C-00007", "Hotel Boutique Casa Teusaquillo S.A.S.", "empresa", "900.000.107-7", "reservas@casateusaquillo.example", "+57 601 555 0107", "Carrera 17 # 39-22", "110111", "30 días", "TRF", 10000000, "Natalia Beltrán"),
    Partner("C-00008", "Clínica Veterinaria Mi Mascota S.A.S.", "empresa", "900.000.108-8", "info@mimascota.example", "+57 601 555 0108", "Calle 134 # 9-51", "110121", "30 días", "TRF", 5000000, "Dr. Camilo Acosta"),
    Partner("C-00009", "Paula Andrea Ramírez Gómez", "persona", "1.000.000.109", "paula.ramirez@example.com", "+57 300 555 0109", "Carrera 11 # 93-15", "110221", "Contado", "TAR"),
    Partner("C-00010", "Carlos Eduardo Mendoza Rojas", "persona", "1.000.000.110", "carlos.mendoza@example.com", "+57 310 555 0110", "Calle 63 # 24-30", "111321", "Contado", "EFE"),
    Partner("C-00011", "Laura Marcela Sánchez Pineda", "persona", "1.000.000.111", "laura.sanchez@example.com", "+57 315 555 0111", "Transversal 20 # 50-12", "111311", "Contado", "PSE"),
    Partner("C-00012", "Fundación Verde Esperanza", "empresa", "900.000.112-2", "contacto@verdeesperanza.example", "+57 601 555 0112", "Calle 45 # 13-20", "111311", "30 días", "TRF", 4000000, "Rosa Elena Quintero"),
]

SUPPLIERS: list[Partner] = [
    Partner("P-00001", "Semillero El Retiro S.A.S.", "empresa", "900.000.201-1", "ventas@semilleroelretiro.example", "+57 604 555 0201", "Vereda Pantanillo, Km 4", "054040", "30 días", "TRF", city="Rionegro", province="Antioquia", contact="Alberto Giraldo"),
    Partner("P-00002", "Flores y Orquídeas del Valle S.A.S.", "empresa", "900.000.202-2", "pedidos@floresorquideas.example", "+57 602 555 0202", "Vía Cali - Jamundí, Km 6", "760001", "30 días", "TRF", city="Cali", province="Valle del Cauca", contact="Luisa Fernanda Cuero"),
    Partner("P-00003", "Viveros La Ceiba Ltda.", "empresa", "900.000.203-3", "comercial@laceiba.example", "+57 608 555 0203", "Km 12 Vía Ibagué - Espinal", "730001", "60 días", "TRF", city="Ibagué", province="Tolima", contact="Ramiro Vargas"),
    Partner("P-00004", "Cerámicas y Barro Artesanales S.A.S.", "empresa", "900.000.204-4", "taller@cerámicasbarro.example", "+57 608 555 0204", "Vereda Gambita, R958", "154001", "Contado", "TRF", city="Ráquira", province="Boyacá", contact="Dora Alicia Pinzón"),
    Partner("P-00005", "AgroInsumos del Centro S.A.S.", "empresa", "900.000.205-5", "ventas@agroinsumoscentro.example", "+57 601 555 0205", "Calle 13 # 68-40", "111611", "30 días", "TRF", contact="William Torres"),
    Partner("P-00006", "Herramientas Agrícolas Ferrero Ltda.", "empresa", "900.000.206-6", "pedidos@ferrerohr.example", "+57 601 555 0206", "Carrera 30 # 12-20", "111611", "60 días", "TRF", contact="Gloria Patricia Mora"),
]
# fmt: on

SALESPEOPLE = [("Camila Torres", "camila.torres@vivero.invalid"), ("Andrés Gómez", "andres.gomez@vivero.invalid")]
