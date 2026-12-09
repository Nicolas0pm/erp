> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Especificación de requisitos

Versión 0.1 · 2026-12-08

## 1. Visión

ERP web, en español, para una PyME genérica de comercio/distribución con algunos servicios. Integra en una sola aplicación: ventas, compras, inventario, contabilidad, tesorería, RRHH, CRM e informes, sobre una base de datos real y persistente.

Problema que resuelve: evitar hojas de cálculo y herramientas sueltas, con datos duplicados y sin trazabilidad entre un pedido, su entrega, su factura, su cobro y su asiento contable.

Principios:
- Un dato se introduce una sola vez y fluye entre módulos (documento origen → documento destino).
- Todo movimiento de stock o dinero es trazable hasta el documento que lo originó.
- Multiempresa opcional: la misma instalación puede gestionar una o varias empresas con datos aislados.
- Proyecto personal sin cliente concreto: no hay fecha ni presupuesto; el coste de ejecución debe ser cero (ver RNF-DEP).

### Supuestos generales
- S-01: Una empresa con un solo país fiscal por empresa; los impuestos son configurables (tipo IVA/IGIC/similar), sin localización fiscal oficial (sin SII, TicketBAI, Facturae, etc.).
- S-02: Idioma de la interfaz: español; la estructura permite añadir otros (RNF-I18N).
- S-03: Moneda base por empresa; se admiten otras monedas con tipo de cambio manual.
- S-04: Uso en navegador de escritorio y tablet; móvil solo consulta y aprobaciones.
- S-05: Volumen objetivo: hasta 20 usuarios concurrentes, 50.000 productos, 200.000 documentos/año por empresa.
- S-10: Restricción del usuario: todo debe ser gratuito (código abierto o plan gratuito). Ver RNF-DEP-001 y ADR-025.
- S-11: Retención de auditoría: 12 meses en la base de datos; lo anterior se exporta comprimido a almacenamiento gratuito (RC-11, ADR-026). Sustituye al requisito previo de 5 años en línea, incompatible con el límite de 1 GB del plan gratuito de la BD.

## 2. Alcance

### Dentro del alcance
Módulos: Núcleo, Maestros, Ventas, Compras, Inventario, Contabilidad, Tesorería, RRHH, CRM, Proyectos/servicios (opcional), Informes y dashboard. Detalle en la sección 5.

### Fuera de alcance (explícito)
- Fabricación/MRP, listas de materiales, planificación de producción.
- TPV táctil/venta en mostrador con hardware (impresoras fiscales, cajones).
- E-commerce / tienda online y sincronización con marketplaces.
- Facturación electrónica oficial y envíos a administraciones tributarias.
- Cálculo legal completo de nóminas, cotizaciones y retenciones por país (solo nómina básica configurable).
- Consolidación contable multiempresa con eliminaciones intragrupo (fase futura).
- Aplicación móvil nativa; app de fichaje con geolocalización.
- Integraciones bancarias en línea (PSD2); solo importación de ficheros.
- Gestión de activos fijos/amortizaciones (futuro).
- Business intelligence avanzado (cubos OLAP, ML).

## 3. Roles de usuario

| Rol | Descripción |
|---|---|
| Admin | Configura sistema, empresas, usuarios y permisos. Acceso total. |
| Gerente | Visión global, aprobaciones, informes. Sin administración técnica. |
| Ventas | Clientes, presupuestos, pedidos, albaranes, facturas de venta, CRM. |
| Compras | Proveedores, solicitudes, órdenes, recepciones, facturas de proveedor. |
| Almacén | Stock, recepciones, entregas, transferencias, ajustes. |
| Contabilidad | Asientos, plan de cuentas, impuestos, tesorería, cierres. |
| RRHH | Empleados, departamentos, ausencias, nóminas. |
| Empleado | Autoservicio: su ficha, solicitar ausencias, ver sus nóminas. |

Un usuario puede tener varios roles y, con multiempresa, roles distintos por empresa.

### Matriz de permisos (alto nivel)

L = lectura, E = crear/editar, A = aprobar/confirmar/anular, — = sin acceso, * = solo sus propios datos.

| Área | Admin | Gerente | Ventas | Compras | Almacén | Contab. | RRHH | Empleado |
|---|---|---|---|---|---|---|---|---|
| Usuarios, roles, configuración | LEA | L | — | — | — | — | — | — |
| Maestros: clientes | LEA | L | LE | L | L | L | — | — |
| Maestros: proveedores | LEA | L | L | LE | L | L | — | — |
| Maestros: productos/categorías | LEA | L | L | LE | LE | L | — | — |
| Maestros: impuestos/monedas/unidades | LEA | L | L | L | L | LEA | — | — |
| Ventas | LEA | LEA | LEA | — | LEA (solo albaranes) | L | — | — |
| Compras | LEA | LEA | — | LEA | LEA (solo recepciones) | L | — | — |
| Inventario | LEA | LA (aprueba ajustes) | L (incl. listar almacenes) | L | LEA | L | — | — |
| Contabilidad | LEA | L | — | — | — | LEA | — | — |
| Tesorería | LEA | L | E (solo registrar cobros) | E (solo registrar pagos) | — | LEA | — | — |
| Ver coste de producto | Sí | Sí | — | Sí | Sí | Sí | — | — |
| RRHH (datos de empleados) | LEA | L | — | — | — | — | LEA | L* |
| Nóminas | LEA | L | — | — | — | L | LEA | L* |
| Ausencias | LEA | LA | — | — | — | — | LEA | LE* |
| CRM | LEA | LEA | LEA | — | — | — | — | — |
| Proyectos | LEA | LEA | LE | — | — | L | — | LE* (partes de horas) |
| Informes y dashboard | LEA | LEA | L (ventas/CRM) | L (compras) | L (stock) | L (finanzas) | L (RRHH) | — |
| Auditoría | L | L | — | — | — | — | — | — |

Los permisos finos (por acción y por módulo) se configuran en RF-NUC-003.

Decisiones del usuario (2026-12-08, ver `08-revision-coherencia.md` §5bis):
- RC-13: Almacén crea y valida albaranes de venta y recepciones de compra; la matriz sigue ADR-008 y el seed de roles. El coste del producto es un permiso aparte (`masterdata.product.view_cost`); lo tienen los roles marcados en la fila "Ver coste de producto". Gerente aprueba ajustes de inventario. La exportación de usuarios exige `core.user.export` y el dashboard `reporting.dashboard.view`.
- RC-14: Ventas registra los cobros y Compras registra los pagos (solo `create`; conciliar y anular siguen en Contabilidad y Admin).

## 4. Convenciones

- Identificadores: `RF-<MÓDULO>-NNN`. Módulos: NUC, MAE, VEN, COM, INV, CON, TES, RRH, CRM, PRY, INF.
- Prioridad MoSCoW: **M** Must (imprescindible), **S** Should (importante), **C** Could (deseable), **W** Won't ahora (futuro).
- Fase: 1 = MVP, 2, 3, 4 (ver sección 8).
- Los criterios de aceptación detallados de cada RF se redactarán (Dado/Cuando/Entonces) antes de construir el módulo; aquí se fijan los comportamientos verificables.

## 5. Requisitos funcionales por módulo

### 5.1 Núcleo

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-NUC-001 | Autenticación con correo y contraseña; bloqueo temporal tras 5 intentos fallidos consecutivos. | M | 1 |
| RF-NUC-002 | Gestión de usuarios: alta, edición, desactivación (no borrado si tiene historial), restablecer contraseña. | M | 1 |
| RF-NUC-003 | Roles y permisos: roles predefinidos (sección 3) y permisos por módulo y acción (ver, crear, editar, aprobar, anular, exportar). El admin puede crear roles personalizados. | M | 1 |
| RF-NUC-004 | Datos de empresa: razón social, identificador fiscal, dirección, logo, moneda base, ejercicio fiscal. | M | 1 |
| RF-NUC-005 | Multiempresa: crear varias empresas; cada usuario accede solo a las asignadas; los datos de una empresa nunca son visibles desde otra. Con una sola empresa, el selector no se muestra. | S | 2 |
| RF-NUC-006 | Configuración: numeración de documentos por serie y ejercicio (p. ej. FV-2026-0001), sin saltos ni duplicados. | M | 1 |
| RF-NUC-007 | Configuración: formatos de fecha, número y moneda; zona horaria; condiciones de pago predefinidas. | S | 1 |
| RF-NUC-008 | Auditoría: registrar quién, cuándo, qué entidad y valores anterior/nuevo en cada creación, modificación, anulación y cambio de estado de datos de negocio. | M | 1 |
| RF-NUC-009 | Consulta de auditoría con filtros (usuario, entidad, fecha, acción); registros no editables ni borrables desde la aplicación. | M | 1 |
| RF-NUC-010 | Cambio de contraseña propio y recuperación por correo con enlace de un solo uso y caducidad de 1 h. | S | 1 |
| RF-NUC-011 | Autenticación en dos pasos (TOTP) opcional por usuario; obligatoria configurable por rol. | C | 3 |
| RF-NUC-012 | Adjuntos: subir archivos (PDF, imágenes) a cualquier documento, con límite de tamaño configurable (por defecto 10 MB). | S | 2 |
| RF-NUC-013 | Notificaciones internas (aprobaciones pendientes, stock mínimo, vencimientos). | C | 3 |
| RF-NUC-014 | Importación y exportación CSV de maestros (clientes, proveedores, productos) con informe de errores por fila. | S | 2 |
| RF-NUC-015 | Búsqueda global por número de documento, nombre de tercero o código de producto. | C | 3 |

### 5.2 Maestros

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-MAE-001 | Clientes: código, nombre/razón social, identificador fiscal, direcciones (fiscal y de entrega, varias), contactos, condiciones de pago, tarifa, moneda, límite de crédito, estado activo. | M | 1 |
| RF-MAE-002 | Proveedores: mismos campos relevantes que clientes, más datos bancarios. | M | 1 |
| RF-MAE-003 | Validación de unicidad del identificador fiscal por empresa (aviso o bloqueo configurable). | S | 1 |
| RF-MAE-004 | Productos y servicios: código (SKU), nombre, descripción, tipo (almacenable, consumible, servicio), categoría, unidad, impuestos de venta y compra, precio de venta, coste, código de barras, estado, imagen. | M | 1 |
| RF-MAE-005 | Categorías de producto jerárquicas (al menos 3 niveles). | M | 1 |
| RF-MAE-006 | Unidades de medida y conversiones entre unidades de la misma magnitud (p. ej. caja = 12 uds). | M | 1 |
| RF-MAE-007 | Impuestos: nombre, tipo (porcentaje), tasa, ámbito (venta/compra), cuenta contable asociada, vigencia. | M | 1 |
| RF-MAE-008 | Monedas: código ISO, símbolo, decimales; tipo de cambio manual con fecha de vigencia. | M | 1 |
| RF-MAE-009 | Tarifas de precios: listas con precio por producto y vigencia; asignables a clientes. | S | 2 |
| RF-MAE-010 | Variantes de producto (talla, color) con atributos. | C | 4 |
| RF-MAE-011 | Proveedores por producto: precio y plazo de entrega por proveedor. | S | 2 |
| RF-MAE-012 | Condiciones y métodos de pago (efectivo, transferencia, tarjeta, pagaré) configurables, con vencimientos múltiples (p. ej. 30/60 días). | M | 1 |
| RF-MAE-013 | Un registro maestro con documentos asociados no puede borrarse, solo desactivarse. | M | 1 |

### 5.3 Ventas

Estados de documento: Borrador → Confirmado → (Entregado/Facturado) → Cerrado, y Anulado.

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-VEN-001 | Presupuesto: cliente, líneas (producto, cantidad, precio, descuento %, impuesto), validez, totales con desglose de impuestos. | M | 1 |
| RF-VEN-002 | Estados de presupuesto: borrador, enviado, aceptado, rechazado, caducado. | S | 1 |
| RF-VEN-003 | Convertir presupuesto aceptado en pedido copiando líneas y conservando el vínculo al origen. | M | 1 |
| RF-VEN-004 | Pedido de venta: confirmación, reserva de stock disponible, fecha de entrega prometida. | M | 1 |
| RF-VEN-005 | Comprobar límite de crédito del cliente al confirmar pedido; si se supera, requiere aprobación de Gerente. | S | 2 |
| RF-VEN-006 | Albarán/entrega desde un pedido, con entregas parciales; al validar descuenta stock. | M | 1 |
| RF-VEN-007 | Factura de venta desde pedido o albarán(es), incluidas facturas parciales y agrupación de varios albaranes del mismo cliente. | M | 1 |
| RF-VEN-008 | Factura de venta directa (sin pedido), incluyendo líneas de servicio. | M | 1 |
| RF-VEN-009 | Una factura confirmada recibe número definitivo, es inmutable y solo se corrige con factura rectificativa/abono. | M | 1 |
| RF-VEN-010 | Devolución de cliente: desde albarán/factura, con reingreso a stock opcional y nota de crédito. | M | 2 |
| RF-VEN-011 | Generar PDF de presupuesto, pedido, albarán y factura con logo y datos de empresa. | M | 1 |
| RF-VEN-012 | Envío del PDF por correo desde la aplicación. | C | 3 |
| RF-VEN-013 | Descuentos por línea y por documento; precio tomado de la tarifa del cliente, editable con permiso. | S | 2 |
| RF-VEN-014 | Facturas recurrentes (servicios periódicos) con periodicidad configurable. | C | 4 |
| RF-VEN-015 | Seguimiento del estado de cobro de cada factura: pendiente, parcial, cobrada, vencida. | M | 1 |
| RF-VEN-016 | Documentos de venta en moneda distinta de la base con tipo de cambio fijado en el documento. | S | 2 |
| RF-VEN-017 | Comisiones de vendedor por venta. | W | — |
| RF-VEN-018 | Listados de documentos con filtros (estado, cliente, fechas, importe) y exportación CSV. | M | 1 |

### 5.4 Compras

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-COM-001 | Solicitud de compra interna con líneas, solicitante y motivo; estados borrador, pendiente de aprobación, aprobada, rechazada. | S | 2 |
| RF-COM-002 | Orden de compra: proveedor, líneas, fecha esperada, condiciones; estados borrador, confirmada, recibida parcial/total, cerrada, anulada. | M | 1 |
| RF-COM-003 | Generar orden de compra desde solicitudes aprobadas y/o desde productos bajo stock mínimo. | S | 2 |
| RF-COM-004 | Aprobación obligatoria de órdenes que superen un importe configurable. | S | 2 |
| RF-COM-005 | Recepción de mercancía vinculada a la orden, con recepciones parciales; al validar incrementa stock y actualiza coste medio. | M | 1 |
| RF-COM-006 | Factura de proveedor: registro con número del proveedor, fecha, vencimiento y líneas; creable desde orden/recepción. | M | 1 |
| RF-COM-007 | Control de tres vías: aviso cuando cantidad o precio facturado difiere de lo pedido/recibido más allá de una tolerancia configurable. | S | 2 |
| RF-COM-008 | Impedir registrar dos facturas con el mismo número para el mismo proveedor. | M | 1 |
| RF-COM-009 | Devolución a proveedor con salida de stock y nota de crédito. | S | 2 |
| RF-COM-010 | PDF de orden de compra y envío por correo al proveedor. | S | 2 |
| RF-COM-011 | Seguimiento del estado de pago de cada factura de proveedor. | M | 1 |
| RF-COM-012 | Solicitud de cotizaciones a varios proveedores y comparación. | W | — |

### 5.5 Inventario

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-INV-001 | Almacenes: crear varios por empresa, con código, nombre y dirección. | M | 1 |
| RF-INV-002 | Ubicaciones dentro de un almacén (jerárquicas, p. ej. pasillo/estante). | S | 2 |
| RF-INV-003 | Movimientos de stock inmutables: tipo (entrada compra, salida venta, transferencia, ajuste, devolución), producto, cantidad, almacén/ubicación, fecha, documento origen y usuario. | M | 1 |
| RF-INV-004 | El stock actual por producto y almacén se obtiene de los movimientos y coincide con su suma en todo momento. | M | 1 |
| RF-INV-005 | Consulta de stock: existencias, reservado, disponible (existencias − reservado) y pendiente de recibir, por producto y almacén. | M | 1 |
| RF-INV-006 | Kardex: historial de movimientos de un producto con saldo acumulado. | M | 1 |
| RF-INV-007 | Ajustes de inventario con motivo obligatorio; requieren permiso de aprobación. | M | 1 |
| RF-INV-008 | Transferencias entre almacenes con estados borrador, en tránsito, recibida. | S | 2 |
| RF-INV-009 | Valoración por coste medio ponderado: recalcular en cada entrada; las salidas se valoran al coste medio vigente. | M | 1 |
| RF-INV-010 | Informe de valoración de inventario a una fecha, por producto y almacén. | S | 2 |
| RF-INV-011 | Stock mínimo y máximo por producto/almacén; alerta cuando el disponible cae bajo el mínimo. | S | 2 |
| RF-INV-012 | Impedir stock negativo salvo configuración explícita por almacén. | M | 1 |
| RF-INV-013 | Trazabilidad por lotes (con caducidad) activable por producto; las salidas proponen el lote que caduca antes. | C | 4 |
| RF-INV-014 | Trazabilidad por número de serie activable por producto. | C | 4 |
| RF-INV-015 | Inventario físico: hoja de conteo, comparación con teórico y generación de ajustes. | S | 3 |
| RF-INV-016 | Valoración FIFO. | W | — |
| RF-INV-017 | Lectura de código de barras en pantallas de recepción, entrega y conteo (lector tipo teclado). | C | 3 |

### 5.6 Contabilidad

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-CON-001 | Plan de cuentas jerárquico editable por empresa, con plantilla inicial genérica; tipos: activo, pasivo, patrimonio, ingreso, gasto. | M | 2 |
| RF-CON-002 | Ejercicios y periodos contables (mensuales); estados abierto/cerrado. | M | 2 |
| RF-CON-003 | Asiento manual: fecha, diario, líneas debe/haber; no se puede confirmar si debe ≠ haber. | M | 2 |
| RF-CON-004 | Asiento automático al confirmar factura de venta (cliente, ingresos, impuestos repercutidos). | M | 2 |
| RF-CON-005 | Asiento automático al confirmar factura de proveedor (gasto/existencias, impuestos soportados, proveedor). | M | 2 |
| RF-CON-006 | Asientos automáticos de cobros y pagos (tesorería contra cliente/proveedor). | M | 2 |
| RF-CON-007 | Asientos automáticos de movimientos de inventario valorados (entrada/salida de existencias, coste de ventas), configurable. | S | 3 |
| RF-CON-008 | Configuración de cuentas por defecto (clientes, proveedores, ventas, compras, impuestos, existencias, bancos) y por producto/categoría. | M | 2 |
| RF-CON-009 | Libro diario: asientos por fecha y diario, con filtros y exportación CSV. | M | 2 |
| RF-CON-010 | Libro mayor por cuenta con saldo acumulado y filtro de fechas. | M | 2 |
| RF-CON-011 | Balance de sumas y saldos a una fecha. | M | 2 |
| RF-CON-012 | Balance de situación y cuenta de pérdidas y ganancias del periodo, con comparación con el periodo anterior. | M | 2 |
| RF-CON-013 | Liquidación de impuestos: base e importe de impuestos repercutidos y soportados por periodo y tasa. | M | 2 |
| RF-CON-014 | Un asiento confirmado es inmutable; se corrige con asiento de reversión. Trazabilidad al documento origen en ambas direcciones. | M | 2 |
| RF-CON-015 | Cierre de periodo: impide crear o modificar asientos con fecha en periodo cerrado; reapertura solo con permiso explícito y registro en auditoría. | M | 2 |
| RF-CON-016 | Cierre de ejercicio: asiento de regularización y apertura del siguiente con saldos. | S | 3 |
| RF-CON-017 | Diferencias de cambio en cobros/pagos en moneda extranjera. | C | 4 |
| RF-CON-018 | Presupuestos contables y desviaciones. | W | — |
| RF-CON-019 | Activos fijos y amortizaciones. | W | — |

### 5.7 Tesorería

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-TES-001 | Cuentas bancarias y de caja por empresa: nombre, IBAN/identificador, moneda, cuenta contable. | M | 2 |
| RF-TES-002 | Registrar cobro contra una o varias facturas de venta, con importe parcial; actualiza estado de cobro. | M | 2 |
| RF-TES-003 | Registrar pago contra una o varias facturas de proveedor, con importe parcial; actualiza estado de pago. | M | 2 |
| RF-TES-004 | No se admite un cobro/pago que exceda el pendiente de las facturas salvo como anticipo explícito. | M | 2 |
| RF-TES-005 | Vencimientos: listado de cobros y pagos pendientes por fecha, con resaltado de vencidos. | M | 2 |
| RF-TES-006 | Movimientos bancarios: importación de extracto en CSV con mapeo de columnas. | S | 2 |
| RF-TES-007 | Conciliación básica: emparejar movimientos de extracto con cobros/pagos (manual y sugerencia por importe y fecha); estado conciliado/pendiente. | S | 2 |
| RF-TES-008 | Previsión de tesorería a 90 días a partir de vencimientos. | C | 3 |
| RF-TES-009 | Antigüedad de saldos (clientes y proveedores) por tramos 0-30, 31-60, 61-90, >90 días. | S | 2 |
| RF-TES-010 | Anulación de cobro/pago con contraasiento y reapertura del estado de la factura. | M | 2 |
| RF-TES-011 | Remesas/ficheros de pago SEPA. | W | — |

### 5.8 RRHH

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-RRH-001 | Empleados: datos personales, identificador, contacto, puesto, departamento, fecha de alta/baja, tipo de contrato, responsable, usuario asociado opcional. | M | 3 |
| RF-RRH-002 | Departamentos jerárquicos con responsable. | M | 3 |
| RF-RRH-003 | Datos sensibles (salario, cuenta bancaria, documentos) visibles solo para RRHH y el propio empleado. | M | 3 |
| RF-RRH-004 | Tipos de ausencia configurables (vacaciones, enfermedad, permiso) con días anuales asignados. | M | 3 |
| RF-RRH-005 | El empleado solicita ausencia; su responsable la aprueba o rechaza; el saldo de días se actualiza. | M | 3 |
| RF-RRH-006 | Calendario de ausencias por departamento y detección de solapes. | S | 3 |
| RF-RRH-007 | Nómina básica: periodo, empleado, conceptos devengados y deducciones configurables, neto a pagar, estado borrador/validada/pagada. | S | 3 |
| RF-RRH-008 | Generar PDF de nómina; el empleado solo ve las suyas. | S | 3 |
| RF-RRH-009 | Asiento contable de nómina y pago vía tesorería. | C | 4 |
| RF-RRH-010 | Fichaje de entrada/salida y resumen de horas. | C | 4 |
| RF-RRH-011 | Documentos del empleado (contrato, DNI) con adjuntos. | C | 4 |
| RF-RRH-012 | Cálculo legal de cotizaciones, retenciones y finiquitos. | W | — |

### 5.9 CRM básico

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-CRM-001 | Leads: nombre, empresa, contacto, origen, estado (nuevo, contactado, calificado, descartado), responsable. | S | 3 |
| RF-CRM-002 | Oportunidades: lead o cliente, importe estimado, probabilidad, fecha de cierre prevista, etapa. | S | 3 |
| RF-CRM-003 | Etapas del embudo configurables y vista tablero (kanban) con cambio de etapa. | S | 3 |
| RF-CRM-004 | Convertir lead en cliente (y contacto) sin reescribir datos. | S | 3 |
| RF-CRM-005 | Crear presupuesto desde una oportunidad; oportunidad ganada al aceptarse. | S | 3 |
| RF-CRM-006 | Actividades (llamada, reunión, tarea, correo) con fecha, responsable y estado, vinculadas a lead/oportunidad/cliente. | S | 3 |
| RF-CRM-007 | Vista "mis actividades pendientes" y vencidas. | S | 3 |
| RF-CRM-008 | Informe de embudo: nº e importe por etapa y tasa de conversión. | C | 3 |
| RF-CRM-009 | Automatización de campañas de correo. | W | — |

### 5.10 Proyectos/servicios (opcional)

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-PRY-001 | Proyectos: nombre, cliente, responsable, fechas, estado, presupuesto de horas/importe. | C | 4 |
| RF-PRY-002 | Tareas por proyecto con responsable, estado y horas estimadas. | C | 4 |
| RF-PRY-003 | Partes de horas por empleado y tarea. | C | 4 |
| RF-PRY-004 | Facturar horas imputadas (tiempo y materiales) generando factura de venta. | C | 4 |
| RF-PRY-005 | Rentabilidad por proyecto (ingresos − coste de horas y compras imputadas). | C | 4 |

### 5.11 Informes y dashboard

| ID | Requisito | Pri. | Fase |
|---|---|---|---|
| RF-INF-001 | Dashboard por rol con KPIs: ventas del mes vs. mes anterior, facturas vencidas por cobrar, pedidos pendientes de entregar, productos bajo mínimo. | M | 1 |
| RF-INF-002 | KPIs financieros (Gerente/Contabilidad): saldo de tesorería, cuentas por cobrar y pagar, margen bruto del periodo. | S | 2 |
| RF-INF-003 | Informe de ventas por cliente, producto, categoría y vendedor, filtrable por periodo. | M | 1 |
| RF-INF-004 | Informe de compras por proveedor y producto. | S | 2 |
| RF-INF-005 | Informe de stock y valoración (enlaza RF-INV-010). | S | 2 |
| RF-INF-006 | Todo informe se puede exportar a CSV y PDF respetando los permisos del usuario. | S | 2 |
| RF-INF-007 | Informe de márgenes por producto y cliente. | C | 3 |
| RF-INF-008 | Informes guardados y filtros favoritos por usuario. | C | 4 |
| RF-INF-009 | Los KPIs muestran la fecha/hora de última actualización y su definición (tooltip). | S | 2 |

## 6. Flujos de negocio principales

### 6.1 Ciclo de venta (Presupuesto a cobro)

1. Ventas crea el presupuesto para un cliente (RF-VEN-001) y lo envía; estado "enviado".
2. El cliente acepta; Ventas marca "aceptado" y lo convierte en pedido (RF-VEN-003).
3. Al confirmar el pedido, el sistema comprueba límite de crédito (RF-VEN-005) y reserva stock disponible (RF-VEN-004). Si falta stock, el pedido queda pendiente y se puede generar una orden de compra (ver 6.2).
4. Almacén crea el albarán (total o parcial) y lo valida: se genera el movimiento de salida valorado a coste medio (RF-VEN-006, RF-INV-003, RF-INV-009).
5. Ventas/Contabilidad genera la factura desde el pedido o los albaranes (RF-VEN-007) y la confirma: recibe número definitivo, queda inmutable (RF-VEN-009) y se crea el asiento (RF-CON-004).
6. Tesorería registra el cobro total o parcial (RF-TES-002); el estado de la factura pasa a parcial/cobrada y se genera el asiento (RF-CON-006).
7. Si hay devolución: albarán de devolución con reingreso a stock y nota de crédito (RF-VEN-010), con su asiento.
8. Cuando todo lo pedido está entregado, facturado y cobrado, el pedido pasa a "cerrado".

### 6.2 Ciclo de compra (Necesidad a pago)

1. Una necesidad surge por solicitud interna (RF-COM-001), por stock bajo mínimo (RF-INV-011) o por un pedido de venta sin stock.
2. Compras crea la orden de compra (RF-COM-002/003); si supera el umbral, el Gerente la aprueba (RF-COM-004).
3. Compras confirma y envía la orden al proveedor (RF-COM-010).
4. Llega la mercancía: Almacén registra la recepción (total o parcial); se crea el movimiento de entrada y se recalcula el coste medio (RF-COM-005, RF-INV-009).
5. Se registra la factura del proveedor desde la orden/recepción; el sistema avisa de diferencias de cantidad o precio (RF-COM-006/007).
6. Al confirmar la factura se genera el asiento (RF-CON-005).
7. Tesorería registra el pago antes del vencimiento (RF-TES-003); se genera el asiento (RF-CON-006).
8. Con todo recibido, facturado y pagado, la orden pasa a "cerrada".

### 6.3 Cierre contable (mensual y anual)

1. Verificar que no hay documentos en borrador con fecha del periodo (lista de pendientes).
2. Conciliar cuentas bancarias del periodo (RF-TES-007).
3. Revisar asientos automáticos pendientes de generar y diferencias de saldos entre subcuentas de clientes/proveedores y las facturas pendientes.
4. Contabilidad emite balance de sumas y saldos, PyG y liquidación de impuestos (RF-CON-011/012/013) y los revisa con el Gerente.
5. Cerrar el periodo (RF-CON-015); desde ese momento no se admiten asientos con fecha en él.
6. Cierre anual: tras cerrar los 12 periodos, generar el asiento de regularización y de apertura del ejercicio siguiente (RF-CON-016).
7. La reapertura de un periodo exige permiso explícito y queda en auditoría.

## 7. Requisitos no funcionales

Las cifras son objetivos verificables y pueden revisarse con el arquitecto.

### Seguridad
| ID | Requisito | Pri. |
|---|---|---|
| RNF-SEG-001 | Contraseñas almacenadas solo como hash con sal y algoritmo robusto; nunca en claro ni en logs. | M |
| RNF-SEG-002 | Contraseña mínima de 10 caracteres; sesiones con caducidad por inactividad (30 min por defecto, configurable). | M |
| RNF-SEG-003 | Toda comunicación cliente-servidor por HTTPS en producción. | M |
| RNF-SEG-004 | Autorización comprobada en el servidor en cada operación; ocultar botones en el frontend no sustituye la comprobación. | M |
| RNF-SEG-005 | Protección frente a las vulnerabilidades más comunes (inyección, XSS, CSRF, control de acceso roto); se verifica con revisión de la lista OWASP Top 10 antes de cada versión. | M |
| RNF-SEG-006 | Aislamiento por empresa: ninguna consulta devuelve datos de una empresa no asignada al usuario; cubierto por pruebas automáticas. | M |
| RNF-SEG-007 | Secretos y credenciales fuera del repositorio (variables de entorno). | M |
| RNF-SEG-008 | Limitación de intentos en el inicio de sesión y en la recuperación de contraseña. | S |

### Auditoría e integridad
| ID | Requisito | Pri. |
|---|---|---|
| RNF-AUD-001 | Registro de auditoría conforme a RF-NUC-008, conservado 12 meses en la base de datos (particiones mensuales) y, pasado ese plazo, exportado comprimido a almacenamiento gratuito (supuesto S-10); sin permitir edición desde la aplicación. | M |
| RNF-AUD-002 | Operaciones que afectan a varias entidades (p. ej. validar albarán y mover stock) son atómicas: o se completan todas o ninguna. | M |
| RNF-AUD-003 | Integridad referencial en la base de datos; importes monetarios sin errores de redondeo de coma flotante (precisión decimal). | M |
| RNF-AUD-004 | Dos usuarios editando el mismo documento: el segundo guardado es rechazado con aviso, sin pisar datos. | M |

### Rendimiento
| ID | Requisito | Pri. |
|---|---|---|
| RNF-REN-001 | Con el volumen de S-05, las pantallas de listado y consulta responden en menos de 2 s (percentil 95). | M |
| RNF-REN-002 | Guardar o confirmar un documento de hasta 100 líneas tarda menos de 3 s (percentil 95). | S |
| RNF-REN-003 | Informes estándar de un año de datos se generan en menos de 10 s; si se excede, se ejecutan en segundo plano con aviso. | S |
| RNF-REN-004 | Listados paginados (máx. 100 filas por página) con búsqueda y orden en servidor. | M |

### i18n y localización
| ID | Requisito | Pri. |
|---|---|---|
| RNF-I18N-001 | Interfaz en español; ningún texto fijo incrustado en el código, para poder añadir idiomas. | M |
| RNF-I18N-002 | Formatos de fecha, número y moneda según configuración de empresa. | M |
| RNF-I18N-003 | Importes almacenados con su moneda; la moneda base es configurable por empresa. | M |
| RNF-I18N-004 | Fechas almacenadas de forma inequívoca (UTC) y mostradas en la zona horaria de la empresa. | S |

### Accesibilidad y usabilidad
| ID | Requisito | Pri. |
|---|---|---|
| RNF-ACC-001 | Cumplir WCAG 2.1 nivel AA en pantallas principales: contraste mínimo 4,5:1, foco visible, etiquetas en formularios. | S |
| RNF-ACC-002 | Todas las acciones de formularios y listados operables solo con teclado. | S |
| RNF-ACC-003 | Interfaz adaptable desde 1024 px de ancho (tablet); consulta usable desde 360 px. | S |
| RNF-ACC-004 | Errores de validación indicados junto al campo, en español y con la causa concreta. | M |
| RNF-ACC-005 | Compatibilidad con las dos últimas versiones estables de Chrome, Firefox, Edge y Safari. | M |

### Backups y recuperación
| ID | Requisito | Pri. |
|---|---|---|
| RNF-BCK-001 | Copia de seguridad automática de la base de datos al menos diaria, con retención mínima de 14 días. | M |
| RNF-BCK-002 | Procedimiento documentado de restauración, probado al menos una vez antes de la primera versión usable. | M |
| RNF-BCK-003 | Objetivo de recuperación: pérdida máxima de 24 h de datos (RPO) y restauración en menos de 4 h (RTO). | S |
| RNF-BCK-004 | Copias almacenadas fuera del servidor de la aplicación. | S |
| RNF-BCK-005 | Exportación completa de los datos de una empresa en formato abierto (CSV/JSON). | C |

### Despliegue y coste
| ID | Requisito | Pri. |
|---|---|---|
| RNF-DEP-001 | Coste de operación de 0 EUR: todo el software, librerías y servicios son de código abierto o de plan gratuito (restricción del usuario, 2026-12-08); cualquier propuesta de pago se descarta o queda como plan B opcional. Documentar las limitaciones de cada plan elegido. | M |
| RNF-DEP-002 | Instalación local reproducible con un máximo de 5 comandos documentados en el README. | M |
| RNF-DEP-003 | La base de datos es relacional y persistente; los datos sobreviven a reinicios y redespliegues. | M |
| RNF-DEP-004 | Migraciones de esquema versionadas y reproducibles; datos de ejemplo (seed) cargables para demostración. | M |
| RNF-DEP-005 | Configuración por variables de entorno, con ejemplo `.env.example` sin secretos reales. | M |
| RNF-DEP-006 | Registros (logs) estructurados y comprobación de salud (health check) del servicio. | S |
| RNF-DEP-007 | Pruebas automáticas de flujos críticos (6.1, 6.2) ejecutables en integración continua gratuita. | S |

## 8. Fases y MVP

### Fase 1 — MVP: vender, comprar y controlar stock
Objetivo: completar el ciclo de venta y el de compra con stock correcto, sin contabilidad automática.

- Núcleo: RF-NUC-001 a 004, 006 a 010.
- Maestros: RF-MAE-001 a 008, 012, 013.
- Ventas: RF-VEN-001 a 004, 006 a 009, 011, 015, 018.
- Compras: RF-COM-002, 005, 006, 008, 011.
- Inventario: RF-INV-001, 003 a 007, 009, 012.
- Informes: RF-INF-001, 003.
- No funcionales: todos los marcados M de seguridad, auditoría, rendimiento básico, backups y despliegue.

Criterio de salida del MVP: un usuario puede ejecutar de principio a fin los pasos 1-5 de 6.1 y 1-5 de 6.2 con datos reales, el stock y el coste medio son correctos, el registro de auditoría refleja todo y existe una copia de seguridad restaurable.

### Fase 2 — Contabilidad, tesorería y control
- RF-CON-001 a 006, 008 a 015; RF-TES-001 a 007, 009, 010.
- Multiempresa (RF-NUC-005), adjuntos, importación CSV, tarifas, devoluciones, aprobaciones, solicitudes de compra, control de tres vías, transferencias, ubicaciones, stock mínimo, valoración, KPIs financieros, informes de compras y exportaciones.

Criterio de salida: ciclos 6.1 y 6.2 completos con asientos y cobros/pagos, y cierre mensual (6.3) ejecutable.

### Fase 3 — RRHH, CRM y refinamientos
- RRHH: RF-RRH-001 a 008. CRM: RF-CRM-001 a 008.
- Cierre de ejercicio, asientos de inventario, inventario físico, previsión de tesorería, 2FA, notificaciones, búsqueda global, envío por correo, lector de códigos, margen por producto.

### Fase 4 — Opcionales y avanzado
- Proyectos/servicios (RF-PRY), lotes y series, variantes, facturas recurrentes, nómina contabilizada, fichaje, diferencias de cambio, informes guardados.

### Futuro (Won't ahora)
FIFO, comisiones, cotizaciones multi-proveedor, presupuestos contables, activos fijos, remesas SEPA, cálculo legal de nóminas, campañas de correo, consolidación multiempresa.

## 9. Glosario

| Término | Definición |
|---|---|
| Albarán | Documento de entrega de mercancía al cliente (o de recepción, en compras). Mueve stock. |
| Abono / nota de crédito | Documento que reduce o anula total o parcialmente una factura. |
| Asiento | Registro contable con líneas de debe y haber que suman lo mismo. |
| Auditoría | Registro histórico de quién cambió qué y cuándo. |
| Coste medio ponderado | Coste unitario de un producto recalculado en cada entrada como (valor actual + valor entrada) / (cantidad actual + cantidad entrada). |
| Debe / Haber | Columnas izquierda y derecha de un asiento. |
| Diario | Libro cronológico de asientos; también, tipo de asiento (ventas, compras, banco). |
| Disponible | Existencias menos reservado. |
| Ejercicio | Año fiscal contable. |
| Kardex | Historial de movimientos de un producto con saldo acumulado. |
| Lead | Contacto comercial aún no calificado. |
| Mayor | Listado de movimientos y saldo de una cuenta. |
| MoSCoW | Priorización: Must, Should, Could, Won't (ahora). |
| MVP | Producto mínimo viable: primera versión útil (Fase 1). |
| Oportunidad | Posible venta con importe, probabilidad y fecha prevista. |
| PyG | Cuenta de pérdidas y ganancias. |
| Rectificativa | Factura que corrige una factura ya emitida. |
| Reserva | Stock comprometido a un pedido de venta, no disponible para otros. |
| Seed | Datos de ejemplo cargados al iniciar. |
| Tercero | Cliente, proveedor o empleado como entidad con la que se opera. |
| Tres vías | Cotejo entre orden de compra, recepción y factura del proveedor. |
| Transferencia | Movimiento de stock entre dos almacenes. |
| Valoración | Valor monetario del stock según el método de coste. |

## 10. Preguntas abiertas y supuestos a revisar

Supuestos: S-01 a S-05 (sección 1), más:
- S-06: Sin localización fiscal oficial; los impuestos son porcentajes configurables.
- S-07: El MVP excluye contabilidad; los asientos llegan en Fase 2 (los documentos ya guardan los datos necesarios).
- S-08: Coste medio ponderado es el único método de valoración inicial.
- S-09: El correo saliente (recuperación de contraseña, envío de PDF) usa SMTP gratuito (Brevo o Resend) en producción y Mailpit en local; si no hay SMTP, el admin genera un enlace de restablecimiento (RC-15). Decidido el 2026-12-08.

Preguntas:
1. ¿Qué país/normativa fiscal guía el plan de cuentas y los impuestos (España, México, otro)? Afecta a plantilla contable y a la factura.
2. ¿Confirmas que la contabilidad queda en Fase 2, o la quieres en el MVP?
3. RESUELTA (2026-12-08): `company_id` desde el inicio; la RLS de PostgreSQL se decide al abrir S12.
4. RESUELTA (2026-12-08): numeración sin saltos por serie y ejercicio, con serie propia para rectificativas. Sigue abierto si alguna norma exige más series por tipo de rectificación.
5. ¿Los volúmenes de S-05 son adecuados? Con el límite de 1 GB del plan gratuito, la auditoría se limita a 12 meses en BD (S-11); el resto del volumen sigue por validar.
6. RESUELTA (2026-12-08): Vercel Hobby + Render Free + Neon Free solo para demo/uso personal; backups como artifacts de GitHub Actions; plan B gratuito (Oracle Cloud Always Free o local) documentado, sin montar.
7. RESUELTA (2026-12-08): sí, se soportan precios con IVA incluido; `tax_rounding` configurable.
8. ¿La nómina básica debe contabilizarse en Fase 3 o puede esperar a Fase 4?
9. ¿Proyectos/servicios es realmente necesario, o se retira del alcance?
10. ¿Se requiere cumplimiento de protección de datos personales (p. ej. RGPD: exportar/borrar datos de una persona)? Se asume solo lo mínimo (RF-MAE-013 y RNF-SEG).
