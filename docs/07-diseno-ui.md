> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Diseño de interfaz (UI/UX)

Versión 0.1 · 2026-12-08 · Fuentes: `01-requisitos.md` (v0.1, BORRADOR), `02-arquitectura.md` §10 (navegación y patrones), `03-api.md` (datos de cada pantalla).

Artefactos que acompañan a este documento:

| Archivo | Contenido |
|---|---|
| `design/tokens.css` | Variables CSS `--erp-*` en claro y oscuro (fuente única de los tokens). |
| `design/prototipo.html` | Prototipo estático autocontenido: shell, dashboard y editor de factura, con toggle claro/oscuro y de densidad. Ábrelo directamente en el navegador. |

Sin Figma: todo el diseño vive en archivos del repositorio (ASCII, CSS y HTML).

## 0. Alcance y supuestos de diseño

| ID | Supuesto | Dónde afecta |
|---|---|---|
| SD-01 | Se diseña **el MVP (Fase 1)** completo y se enumeran las pantallas de las fases 2 a 4 (§11). Donde la API de F1 ya prevé algo de F2 (selector de empresa, límite de crédito), se deja el hueco en el layout sin dibujarlo. | Todo |
| SD-02 | Esquema **claro y oscuro** desde el primer día. No viene en los requisitos; se pidió expresamente y es barato si se parte de tokens. Por defecto sigue la preferencia del sistema; la elección se guarda en `localStorage` (preferencia de interfaz, no dato de negocio). | §3 |
| SD-03 | **Densidad** configurable (normal, compacta) y automática táctil (44 px) en punteros gruesos. Se guarda igual que el esquema. | §3.7 |
| SD-04 | Tipografía **Inter** servida desde el propio origen (`@fontsource-variable/inter`), no desde Google Fonts, porque la CSP de `02-arquitectura.md` §7.4 es `default-src 'self'`. Licencia OFL. | §3.3 |
| SD-05 | Iconos **Tabler Icons** (`@tabler/icons-react`, MIT) porque es lo que Mantine usa en su documentación y ejemplos. Sin otros iconos. | §3.8 |
| SD-06 | El buscador global de F1 es una **paleta de comandos** (navegar a pantallas, acciones rápidas y búsqueda dentro de la lista actual). La búsqueda global de documentos y terceros (RF-NUC-015, `GET /search`) es Fase 3. | §4.2 |
| SD-07 | Rutas en inglés (alineadas con la API) y textos visibles en español vía i18next. | §4.4 |
| SD-08 | Los costes se ocultan a quien no tiene `masterdata.product.view_cost` (columnas y campos desaparecen, no se muestran vacíos). | §6 |
| SD-09 | Fechas dd/mm/aaaa e importes con separadores según `MeOut.active_company` (RNF-I18N-002); los wireframes usan formato `es-ES`. | Todo |

Si los requisitos cambian de BORRADOR a aprobados, hay que revisar sobre todo SD-06 y la sección de incoherencias (§13).

---

## 1. Principios de diseño

Un ERP se usa ocho horas al día, para teclear mucho y leer tablas. Se diseña para el trabajador experto, sin renunciar a que un usuario nuevo se oriente en minutos.

| # | Principio | Qué significa en concreto |
|---|---|---|
| P1 | **Densidad con aire** | Más información por pantalla que una web de consumo (texto base 14 px, filas de 38 px en tablas), pero con jerarquía clara: título, estado y totales siempre localizables. La densidad es un ajuste, no un estilo fijo. |
| P2 | **Teclado primero** | Todo lo que se hace con ratón se hace con teclado (RNF-ACC-002). Alta de líneas, cambio de campo, confirmar y buscar sin soltar el teclado. Atajos descubribles (tooltips y paleta de comandos), nunca obligatorios. |
| P3 | **Una pantalla, un trabajo** | Cada pantalla responde a una tarea (listar, consultar, editar un documento, registrar un cobro). No se mezclan tareas en modales encadenados. |
| P4 | **El estado manda** | El estado del documento (borrador, confirmado, anulado...) es lo primero que se ve y decide qué se puede hacer. Las acciones no permitidas no se muestran; si están bloqueadas por permiso o por regla, se explica el motivo (tooltip). |
| P5 | **Lo irreversible se avisa, lo reversible no estorba** | Confirmar una factura, validar un albarán o confirmar un ajuste piden confirmación **con las consecuencias** ("se asignará el número FV-2026-…, no se podrá editar"). Guardar un borrador, cambiar un filtro o añadir una línea no piden nada. |
| P6 | **Consistencia radical** | Un solo patrón de listado, uno de ficha de maestro y uno de documento. Los 12 documentos del sistema se ven y funcionan igual. Pocos componentes, bien definidos. |
| P7 | **El dinero se lee de un vistazo** | Importes alineados a la derecha, cifras tabulares, misma precisión en toda la columna, moneda visible. Negativos con signo y color más un texto (no solo color). |
| P8 | **Trazabilidad visible** | Todo documento muestra de dónde viene y a dónde ha ido (panel "Documentos relacionados") y su historial (auditoría), a un clic. |
| P9 | **Errores útiles** | El error se muestra junto al campo, en español, con la causa concreta (RNF-ACC-004), y un resumen arriba con enlaces. Los errores 409 de negocio (stock insuficiente, factura duplicada) dicen qué hacer. |
| P10 | **Accesible por construcción** | WCAG 2.1 AA: contraste 4,5:1 en texto y 3:1 en controles, foco visible siempre, nada se comunica solo con color, etiquetas en todos los campos, regiones y encabezados semánticos, anuncios para lectores de pantalla (`aria-live`) en toasts y totales. |

### 1.1 Reglas de accesibilidad aplicadas (checklist de implementación)

| Criterio WCAG 2.1 AA | Cómo se cumple |
|---|---|
| 1.4.3 Contraste (texto) | Todos los pares texto/fondo de §3.1 verificados con la fórmula WCAG. Mínimo 4,5:1 (en la práctica ≥ 5,0:1). |
| 1.4.11 Contraste (no texto) | Bordes de controles ≥ 3:1 (`--erp-border-input`), anillo de foco ≥ 3:1 sobre cualquier fondo, iconos informativos ≥ 3:1. |
| 1.4.1 Uso del color | Cada estado lleva **icono + texto** además del color (§3.2). Filas vencidas: icono de reloj y texto "Vencida", no solo rojo. Campos con error: icono + mensaje. |
| 1.4.4 / 1.4.10 Zoom y reflujo | Unidades `rem`; sin scroll horizontal de página a 320 px de ancho CSS; las tablas anchas hacen scroll interno dentro de su contenedor (`role="region"` con `tabindex=0` y etiqueta). |
| 1.4.12 Espaciado de texto | Alturas de fila con `min-height`, nunca `height` fijo, para no recortar texto con más interlineado. |
| 2.1.1 / 2.1.2 Teclado | Sin trampas de foco; los modales devuelven el foco al disparador (Mantine lo hace). La rejilla de líneas usa un patrón de rejilla ARIA con salida clara con Tab (§5.5). |
| 2.4.1 Saltar bloques | Primer elemento enfocable: enlace "Saltar al contenido" (`<a href="#main">`). |
| 2.4.3 / 2.4.7 Orden y foco visible | Orden DOM = orden visual. Anillo de 2 px + separación de 2 px, siempre (`:focus-visible`). |
| 2.5.5 (recomendado) / 2.5.8 | Objetivo táctil ≥ 44×44 px en `pointer: coarse`; ≥ 24 px en escritorio (criterio 2.5.8 de WCAG 2.2). |
| 3.3.1 / 3.3.3 Errores | Mensajes junto al campo (`aria-describedby`, `aria-invalid`), resumen con enlaces al primer error, foco movido al resumen tras un envío fallido. |
| 3.3.4 Prevención de errores (legal, financiero) | Confirmar facturas, cobros, ajustes: diálogo de confirmación con resumen; borradores editables hasta confirmar. |
| 4.1.3 Mensajes de estado | Toasts con `role="status"` (éxito) y `role="alert"` (error); el panel de totales es `aria-live="polite"` con debounce de 500 ms. |
| 1.3.1 Estructura | Tablas con `<th scope>`, `<caption>` visualmente oculto, encabezados jerárquicos (un `h1` por pantalla), landmarks `banner`, `navigation`, `main`, `search`. |
| Movimiento | `prefers-reduced-motion`: sin transiciones ni animaciones (Mantine `respectReducedMotion` y regla CSS global). Los skeletons no pulsan. |

---

## 2. Marca y tono visual

- **Tono**: sobrio, fiable, "herramienta de trabajo". Superficies planas, bordes finos, sombras mínimas (solo para elementos flotantes). Sin gradientes, sin ilustraciones decorativas, sin animaciones de adorno.
- **Color con función**: el azul de marca se reserva para la acción principal, el enlace y la selección. Los colores semánticos (verde, ámbar, rojo) solo comunican estado. Los estados de documento tienen su propia familia (§3.2).
- **Navegación oscura**: el menú lateral es azul marino en ambos esquemas. Ancla visual y reduce el brillo del conjunto en jornadas largas.
- **Nombre y logotipo**: provisionales. El logotipo es un cuadrado con las iniciales "ERP" (SVG propio, sin licencias). Se sustituye por el logo de la empresa (`active_company.logo_url`) en documentos y PDF, no en la cabecera de la aplicación.

---

## 3. Sistema de diseño

Fuente única: `design/tokens.css` (variables `--erp-*`). El tema de Mantine (§3.9) las consume mediante `cssVariablesResolver`, de modo que los componentes de Mantine y los propios comparten los mismos valores.

### 3.1 Color

#### 3.1.1 Escalas de Mantine (10 tonos)

Mantine exige tuplas de 10 tonos. Solo se **verifican** los tonos que se usan para texto o controles (marcados con *); el resto de tonos son escalas de apoyo (fondos suaves, hover, gráficos) y no deben usarse para texto sin comprobar.

| Escala | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| `brand` (primaria, azul) | #EAF2FF | #D3E3FD | #A9C7FA* | #7CABF7* | #4F8FF0 | #2F76E0* | #1D5FC4* | #174CA0* | #123B7E | #0C2A5C |
| `gray` (neutros, claro) | #F4F6F9* | #EAEDF2 | #DDE1E8 | #C6CBD6 | #A3AAB8 | #7A8294* | #5B6376* | #444B5C* | #2E3442* | #1B1F29* |
| `dark` (neutros, oscuro) | #E6E9F0* | #B4BAC7* | #98A0B0* | #6A7287* | #454C5E | #343A4A | #2B303E* | #222733* | #1A1E28* | #12151C |
| `red` | #FEF0F0 | #FADCDC | #F5B5B5 | #EE8A8A | #E55F5F | #D64343 | #C42B2B* | #A82121 | #8A1A1A | #6B1313 |
| `green` | #EAF8F0 | #D6F2E1 | #ACE3C2 | #7EDBA3 | #4FC47F | #2A9D58 | #177A3C* | #0F6130* | #0B4B26 | #073519 |
| `yellow` (ámbar) | #FFF7E1 | #FDEBC8 | #FAD78C | #F5C760* | #F2B01E* | #D9970A | #B87A00 | #8A5A00* | #6B4600 | #4A3000 |
| `cyan` | #E6F7FC | #D9F0F7 | #B3E1EF | #8FD6EC | #52BDDC | #2399BC | #0E7C9E | #0E5A74* | #0A4458 | #062E3C |
| `teal` | #E4F6F4 | #D4F1EE | #A8E2DC | #7FDAD3 | #4CC2BA | #23A39B | #0F847E | #0B5D5B* | #084644 | #052F2E |
| `violet` | #F2EEFD | #E7E0FA | #CFC2F5 | #B7A1EF | #9B7DE6 | #7C58D6 | #5F3FB5 | #4A2E94* | #38226F | #27184D |
| `orange` | #FDF3EA | #F5E4D3 | #EDC8A5 | #E5A976 | #DC8A4A | #C96F2A | #A9571C | #8A4513 | #6B3A14* | #4A2A10 |

Mantine: `primaryColor: 'brand'`, `primaryShade: { light: 6, dark: 3 }`. En oscuro el botón primario es azul claro (`brand.3`) con **texto oscuro** (`autoContrast`), porque el texto blanco sobre `brand.5` solo da 4,39:1.

#### 3.1.2 Tokens semánticos y contrastes verificados

Fórmula WCAG 2.x (luminancia relativa sRGB). Umbrales: texto normal ≥ 4,5:1; texto grande (≥ 18,66 px negrita o ≥ 24 px) y elementos de interfaz ≥ 3:1. "OK" = cumple con margen.

**Esquema claro**

| Uso | Primer plano | Fondo | Ratio | Resultado |
|---|---|---|---|---|
| Texto principal sobre superficie | `#1B1F29` | `#FFFFFF` | 16,48 | OK |
| Texto principal sobre fondo de app | `#1B1F29` | `#F4F6F9` | 15,22 | OK |
| Texto secundario | `#444B5C` | `#FFFFFF` | 8,73 | OK |
| Texto atenuado (`dimmed`) | `#5B6376` | `#FFFFFF` | 6,02 | OK |
| Texto atenuado sobre fondo de app | `#5B6376` | `#F4F6F9` | 5,56 | OK |
| Texto atenuado sobre cabecera de tabla | `#5B6376` | `#EEF1F5` | 5,31 | OK |
| Texto de cabecera de tabla | `#444B5C` | `#EEF1F5` | 7,70 | OK |
| Placeholder | `#6B7387` | `#FFFFFF` | 4,74 | OK |
| Borde de input / checkbox (3:1) | `#7A8294` | `#FFFFFF` | 3,85 | OK |
| Texto sobre fila seleccionada | `#1B1F29` | `#E3EDFC` | 13,95 | OK |
| Texto sobre fila con hover | `#1B1F29` | `#F0F3F8` | 14,81 | OK |
| Botón primario (texto) | `#FFFFFF` | `#1D5FC4` | 6,02 | OK |
| Botón primario hover | `#FFFFFF` | `#174CA0` | 8,15 | OK |
| Enlace sobre superficie | `#1D5FC4` | `#FFFFFF` | 6,02 | OK |
| Enlace sobre fondo de app | `#1D5FC4` | `#F4F6F9` | 5,56 | OK |
| Enlace sobre fila seleccionada | `#1D5FC4` | `#E3EDFC` | 5,10 | OK |
| Anillo de foco sobre superficie (3:1) | `#2F76E0` | `#FFFFFF` | 4,39 | OK |
| Anillo de foco sobre fondo de app (3:1) | `#2F76E0` | `#F4F6F9` | 4,05 | OK |
| Anillo de foco en el menú lateral (3:1) | `#A9C7FA` | `#1B2433` | 9,09 | OK |
| Botón destructivo | `#FFFFFF` | `#C42B2B` | 5,63 | OK |
| Texto de error | `#B42323` | `#FFFFFF` | 6,55 | OK |
| Texto de éxito / delta positivo | `#177A3C` | `#FFFFFF` | 5,40 | OK |
| Texto de aviso | `#8A5A00` | `#FFFFFF` | 5,93 | OK |
| Botón de aviso (texto oscuro) | `#1B1F29` | `#F2B01E` | 8,63 | OK |
| Alerta de éxito | `#0F6130` | `#D6F2E1` | 6,36 | OK |
| Alerta de aviso | `#7A4B00` | `#FDEBC8` | 6,31 | OK |
| Alerta de error | `#9B1C1C` | `#FADCDC` | 6,34 | OK |
| Alerta informativa | `#0E5A74` | `#D9F0F7` | 6,50 | OK |
| Menú lateral: texto | `#D5D9E2` | `#1B2433` | 11,03 | OK |
| Menú lateral: texto atenuado (cabeceras de grupo) | `#A9B3C6` | `#1B2433` | 7,39 | OK |
| Menú lateral: elemento activo | `#FFFFFF` | `#2C3B57` | 11,23 | OK |

**Esquema oscuro**

| Uso | Primer plano | Fondo | Ratio | Resultado |
|---|---|---|---|---|
| Texto principal sobre fondo de app | `#E6E9F0` | `#1A1E28` | 13,71 | OK |
| Texto principal sobre superficie | `#E6E9F0` | `#222733` | 12,29 | OK |
| Texto secundario | `#B4BAC7` | `#222733` | 7,67 | OK |
| Texto atenuado | `#98A0B0` | `#222733` | 5,68 | OK |
| Texto atenuado sobre fondo de app | `#98A0B0` | `#1A1E28` | 6,34 | OK |
| Texto atenuado sobre cabecera de tabla | `#98A0B0` | `#2B303E` | 5,01 | OK |
| Texto de cabecera de tabla | `#B4BAC7` | `#2B303E` | 6,76 | OK |
| Placeholder | `#8E96A8` | `#222733` | 5,03 | OK |
| Borde de input / checkbox (3:1) | `#6A7287` | `#222733` | 3,11 | OK |
| Texto sobre fila seleccionada | `#E6E9F0` | `#173A6E` | 9,26 | OK |
| Texto sobre fila con hover | `#E6E9F0` | `#2B303E` | 10,83 | OK |
| Botón primario (texto oscuro) | `#0C1A33` | `#7CABF7` | 7,45 | OK |
| Botón primario hover | `#0C1A33` | `#A9C7FA` | 10,10 | OK |
| Enlace sobre superficie | `#7CABF7` | `#222733` | 6,42 | OK |
| Enlace sobre fondo de app | `#7CABF7` | `#1A1E28` | 7,16 | OK |
| Enlace sobre fila seleccionada | `#A9C7FA` | `#173A6E` | 6,55 | OK |
| Anillo de foco sobre superficie | `#A9C7FA` | `#222733` | 8,70 | OK |
| Anillo de foco sobre fondo de app | `#A9C7FA` | `#1A1E28` | 9,71 | OK |
| Botón destructivo (texto oscuro) | `#1B1F29` | `#FF8A8A` | 7,26 | OK |
| Texto de error | `#FF8A8A` | `#222733` | 6,58 | OK |
| Texto de éxito / delta positivo | `#6FD39A` | `#222733` | 8,15 | OK |
| Texto de aviso | `#F5C760` | `#222733` | 9,40 | OK |
| Alerta de éxito | `#7EDBA3` | `#0F4026` | 7,04 | OK |
| Alerta de aviso | `#F5C760` | `#4A3508` | 7,33 | OK |
| Alerta de error | `#FFA3A3` | `#5A1B1B` | 6,86 | OK |
| Alerta informativa | `#8FD6EC` | `#12394A` | 7,60 | OK |
| Menú lateral: texto | `#C9CEDA` | `#12151C` | 11,59 | OK |
| Menú lateral: texto atenuado | `#98A0B0` | `#12151C` | 6,95 | OK |
| Menú lateral: elemento activo | `#FFFFFF` | `#2A3A5C` | 11,30 | OK |

Nota: los bordes decorativos (separadores de filas, `--erp-border`, 1,31:1) no son "elementos de interfaz" a efectos del criterio 1.4.11 porque no son necesarios para identificar un control; los controles usan siempre `--erp-border-input` (≥ 3:1).

### 3.2 Estados de documento

Cada estado tiene **color + icono + texto**. Un solo componente (`StatusBadge`) los pinta. El texto viene de i18n por código (`status.sales_invoice.confirmed`...). Los códigos son los de la API (`draft`, `sent`...).

| Token | Códigos de la API a los que se aplica | Texto (es) | Icono (Tabler) | Claro (texto / fondo) | Contraste claro | Oscuro (texto / fondo) | Contraste oscuro |
|---|---|---|---|---|---|---|---|
| `draft` | `draft` (todos los documentos) | Borrador | `IconPencil` | `#444B5C` / `#E8EBF0` | 7,30 | `#C9CEDA` / `#343A4A` | 7,20 |
| `sent` | presupuesto `sent` | Enviado | `IconSend` | `#0E5A74` / `#D9F0F7` | 6,50 | `#8FD6EC` / `#12394A` | 7,60 |
| `confirmed` | `confirmed` (pedido, factura, orden, ajuste) y `validated` en albarán y recepción (texto "Validado") | Confirmado / Validado | `IconCircleCheck` | `#174CA0` / `#DCE9FD` | 6,64 | `#A9C7FA` / `#173A6E` | 6,55 |
| `partial` | `delivery_status=partial`, `invoice_status=partial`, `receipt_status=partial`, `received_partial`, `payment_status=partial` | Parcial | `IconCircleHalf2` | `#7A4B00` / `#FDEBC8` | 6,31 | `#F5C760` / `#4A3508` | 7,33 |
| `delivered` | `delivery_status=delivered`, `receipt_status=received`, `received` | Entregado / Recibido | `IconTruckDelivery` | `#0B5D5B` / `#D4F1EE` | 6,45 | `#7FDAD3` / `#0F3F3D` | 7,16 |
| `invoiced` | `invoice_status=invoiced` | Facturado | `IconFileInvoice` | `#4A2E94` / `#E7E0FA` | 7,79 | `#C9B8F5` / `#392466` | 7,20 |
| `paid` | `payment_status=paid`, presupuesto `accepted` | Cobrada / Pagada / Aceptado | `IconCoin` / `IconThumbUp` | `#0F6130` / `#D6F2E1` | 6,36 | `#7EDBA3` / `#0F4026` | 7,04 |
| `overdue` | `payment_status=overdue`, presupuesto `rejected` | Vencida / Rechazado | `IconClockExclamation` / `IconThumbDown` | `#9B1C1C` / `#FADCDC` | 6,34 | `#FFA3A3` / `#5A1B1B` | 6,86 |
| `pending` | `payment_status=pending`, `delivery_status=pending`, `invoice_status=pending` | Pendiente | `IconClock` | = `draft` | 7,30 | = `draft` | 7,20 |
| `expired` | `effective_status=expired` (presupuesto caducado, calculado) | Caducado | `IconCalendarOff` | `#6B3A14` / `#F5E4D3` | 7,55 | `#EBB98A` / `#4A2A10` | 7,26 |
| `cancelled` | `cancelled` | Anulado | `IconBan` + texto tachado en el número | `#4B5263` / `#EEF0F4` | 6,85 | `#A5ACBB` / `#2B303E` | 5,78 |
| `closed` | `closed` | Cerrado | `IconLock` | `#2E3442` / `#DDE1E8` | 9,50 | `#D5D9E2` / `#454C5E` | 6,07 |

Reglas de uso:
1. Un documento muestra **una insignia principal** (`status`) y, si procede, **insignias derivadas** (entrega, facturación, cobro) más pequeñas junto a ella. Ejemplo de un pedido: `Confirmado` `Entrega: parcial` `Facturación: pendiente`.
2. En el listado de facturas, la columna **Estado** combina `status` y `payment_status`: borrador → `Borrador`; confirmada → la insignia de cobro (`Pendiente`, `Parcial`, `Cobrada`, `Vencida`).
3. Una factura confirmada y vencida muestra además el texto "Vencida hace N días" en la ficha (la insignia sola no basta).
4. `cancelled`: además de la insignia, el número del documento se muestra tachado en listados.
5. Los estados `effective_status` (caducado) se muestran como insignia propia, no como estado persistido.

### 3.3 Tipografía

| Rol | Fuente | Tamaño | Peso | Interlínea |
|---|---|---|---|---|
| Familia | **Inter Variable** (OFL, autoalojada) con respaldo del sistema: `system-ui, -apple-system, "Segoe UI", Roboto, Arial` | | | |
| Monoespaciada (SKU, IBAN, códigos técnicos, JSON de auditoría) | `ui-monospace, SFMono-Regular, Menlo, Consolas` (sin fuente adicional) | 13 px | 400 | 1,45 |
| `h1` título de página | Inter | `--erp-fs-2xl` = `clamp(1.25rem, 1.1rem + .6vw, 1.5rem)` (20 a 24 px) | 600 | 1,25 |
| `h2` sección / panel | Inter | `--erp-fs-xl` = `clamp(1.125rem, 1.05rem + .3vw, 1.25rem)` (18 a 20 px) | 600 | 1,25 |
| `h3` subsección, cabecera de tarjeta | Inter | 16 px (`--erp-fs-lg`) | 600 | 1,3 |
| Cifra de KPI | Inter, `tabular-nums` | `--erp-fs-3xl` = `clamp(1.5rem, 1.25rem + 1vw, 1.875rem)` (24 a 30 px) | 600 | 1,1 |
| Texto base, controles, celdas | Inter | 14 px (`--erp-fs-md`; 16 px en táctil) | 400 | 1,45 |
| Tablas densas, metadatos, pie | Inter | 13 px (`--erp-fs-sm`) | 400 | 1,4 |
| Etiqueta de campo | Inter | 13 px | 500 | 1,3 |
| Texto auxiliar, insignias, atajos | Inter | 12 px (`--erp-fs-xs`) | 500 | 1,3 |

Escala cerrada: **12, 13, 14, 16, 18-20, 20-24, 24-30**. Los tamaños fluidos con `clamp()` solo se aplican a títulos y cifras de KPI; el texto de interfaz es fijo (en un ERP el tamaño fluido en tablas rompe la alineación). Siempre `font-variant-numeric: tabular-nums` en importes, cantidades y fechas en columnas. Fechas y números se formatean con `Intl` según la empresa.

En táctil el texto base sube a 16 px (evita el zoom automático de iOS en inputs).

### 3.4 Espaciado

Base de **4 px**. Escala: `0, 4, 8, 12, 16, 24, 32, 48` (`--erp-sp-0` a `--erp-sp-7`). Mantine: `xs=4, sm=8, md=12, lg=16, xl=24`.

| Uso | Valor |
|---|---|
| Espacio entre icono y texto | 8 |
| Padding de insignia | 2 × 8 |
| Padding horizontal de celda | 8 / 10 / 12 (según densidad) |
| Separación entre campos de formulario | 16 (12 en compacta) |
| Separación entre secciones (tarjetas) | 24 |
| Padding de página | 24 (16 en compacta y táctil) |
| Padding de tarjeta y panel | 16 |
| Padding de modal | 24 |

### 3.5 Radios y sombras

| Token | Valor | Uso |
|---|---|---|
| `--erp-r-xs` | 2 px | Insignias pequeñas, chips de impuesto |
| `--erp-r-sm` | 4 px | Anillo de foco, celdas editables |
| `--erp-r-md` | 6 px | **Radio por defecto**: botones, inputs, selects |
| `--erp-r-lg` | 8 px | Tarjetas, paneles, tablas |
| `--erp-r-xl` | 12 px | Modales, paleta de comandos |
| `--erp-r-pill` | 999 px | Solo contadores y filtros activos |

| Token | Claro | Uso |
|---|---|---|
| `--erp-sh-xs` | `0 1px 2px rgba(16,24,40,.06)` | Tarjetas y tablas (en reposo, junto a borde) |
| `--erp-sh-sm` | `0 1px 3px rgba(16,24,40,.10), 0 1px 2px rgba(16,24,40,.06)` | Barra de estado sticky, cabecera |
| `--erp-sh-md` | `0 4px 12px rgba(16,24,40,.12)` | Menús, popovers, selects desplegados |
| `--erp-sh-lg` | `0 12px 32px rgba(16,24,40,.18)` | Modales, paleta de comandos, cajones |

En oscuro las sombras son más opacas y los elementos flotantes llevan además borde `--erp-border-strong`, porque la sombra apenas se ve.

### 3.6 Breakpoints

Mantine usa `em`. Diseño **escritorio primero para crear y editar** (alineado con RNF-ACC-003 y `02-arquitectura.md` §10.8), con degradación a consulta en móvil.

| Nombre | Mínimo | Comportamiento |
|---|---|---|
| `xs` | 0 (320 px mínimo soportado, 360 px objetivo) | Móvil: consulta y acciones de estado. Menú en cajón. Tablas en tarjetas (§10). |
| `sm` | 48em (768 px) | Tablet vertical: consulta; edición posible pero se avisa de que mejora en horizontal. |
| `md` | 64em (1024 px) | **Mínimo para editar documentos** (tablet horizontal). Menú lateral colapsado en raíl de 60 px por defecto. |
| `lg` | 80em (1280 px) | Escritorio: menú lateral expandido (232 px) por defecto. Panel lateral de "relacionados" visible. |
| `xl` | 96em (1536 px) | El contenido se limita a 1440 px y se centra. |

### 3.7 Densidad

Tres niveles definidos por tokens (`--erp-control-h`, `--erp-row-h`, `--erp-cell-px`, `--erp-page-px`, `--erp-gap`). Se aplican con el atributo `data-erp-density` en `<html>` y automáticamente en puntero grueso.

| Token | Compacta | Normal (defecto con ratón) | Táctil (automática con `pointer: coarse`) |
|---|---|---|---|
| Alto de control (input, botón, select) | 30 px | 34 px | 44 px |
| Alto mínimo de fila de tabla | 32 px | 38 px | 48 px |
| Padding horizontal de celda | 8 px | 10 px | 12 px |
| Padding de página | 16 px | 24 px | 16 px |
| Separación entre campos | 12 px | 16 px | 16 px |
| Tamaño de texto base | 14 px | 14 px | 16 px |
| Objetivo mínimo de puntero | 24 px | 24 px | 44 px |

Los controles de 30 px en compacta cumplen WCAG 2.2 AA (2.5.8, 24 px) pero no la recomendación de 44 px; por eso la compacta es opt-in y nunca se activa en táctil.

### 3.8 Iconografía y movimiento

- Iconos: Tabler Icons, trazo de 1,75 px, tamaños 16 (en texto y botones pequeños), 18 (botones) y 20 (navegación). Los iconos solos llevan `aria-label` y tooltip; los decorativos `aria-hidden`.
- Movimiento: `--erp-dur-fast` 120 ms (hover, foco), `--erp-dur-base` 200 ms (desplegables, cajón). Solo `opacity` y `transform`. Con `prefers-reduced-motion: reduce`, todo a 0,01 ms. Los skeletons son estáticos con ese ajuste.
- Capas (`z-index`): sticky 100, cajón 200, modal 300, popover 400, toast 500.

### 3.9 Tema de Mantine (`apps/web/src/app/theme.ts`)

Se asume **Mantine 8.x**. Los nombres de variables CSS internas de Mantine (`--input-height-sm`, `--button-height-sm`) deben verificarse con la versión instalada; si cambian, solo se toca `tokens.css`.

```ts
import {
  createTheme, rem, Button, ActionIcon, Input, InputWrapper, Modal, Tooltip, Paper, Badge,
  Table, Tabs, Notification, Menu, Select, NumberInput, Textarea, Checkbox, Loader, Skeleton,
  type MantineColorsTuple, type CSSVariablesResolver,
} from '@mantine/core';

const brand: MantineColorsTuple = ['#EAF2FF','#D3E3FD','#A9C7FA','#7CABF7','#4F8FF0','#2F76E0','#1D5FC4','#174CA0','#123B7E','#0C2A5C'];
const gray: MantineColorsTuple  = ['#F4F6F9','#EAEDF2','#DDE1E8','#C6CBD6','#A3AAB8','#7A8294','#5B6376','#444B5C','#2E3442','#1B1F29'];
const dark: MantineColorsTuple  = ['#E6E9F0','#B4BAC7','#98A0B0','#6A7287','#454C5E','#343A4A','#2B303E','#222733','#1A1E28','#12151C'];
const red: MantineColorsTuple    = ['#FEF0F0','#FADCDC','#F5B5B5','#EE8A8A','#E55F5F','#D64343','#C42B2B','#A82121','#8A1A1A','#6B1313'];
const green: MantineColorsTuple  = ['#EAF8F0','#D6F2E1','#ACE3C2','#7EDBA3','#4FC47F','#2A9D58','#177A3C','#0F6130','#0B4B26','#073519'];
const yellow: MantineColorsTuple = ['#FFF7E1','#FDEBC8','#FAD78C','#F5C760','#F2B01E','#D9970A','#B87A00','#8A5A00','#6B4600','#4A3000'];
const cyan: MantineColorsTuple   = ['#E6F7FC','#D9F0F7','#B3E1EF','#8FD6EC','#52BDDC','#2399BC','#0E7C9E','#0E5A74','#0A4458','#062E3C'];
const teal: MantineColorsTuple   = ['#E4F6F4','#D4F1EE','#A8E2DC','#7FDAD3','#4CC2BA','#23A39B','#0F847E','#0B5D5B','#084644','#052F2E'];
const violet: MantineColorsTuple = ['#F2EEFD','#E7E0FA','#CFC2F5','#B7A1EF','#9B7DE6','#7C58D6','#5F3FB5','#4A2E94','#38226F','#27184D'];
const orange: MantineColorsTuple = ['#FDF3EA','#F5E4D3','#EDC8A5','#E5A976','#DC8A4A','#C96F2A','#A9571C','#8A4513','#6B3A14','#4A2A10'];

export const theme = createTheme({
  primaryColor: 'brand',
  primaryShade: { light: 6, dark: 3 },
  colors: { brand, gray, dark, red, green, yellow, cyan, teal, violet, orange },
  white: '#FFFFFF',
  black: '#1B1F29',
  autoContrast: true,          // texto oscuro sobre fondos claros (botón primario en oscuro, ámbar)
  luminanceThreshold: 0.35,    // brand.3 (L=0,40) pasa a texto oscuro; brand.6 (L=0,12) se queda en blanco

  fontFamily: '"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif',
  fontFamilyMonospace: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
  fontSizes: { xs: rem(12), sm: rem(13), md: rem(14), lg: rem(16), xl: rem(18) },
  lineHeights: { xs: '1.3', sm: '1.4', md: '1.45', lg: '1.5', xl: '1.5' },
  headings: {
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif',
    fontWeight: '600',
    sizes: {
      h1: { fontSize: 'var(--erp-fs-2xl)', lineHeight: '1.25' },
      h2: { fontSize: 'var(--erp-fs-xl)',  lineHeight: '1.25' },
      h3: { fontSize: rem(16), lineHeight: '1.3' },
      h4: { fontSize: rem(14), lineHeight: '1.3' },
      h5: { fontSize: rem(13), lineHeight: '1.3' },
      h6: { fontSize: rem(12), lineHeight: '1.3' },
    },
  },

  spacing: { xs: rem(4), sm: rem(8), md: rem(12), lg: rem(16), xl: rem(24) },
  radius:  { xs: rem(2), sm: rem(4), md: rem(6), lg: rem(8), xl: rem(12) },
  defaultRadius: 'md',
  shadows: {
    xs: 'var(--erp-sh-xs)', sm: 'var(--erp-sh-sm)', md: 'var(--erp-sh-md)',
    lg: 'var(--erp-sh-lg)', xl: 'var(--erp-sh-lg)',
  },
  breakpoints: { xs: '30em', sm: '48em', md: '64em', lg: '80em', xl: '96em' },

  focusRing: 'auto',            // el anillo aparece con teclado; el estilo lo fija tokens.css (:focus-visible)
  respectReducedMotion: true,
  cursorType: 'pointer',
  scale: 1,

  components: {
    Button: Button.extend({
      defaultProps: { size: 'sm', fw: 500 },
      styles: { root: { minHeight: 'var(--erp-control-h)' } },
    }),
    ActionIcon: ActionIcon.extend({
      defaultProps: { variant: 'subtle', color: 'gray' },
      styles: { root: { minWidth: 'var(--erp-target-min)', minHeight: 'var(--erp-target-min)' } },
    }),
    Input: Input.extend({ defaultProps: { size: 'sm' } }),
    InputWrapper: InputWrapper.extend({
      defaultProps: { size: 'sm' },
      styles: { label: { fontWeight: 500, fontSize: 'var(--erp-fs-sm)', marginBottom: 4 } },
    }),
    Select: Select.extend({ defaultProps: { size: 'sm', checkIconPosition: 'right', allowDeselect: false } }),
    NumberInput: NumberInput.extend({
      defaultProps: { size: 'sm', hideControls: true, thousandSeparator: false },   // formato lo pone MoneyInput
      styles: { input: { fontVariantNumeric: 'tabular-nums', textAlign: 'right' } },
    }),
    Textarea: Textarea.extend({ defaultProps: { size: 'sm', autosize: true, minRows: 2 } }),
    Checkbox: Checkbox.extend({ defaultProps: { size: 'sm' } }),
    Paper: Paper.extend({ defaultProps: { radius: 'lg', withBorder: true, shadow: 'xs' } }),
    Modal: Modal.extend({
      defaultProps: { radius: 'xl', shadow: 'lg', centered: true, trapFocus: true, returnFocus: true,
                      overlayProps: { backgroundOpacity: 0.5, blur: 0 } },
    }),
    Tooltip: Tooltip.extend({ defaultProps: { withArrow: true, openDelay: 300, events: { hover: true, focus: true, touch: true } } }),
    Badge: Badge.extend({ defaultProps: { radius: 'xs', size: 'sm', variant: 'light', tt: 'none' }, styles: { root: { fontWeight: 500 } } }),
    Table: Table.extend({ defaultProps: { horizontalSpacing: 'sm', verticalSpacing: 0, highlightOnHover: true, withRowBorders: true } }),
    Tabs: Tabs.extend({ defaultProps: { keepMounted: false } }),
    Menu: Menu.extend({ defaultProps: { shadow: 'md', withArrow: false, trapFocus: true, menuItemTabIndex: 0 } }),
    Notification: Notification.extend({ defaultProps: { radius: 'md', withBorder: true } }),
    Loader: Loader.extend({ defaultProps: { type: 'oval', size: 'sm' } }),
    Skeleton: Skeleton.extend({ defaultProps: { animate: true } }),   // se detiene con prefers-reduced-motion
  },

  other: {           // acceso desde componentes propios: theme.other.xxx
    contentMaxWidth: 1440,
    navWidth: 232,
    navWidthCollapsed: 60,
    headerHeight: 52,
    minEditWidthPx: 1024,
    pageSizes: [25, 50, 100],      // máx. 100 (RNF-REN-004)
    defaultPageSize: 25,
  },
});

// Enlaza los tokens --erp-* con las variables internas de Mantine (claro y oscuro).
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {
    '--input-height-sm': 'var(--erp-control-h)',
    '--button-height-sm': 'var(--erp-control-h)',
  },
  light: {
    '--mantine-color-body': 'var(--erp-bg-app)',
    '--mantine-color-text': 'var(--erp-text)',
    '--mantine-color-dimmed': 'var(--erp-text-dim)',
    '--mantine-color-placeholder': 'var(--erp-text-placeholder)',
    '--mantine-color-anchor': 'var(--erp-link)',
    '--mantine-color-error': 'var(--erp-danger)',
    '--mantine-color-default': 'var(--erp-bg-surface)',
    '--mantine-color-default-hover': 'var(--erp-bg-hover)',
    '--mantine-color-default-color': 'var(--erp-text)',
    '--mantine-color-default-border': 'var(--erp-border-input)',
  },
  dark: {
    '--mantine-color-body': 'var(--erp-bg-app)',
    '--mantine-color-text': 'var(--erp-text)',
    '--mantine-color-dimmed': 'var(--erp-text-dim)',
    '--mantine-color-placeholder': 'var(--erp-text-placeholder)',
    '--mantine-color-anchor': 'var(--erp-link)',
    '--mantine-color-error': 'var(--erp-danger)',
    '--mantine-color-default': 'var(--erp-bg-surface)',
    '--mantine-color-default-hover': 'var(--erp-bg-hover)',
    '--mantine-color-default-color': 'var(--erp-text)',
    '--mantine-color-default-border': 'var(--erp-border-input)',
    '--mantine-color-brand-filled-hover': 'var(--mantine-color-brand-2)',
  },
});
```

Uso en `main.tsx`: `<MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} defaultColorScheme="auto">` y `import '@mantine/core/styles.css'` seguido de `import './tokens.css'` (copiado de `design/tokens.css`) para que sus reglas ganen por orden. `StatusBadge` no usa `variant="light"` de Mantine: aplica `style={{ color: 'var(--erp-st-confirmed-fg)', background: 'var(--erp-st-confirmed-bg)' }}` (mapa tipado `statusTokens`) porque son los colores verificados.

---

## 4. Estructura de la aplicación

### 4.1 Shell (layout general)

```
+--------------------------------------------------------------------------------------------+
| [=] ERP   [ Distribuciones Norte S.L.  v ]   [ Buscar o ejecutar...      Ctrl+K ]   (?) (sol/luna) (N) Nico v |  <- Cabecera 52 px (banner)
+----------------+---------------------------------------------------------------------------+
| INICIO         |  Ventas  >  Facturas                                       <- migas (nav)  |
| > Dashboard    |  Facturas de venta                              [Exportar CSV] [+ Nueva]   |  <- título + acciones
|                |  -----------------------------------------------------------------------  |
| VENTAS         |  ...contenido de la pantalla (main)...                                    |
|   Presupuestos |                                                                           |
|   Pedidos      |                                                                           |
|   Albaranes    |                                                                           |
| > Facturas     |                                                                           |
|   Cobros       |                                                                           |
| COMPRAS    v   |                                                                           |
| INVENTARIO v   |                                                                           |
| MAESTROS   v   |                                                                           |
| INFORMES   v   |                                                                           |
| CONFIGURAC. v  |                                                                           |
|                |                                                                           |
| [<<] Colapsar  |  [ServerWakeBanner / avisos de sistema se anclan bajo la cabecera]        |
+----------------+---------------------------------------------------------------------------+
```

| Región | Descripción | Landmark |
|---|---|---|
| Cabecera (52 px, sticky) | Botón de menú (en < `md`), logotipo, **selector de empresa**, buscador/paleta, ayuda de atajos, conmutador de esquema, menú de usuario. | `<header role="banner">` |
| Selector de empresa | `Select` con `companies` de `/auth/me`. **Se oculta si `companies.length === 1`** (RF-NUC-005, F2). Cambiar de empresa llama a `POST /auth/session/company`, invalida toda la caché de TanStack Query y vuelve al dashboard. Aviso: "todas las pestañas comparten la empresa activa" (SA-11) con un texto en el menú. | dentro del banner |
| Buscador / paleta | Campo que abre la paleta (§4.2). En `xs` es un icono de lupa. | `role="search"` |
| Menú de usuario | Nombre y empresa. Opciones: Cambiar contraseña, Preferencias (esquema, densidad), Atajos de teclado, Salir. | menú |
| Navegación lateral | Grupos por módulo, filtrados por `permissions`. Un grupo sin ningún elemento permitido no se muestra. Grupos plegables (estado en `localStorage`). Elemento activo con `aria-current="page"`. Colapsable a raíl de iconos con tooltip. | `<nav aria-label="Principal">` |
| Contenido | Migas + título + acciones de página + cuerpo. Un único `h1`. | `<main id="main">` |
| Banners de sistema | `ServerWakeBanner` (servidor arrancando), aviso de sesión a punto de caducar (a los 28 de 30 min de inactividad: diálogo "¿Sigues ahí?" con cuenta atrás y botón "Continuar"), aviso de límite de BD de Neon para Admin. | `role="status"` |

Comportamiento responsive de la cabecera y el menú en §10.

### 4.2 Paleta de comandos y buscador global (`Ctrl+K`)

Implementada con `@mantine/spotlight` (**dependencia adicional**, ver §13 incoherencia I-09). Contenido en F1, **todo en cliente, sin endpoint nuevo**:

| Grupo | Elementos | Ejemplos |
|---|---|---|
| Ir a | Cada pantalla de la navegación a la que el usuario tiene acceso | "Facturas de venta", "Stock", "Usuarios" |
| Crear | Acciones de alta permitidas | "Nueva factura", "Nuevo presupuesto", "Nuevo cliente", "Nuevo ajuste de stock" |
| Buscar por número | Si el texto parece un número de documento (`FV-2026-0012`, `PV-…`), ofrece "Abrir listado de facturas filtrado por «FV-2026-0012»" | |
| Buscar en | "Clientes: «texto»", "Productos: «texto»", "Documentos: «texto»": abre el listado con `?q=` | |
| Acciones de la página | Las acciones de la barra de estado del documento abierto ("Confirmar", "Imprimir PDF") | |

Cuando llegue el endpoint `GET /search` (F3, RF-NUC-015), se añade un grupo "Resultados" con documentos y terceros, sin cambiar el componente.

### 4.3 Navegación completa

Se corresponde con `02-arquitectura.md` §10 y la matriz de permisos. Cada elemento se muestra solo si el usuario tiene el permiso `view` (o el indicado). Entre paréntesis, fase.

| Grupo | Elemento | Ruta | Permiso para verlo |
|---|---|---|---|
| **Inicio** | Dashboard | `/` | sesión (cada KPI se filtra por permiso) |
| **Ventas** | Presupuestos | `/sales/quotes` | `sales.quote.view` |
| | Pedidos | `/sales/orders` | `sales.order.view` |
| | Albaranes | `/sales/deliveries` | `sales.delivery.view` |
| | Facturas | `/sales/invoices` | `sales.invoice.view` |
| | Cobros | `/treasury/payments?direction=inbound` | `treasury.payment.view` (o `create_inbound`; ver I-04) |
| | *Devoluciones* (F2) | `/sales/returns` | `sales.return.view` |
| **Compras** | *Solicitudes* (F2) | `/purchases/requests` | `purchasing.request.view` |
| | Órdenes de compra | `/purchases/orders` | `purchasing.order.view` |
| | Recepciones | `/purchases/receipts` | `purchasing.receipt.view` |
| | Facturas de proveedor | `/purchases/invoices` | `purchasing.invoice.view` |
| | Pagos | `/treasury/payments?direction=outbound` | `treasury.payment.view` (o `create_outbound`) |
| **Inventario** | Stock | `/inventory/stock` | `inventory.stock.view` |
| | Movimientos (kardex general) | `/inventory/moves` | `inventory.stock.view` |
| | Ajustes | `/inventory/adjustments` | `inventory.adjustment.view` |
| | Almacenes | `/inventory/warehouses` | `inventory.warehouse.view` |
| | *Transferencias, Ubicaciones* (F2) | | |
| **Maestros** | Clientes | `/masters/customers` | `masterdata.customer.view` |
| | Proveedores | `/masters/suppliers` | `masterdata.supplier.view` |
| | Productos | `/masters/products` | `masterdata.product.view` |
| | Categorías | `/masters/categories` | `masterdata.product.view` |
| | Unidades | `/masters/uoms` | `masterdata.uom.view` |
| | Impuestos | `/masters/taxes` | `masterdata.tax.view` |
| | Monedas y tipos de cambio | `/masters/currencies` | `masterdata.currency.view` |
| | Condiciones y métodos de pago | `/masters/payment-terms` | `masterdata.payment_term.view` |
| **Informes** | Ventas | `/reports/sales` | `reporting.sales.view` |
| **Configuración** | Empresa | `/settings/company` | `core.company.view` |
| | Usuarios | `/settings/users` | `core.user.view` |
| | Roles y permisos | `/settings/roles` | `core.role.view` |
| | Series de numeración | `/settings/series` | `core.company.view` |
| | Ejercicios fiscales | `/settings/fiscal-years` | `core.company.view` |
| | Auditoría | `/settings/audit` | `core.audit.view` |
| | Estado del sistema | `/settings/system` | `core.company.edit` (solo Admin) |

Fases posteriores: grupos nuevos **Contabilidad**, **Tesorería** (ampliada), **RRHH**, **CRM**, **Proyectos** (§11). En F2, "Cobros" y "Pagos" pasan a vivir dentro de Tesorería y el enlace de Ventas/Compras se mantiene como atajo (ver I-04).

### 4.4 Mapa de rutas

Convenciones: `/<módulo>/<recurso>` listado; `/new` alta; `/:id` ficha (lectura y, si el estado y el permiso lo permiten, edición en la misma ruta); filtros del listado en la query string, validados con Zod (`useListParams`). Rutas privadas dentro de `AppShell`; guard de sesión (redirige a `/login?next=`) y `PermissionGate` por ruta (sin permiso: pantalla `403`; recurso de otra empresa: `404`).

| Ruta | Pantalla | Notas |
|---|---|---|
| `/login` | Inicio de sesión | Pública. Lee `?next=` (solo rutas internas). |
| `/forgot-password` | Solicitar recuperación | Pública. Respuesta siempre neutra (202). |
| `/reset-password?token=` | Nueva contraseña | Pública. |
| `/` | Dashboard | |
| `/account/password` | Cambiar contraseña propia | |
| `/sales/quotes`, `/sales/quotes/new`, `/sales/quotes/:id` | Presupuestos | `?customer_id=&status=&date_from=...` |
| `/sales/orders`, `/sales/orders/new`, `/sales/orders/:id` | Pedidos | |
| `/sales/deliveries`, `/sales/deliveries/new?order_id=`, `/sales/deliveries/:id` | Albaranes | El alta siempre parte de un pedido. |
| `/sales/invoices`, `/sales/invoices/new`, `/sales/invoices/generate?source_type=&source_ids=`, `/sales/invoices/:id` | Facturas | `generate` = asistente de facturación desde pedidos/albaranes. |
| `/purchases/orders`, `/new`, `/:id` | Órdenes de compra | |
| `/purchases/receipts`, `/new?order_id=`, `/:id` | Recepciones | |
| `/purchases/invoices`, `/new`, `/generate`, `/:id` | Facturas de proveedor | |
| `/treasury/payments`, `/treasury/payments/new?direction=&partner_id=&document_id=`, `/treasury/payments/:id` | Cobros y pagos | |
| `/inventory/stock` | Stock por producto y almacén | |
| `/inventory/stock/:productId/kardex` | Kardex de un producto | `?warehouse_id=&date_from=` |
| `/inventory/moves` | Movimientos (listado global) | |
| `/inventory/adjustments`, `/new`, `/:id` | Ajustes | |
| `/inventory/warehouses`, `/inventory/warehouses/:id` | Almacenes | Ficha en panel lateral (cajón) |
| `/masters/customers`, `/new`, `/:id` | Clientes | |
| `/masters/suppliers`, `/new`, `/:id` | Proveedores | |
| `/masters/products`, `/new`, `/:id` | Productos | |
| `/masters/categories` | Categorías (árbol) | CRUD en la misma pantalla |
| `/masters/uoms` | Unidades y conversiones | |
| `/masters/taxes` | Impuestos | |
| `/masters/currencies`, `/masters/currencies/:code` | Monedas y tipos de cambio | |
| `/masters/payment-terms` | Condiciones y métodos de pago | Dos pestañas |
| `/reports/sales` | Informe de ventas | |
| `/settings/company` | Datos de empresa y ajustes | Pestañas: Empresa, Ajustes, Logotipo |
| `/settings/users`, `/settings/users/new`, `/settings/users/:id` | Usuarios | |
| `/settings/roles`, `/settings/roles/new`, `/settings/roles/:id` | Roles y permisos | |
| `/settings/series` | Series de numeración | |
| `/settings/fiscal-years` | Ejercicios fiscales | |
| `/settings/audit` | Consulta de auditoría | |
| `/settings/system` | Estado del sistema | |
| `/403`, `/404`, `*` | Sin permiso, no encontrado | |

Reglas de navegación:
- Los listados conservan filtros, orden y página en la URL, de modo que "Atrás" desde una ficha devuelve al listado con el mismo estado y el enlace se puede compartir.
- Al **crear** un documento se navega a `/:id` del documento creado (la API devuelve el recurso); al guardar un borrador se permanece.
- Un documento no editable por estado/permiso se muestra en modo lectura en la misma ruta (sin `/edit`).
- Los `prefetch` de TanStack Query se hacen al pasar el ratón/foco por las filas de un listado.

---

## 5. Catálogo de componentes de dominio

Los componentes viven en `apps/web/src/shared/components/` (nombres de `02-arquitectura.md` §4) y se construyen sobre Mantine. Reglas comunes:

- Todo texto sale de i18n (`useTranslation`); nada literal en JSX.
- Todo componente interactivo define **normal, hover, activo (pressed), foco, deshabilitado y error**. Los de Mantine ya los traen con los tokens de §3; solo se detalla lo que añade cada componente.
- Todo componente que muestra datos define **carga (skeleton), vacío, error y contenido largo** (truncado con `title`/tooltip y `min-width: 0`; nunca desbordar la celda).
- Los permisos ocultan o desactivan (§6), pero la autoridad es el servidor.

### 5.1 `DataTable` — listado genérico (patrón 1)

TanStack Table v8 *headless* en modo manual (paginación, orden y filtros **en servidor**, RNF-REN-004) renderizada con `Table` de Mantine.

```ts
<DataTable<Row>
  queryKey="sales.invoices"            // TanStack Query
  columns={ColumnDef<Row>[]}           // meta: { align, type: 'money'|'qty'|'date'|'status'|'text', sortKey, defaultHidden, minWidth }
  fetcher={(params: ListParams) => Page<Row>}   // params desde useListParams (URL)
  filters={FilterDef[]}                // render de la FilterBar
  rowHref={(row) => `/sales/invoices/${row.id}`}
  bulkActions={BulkAction[]}           // opcional
  exportUrl="/sales/invoices/export"   // visible si permiso .export
  emptyState={...}  permission={{ view, export }}
/>
```

**Anatomía** (de arriba a abajo):

1. **Barra de herramientas**: búsqueda `q` (debounce 300 ms, `/` la enfoca), botón "Filtros" con contador, selector de columnas, **Exportar CSV** (descarga directa por enlace, mismos filtros, `Content-Disposition`), botón primario "Nuevo ...".
2. **Chips de filtros activos** (quitables con teclado; "Limpiar todo").
3. **Cabecera de tabla** sticky (`th scope="col"`, orden con `aria-sort` y botón, indicador de dirección con icono + `aria-label`). Orden múltiple no se ofrece en F1 (el API lo admite; se usa un único criterio, más claro).
4. **Cuerpo**: filas con altura mínima `--erp-row-h`. Celdas: importes y cantidades a la derecha con cifras tabulares; fechas con formato de empresa; estados con `StatusBadge`; terceros como texto con el código atenuado debajo (solo en filas ≥ 38 px).
5. **Barra de acciones masivas** (reemplaza a la barra de herramientas cuando hay selección): "N seleccionados" + acciones + "Seleccionar los N de la página" / "Seleccionar todos los N resultados" (solo si la acción es de servidor y el endpoint lo admite) + "Cancelar".
6. **Pie**: total de resultados (`total`), selector de tamaño de página (25 / 50 / 100, máximo 100) y paginación. Anuncia con `aria-live` "Mostrando 26 a 50 de 1.234".

**Filtros por listado** (todos sincronizados en la URL; nombres = parámetros de la API):

| Listado | Filtros |
|---|---|
| Presupuestos | estado (incluye `expired`), cliente, vendedor, fecha desde/hasta, importe desde/hasta, `q` |
| Pedidos | estado, estado de entrega, estado de facturación, cliente, vendedor, fecha, fecha prometida, importe, `q` |
| Albaranes | estado, cliente, pedido, almacén, fecha, "solo sin facturar", `q` |
| Facturas (venta) | tipo (factura/rectificativa), estado, estado de cobro (incluye vencida), cliente, vendedor, fecha, vencimiento, importe, serie, `q` |
| Órdenes de compra | estado, proveedor, fecha, fecha esperada, importe, `q` |
| Recepciones | estado, proveedor, orden, almacén, fecha, "solo sin facturar", `q` |
| Facturas de proveedor | estado, estado de pago, proveedor, fecha, vencimiento, importe, `q` (número interno o del proveedor) |
| Cobros y pagos | dirección, tercero, estado, método, fecha, importe, `q` |
| Stock | producto, almacén, categoría, "solo con stock", "solo negativo", `q` |
| Movimientos | producto, almacén, tipo, fecha, origen |
| Ajustes | estado, almacén, fecha |
| Clientes / Proveedores | activo, vendedor (clientes), `q` |
| Productos | tipo, categoría (con descendientes), activo, `q` (SKU, nombre, código de barras) |
| Usuarios | activo, rol, `q` |
| Auditoría | usuario, entidad, id de entidad, acción, fecha |

**Selección masiva y acciones por lote (F1)**: solo donde el API ya lo permite **sin endpoint nuevo**. Los endpoints son por documento, así que una acción masiva ejecuta una petición por elemento, secuencial, con barra de progreso y un informe final "12 correctos, 2 con error" (con la causa de cada error). Acciones masivas de F1:

| Listado | Acciones |
|---|---|
| Facturas de venta | **Generar PDF** (abre cada uno), **Exportar selección** (CSV cliente) |
| Albaranes validados / pedidos | **Facturar seleccionados** → abre el asistente `generate` con `source_ids` precargados (agrupar por cliente) |
| Facturas (borrador) | Eliminar borradores |
| Clientes, proveedores, productos | Activar / Desactivar |
| Usuarios | Activar / Desactivar (no a uno mismo) |

**Estados de la pantalla**

| Estado | Presentación |
|---|---|
| Carga inicial | Skeleton con la forma de la tabla (barra de herramientas real + 8 filas de skeleton). `aria-busy="true"` y texto oculto "Cargando". |
| Recarga (cambio de filtro/página) | Se conservan las filas anteriores con opacidad 0,6 y un `Loader` en la barra superior; no se vacía la tabla (evita saltos). |
| Vacío sin filtros | `EmptyState` con icono, "Aún no hay facturas" y botón "Crear la primera factura" (si hay permiso). |
| Vacío con filtros | "Ningún resultado con estos filtros" + botón "Limpiar filtros". |
| Error | `ErrorState` con el mensaje de Problem Details, `request_id` copiable y "Reintentar". El 403 es una pantalla de permiso; el 5xx conserva filtros. |
| Servidor dormido | `ServerWakeBanner` sobre la tabla; skeleton persistente (§5.13). |
| Contenido largo | Nombre de tercero truncado a 1 línea con tooltip; la columna de nombre es la elástica; resto con ancho fijo. En `< lg` la tabla hace scroll horizontal interno con la primera columna fija. |

**Teclado**: `Tab` entra en la tabla (región enfocable); `↑/↓` cambia de fila activa (roving tabindex, resaltado con anillo); `Enter` abre la ficha; `Espacio` marca/desmarca la fila; `Mayús+↑/↓` extiende la selección; `Ctrl+A` selecciona la página; `←/→` página anterior/siguiente (con `Alt`); `/` enfoca la búsqueda; `Esc` limpia la selección. Los atajos se declaran en `useHotkeys` con `aria-keyshortcuts` en los botones.

**Móvil**: cada fila se convierte en una **tarjeta** (título = número y tercero, línea secundaria = fecha e importe, insignia de estado); sin selección masiva.

### 5.2 `MasterForm` — formulario de maestro

Para clientes, proveedores, productos, almacenes, usuarios, roles, impuestos, etc. React Hook Form + Zod; el servidor valida de nuevo y devuelve errores por campo (`errors[].field`) que se mapean con `setError`.

- **Estructura**: página con cabecera (título, insignia activo/inactivo, acciones) y **secciones** en tarjetas (Datos generales, Direcciones, Contactos, Condiciones comerciales, Datos bancarios). En fichas con muchas secciones (cliente, producto) se usan **pestañas** con URL (`?tab=`), y la pestaña con errores se marca con un punto rojo + `aria-label`.
- **Layout de campos**: rejilla de 12 columnas; etiqueta encima (nunca solo placeholder), texto de ayuda debajo, error debajo en rojo con icono. Máximo 2 columnas de campos hasta `lg` (3 en `xl`).
- **Campos obligatorios**: se marcan con asterisco y `aria-required`; leyenda "* obligatorio" al principio.
- **Guardado**: botón primario "Guardar" fijo en una **barra de acciones inferior sticky** (con "Cancelar") que aparece al haber cambios (`isDirty`). `Ctrl+S` guarda. Al salir con cambios sin guardar se pide confirmar (`beforeunload` y bloqueo de navegación del router).
- **Concurrencia**: el formulario guarda `version`; un 409 `VERSION_CONFLICT` abre `ConflictDialog` (§5.12).
- **Duplicados**: `DUPLICATE_TAX_ID` con ajuste `warn` se muestra como **aviso** bajo el campo NIF con enlace a los coincidentes y no bloquea; con `block` es un error de campo. El campo NIF consulta `GET /partners/tax-id-check` al perder el foco.
- **Listas anidadas** (direcciones, contactos, cuentas bancarias): `useFieldArray` con tarjetas internas, "Añadir", "Eliminar" y radio "Principal". Exactamente una dirección fiscal principal (validación en el cliente y el servidor).
- **Desactivar en vez de borrar** (RF-MAE-013): el menú ⋯ ofrece "Desactivar" siempre y "Eliminar" solo si el servidor no responde `HAS_DEPENDENCIES`; si responde ese código se muestra "No se puede eliminar: tiene documentos asociados. ¿Desactivar?" con botón directo.
- **Estados**: carga (skeleton de secciones), error de carga (`ErrorState`), vacío (alta nueva: valores por defecto), solo lectura (sin permiso `edit`: campos de texto plano, sin barra de guardado).

### 5.3 `DocumentHeader` + `DocumentActions` — cabecera de documento con estado y acciones (patrón 2)

Una **cabecera fija (sticky bajo la cabecera de la app)** en todas las fichas de documento. Es el elemento más importante del sistema: cumple "el estado manda" (P4).

```
+----------------------------------------------------------------------------------------------+
| < Facturas                                                                                   |
| Factura FV-2026-0042   [Confirmado]   Cobro: [Parcial]          [ Registrar cobro ] [ ... v ] |
| Cliente: Ferretería Ríos S.L.  ·  12/11/2026  ·  Vence 12/12/2026  ·  Total 1.452,00 EUR     |
+----------------------------------------------------------------------------------------------+
```

| Parte | Contenido |
|---|---|
| Migas / volver | Enlace al listado con los filtros previos. |
| Título | Tipo + número. Sin número (factura en borrador): "Factura de venta (borrador)". `cancelled`: número tachado. |
| Insignias | Principal + derivadas (§3.2). |
| Resumen | Tercero (enlace a su ficha), fecha, vencimiento / fecha prometida, **total** siempre visible. |
| Acción primaria | **Una sola** acción destacada, la siguiente natural según estado y permiso (botón relleno). |
| Menú ⋯ | Acciones secundarias: duplicar, PDF, anular, eliminar borrador, ver auditoría. Las destructivas al final, en rojo con icono, separadas. |
| Aviso de estado | Cuando procede, una franja bajo la cabecera: "Factura confirmada: no se puede editar. Para corregirla, crea una rectificativa." (`Alert` informativo). Pedido con líneas sin stock: aviso ámbar. Presupuesto caducado: ámbar con botón "Reabrir". |

**Matriz estado → acciones** (primaria en negrita; permiso entre paréntesis; el botón se oculta si no hay permiso y no aplica la regla):

| Documento | Estado | Acciones |
|---|---|---|
| Presupuesto | `draft` | **Enviar** (`sales.quote.edit`) · Guardar · Duplicar · Anular (`…cancel`) · PDF |
| | `sent` | **Marcar aceptado** · Marcar rechazado · Volver a borrador (reopen) · Anular · PDF |
| | `accepted` | **Convertir en pedido** (`sales.order.create`; abre §5.4) · Duplicar · PDF |
| | `rejected` / `cancelled` | Duplicar · PDF (solo lectura) |
| | caducado (calculado) | **Reabrir** (pide nueva fecha de validez) · Duplicar · PDF |
| Pedido de venta | `draft` | **Confirmar** (`sales.order.approve`) · Guardar · Anular* · PDF |
| | `confirmed` | **Crear albarán** (`sales.delivery.create`) · Crear factura (`sales.invoice.create`) · Reintentar reserva · Anular (`…cancel`, con motivo) · PDF |
| | `closed` / `cancelled` | PDF (solo lectura) |
| Albarán | `draft` | **Validar** (`sales.delivery.approve`) · Guardar · Anular (`…cancel`) |
| | `validated` | **Crear factura** · PDF (con o sin precios) |
| Factura de venta | `draft` | **Confirmar** (`sales.invoice.approve`) · Guardar · Eliminar borrador (`…edit`) · PDF borrador (marca de agua) |
| | `confirmed` | **Registrar cobro** (si `amount_residual > 0`; `treasury.payment.create…`) · Crear rectificativa (`sales.invoice.create`) · PDF · Ver cobros |
| Orden de compra | `draft` | **Confirmar** (`purchasing.order.approve`) · Guardar · Anular |
| | `confirmed` / `received_partial` | **Registrar recepción** (`purchasing.receipt.create`) · Registrar factura · Dar por recibida (`close`, con motivo) · Anular (si sin recepciones) |
| | `received` | **Registrar factura** · Cerrar |
| Recepción | `draft` | **Validar** (`purchasing.receipt.approve`) · Guardar · Anular |
| | `validated` | Registrar factura desde esta recepción |
| Factura de proveedor | `draft` | **Confirmar** (`purchasing.invoice.approve`) · Guardar · Eliminar borrador |
| | `confirmed` | **Registrar pago** · Anular (`…cancel`, solo sin pagos, con motivo) |
| Ajuste de stock | `draft` | **Confirmar** (`inventory.adjustment.approve`) · Guardar · Anular |
| | `confirmed` | solo lectura; enlace a los movimientos generados |
| Cobro / pago | `posted` | Anular (`treasury.payment.cancel`, con motivo) |

\* La API solo define `DELETE` de borrador en facturas (venta y proveedor); en el resto de documentos un borrador se **anula** (`cancel`). Ver I-14.

**Reglas de las acciones**
1. Las acciones de transición envían `{ version }`. Mientras se ejecutan: botón con `loading`, resto de la cabecera deshabilitada.
2. Las acciones **irreversibles** abren `ConfirmDialog` con consecuencias (§5.12); las reversibles (Enviar, Marcar aceptado) se ejecutan directamente con toast de confirmación y opción "Deshacer" cuando la API lo permite (reopen).
3. Si hay cambios sin guardar en el formulario y se pulsa una transición, se **guarda primero** (`PATCH`) y luego se ejecuta la acción; si el guardado falla, no se ejecuta.
4. Una acción bloqueada por regla (no por permiso) se muestra deshabilitada con tooltip que explica el motivo ("No hay líneas", "Faltan cantidades pendientes", "El cliente está inactivo").
5. Los errores de transición `409` se muestran en un `Alert` de la cabecera con el texto del servidor y, si trae `errors[]` por línea (p. ej. `INSUFFICIENT_STOCK`), con una lista que enlaza a cada línea.

### 5.4 `GenerateDocumentDialog` — generar documento destino (patrón 4)

Asistente para "Crear albarán", "Crear factura", "Registrar recepción", "Registrar factura" y "Convertir presupuesto en pedido". Se abre como **modal ancho** (o ruta `/generate` para la facturación masiva).

- Carga `GET /…/{id}/pending-lines?for=delivery|invoice` y muestra una tabla: ☐ · Producto · Pedido · Entregado/Facturado · **Pendiente** · **A generar** (editable, precargado con lo pendiente, máximo = pendiente) · Reservado (solo albarán) · Aviso.
- Controles: "Todo lo pendiente" (por defecto) / "Elegir líneas". Para facturas: política "Lo entregado / Lo pedido" (`invoice_policy`), agrupar por cliente, fecha, serie (solo si hay más de una serie activa).
- Validaciones en vivo: cantidad > pendiente → error de campo (`QUANTITY_EXCEEDS_PENDING`); sin ninguna línea con cantidad → botón deshabilitado ("Nada que generar").
- En albarán: líneas de servicio no seleccionables ("Los servicios no se entregan", `SERVICE_LINE_NOT_DELIVERABLE`); líneas con reserva insuficiente muestran aviso ámbar "Reservado 3 de 10" (el albarán se puede crear en borrador; la validación fallará si no hay stock).
- Resultado: se crea el documento destino en **borrador** y se navega a él con toast "Albarán AL-2026-0007 creado desde PE-2026-0031". Para facturas masivas, lista de borradores creados con enlaces.
- Estados: carga (skeleton de tabla), error `NOTHING_TO_INVOICE` / `MIXED_CUSTOMERS` (alerta dentro del diálogo), éxito.

### 5.5 `LinesEditor` — editor de líneas de documento

Rejilla editable (TanStack Table + celdas controladas con React Hook Form `useFieldArray`). Se usa en presupuesto, pedido, factura de venta, orden de compra, factura de proveedor; con variantes de columnas en albarán, recepción y ajuste. Soporta 100 líneas sin lag (virtualización a partir de 60 filas).

**Columnas** (documentos comerciales)

| # | Columna | Tipo | Notas |
|---|---|---|---|
| 1 | `#` | texto | Número de línea (`sequence`); asa de arrastre con `Alt+↑/↓` como alternativa de teclado. |
| 2 | Producto | `ProductSelect` | Opcional (línea libre de texto o servicio). Al elegir, rellena descripción, unidad, precio (venta o compra), impuestos por defecto. |
| 3 | Descripción | texto multilínea | Por defecto el nombre del producto; editable. |
| 4 | Cantidad | `QuantityInput` | > 0. |
| 5 | Unidad | select | Solo unidades de la misma categoría que la base del producto (`UOM_CATEGORY_MISMATCH`). |
| 6 | Precio | `MoneyInput` | Cabecera de columna cambia: "Precio (sin imp.)" o "Precio (imp. incl.)". Hasta 6 decimales (`unit_price`). |
| 7 | Dto. % | `PercentInput` | 0 a 100. |
| 8 | Impuestos | chips multiselección | Solo impuestos de ámbito coherente (venta/compra), vigentes a la fecha del documento. Chip con nombre y tasa ("IVA 21 %"). |
| 9 | Importe | solo lectura | Subtotal de línea: `cantidad × precio × (1 − dto%)`, con la misma precisión de la moneda. |
| 10 | Acciones | iconos | Duplicar línea, eliminar. |
| — | *Solo lectura en pedido confirmado*: Reservado · Entregado · Facturado | solo lectura | Visibles en pedido (`qty_reserved`, `qty_delivered`, `qty_invoiced`) y orden de compra (`qty_received`, `qty_invoiced`). |
| — | *Coste* (solo con `view_cost`) | | En ajustes y recepciones. |

**Alta rápida (patrón 2)**: bajo la última fila siempre hay una **fila vacía de alta** con el foco en Producto. Se puede:
- teclear texto y elegir de la lista de resultados (`GET /products?q=`, debounce 250 ms, máx. 20 resultados);
- teclear o **escanear** un SKU o código de barras exacto y pulsar `Enter` → `GET /products/lookup?code=`: si existe, se añade la línea con cantidad 1 y el foco pasa a **Cantidad**; si ya hay una línea con ese producto, se ofrece (ajuste de usuario) sumar 1 a la existente. Si no existe: error en la celda "No existe ningún producto con el código X" sin perder el texto.
- pegar varias líneas desde una hoja de cálculo (`Ctrl+V` con columnas SKU, cantidad, precio) → previsualización de importación con errores por fila (sugerencia, F2).

**Teclado** (patrón ARIA de rejilla; `role="grid"`, una celda en tabulación por vez):

| Tecla | Acción |
|---|---|
| `Tab` / `Mayús+Tab` | Siguiente / anterior celda editable de la fila; al final de la fila pasa a la primera editable de la siguiente; en la última celda de la última fila, **crea una línea nueva** y entra en ella. |
| `Enter` | En una celda de texto/número: confirma y baja a la misma columna de la fila siguiente (como en una hoja de cálculo). En el `ProductSelect`: elige el resultado resaltado y salta a Cantidad. |
| `↑` / `↓` | Cambia de fila en la misma columna (si el campo es un número o texto simple; en selects abiertos navega por las opciones). |
| `F2` | Entra en edición de la celda (si estaba en modo navegación). |
| `Esc` | Cancela el cambio de la celda y vuelve a navegación; un segundo `Esc` sale de la rejilla hacia el formulario. |
| `Ctrl+Enter` | Añade una línea nueva debajo de la actual y enfoca Producto. |
| `Ctrl+D` | Duplica la línea actual. |
| `Ctrl+Supr` / `Ctrl+Retroceso` | Elimina la línea actual (con deshacer en toast, 8 s; sin diálogo). |
| `Alt+↑` / `Alt+↓` | Mueve la línea arriba/abajo. |
| `Ctrl+Z` | Deshace la última operación de línea (hasta 20 pasos, solo en esta sesión de edición). |

**Cálculo y vista previa**: los importes de línea y el panel de totales (§5.6) se recalculan en el cliente con `big.js` y la misma función que el servidor (`shared/lib/money.ts`), con debounce de 150 ms. Son una **vista previa**; tras guardar, el cliente sustituye los valores por `totals` y `line_subtotal` del servidor. Si difieren, se muestran los del servidor (sin avisos al usuario; se registra en consola/Sentry).

**Validación**: las reglas de §6.5 del API (`errors[].field = "lines[2].quantity"`) se asignan a la celda: borde rojo + icono + `aria-invalid` + mensaje en un popover al enfocar y en el resumen de errores. Una fila con error muestra un icono de aviso en la columna `#` con `aria-label` "La línea 3 tiene errores".

**Estados**

| Estado | Presentación |
|---|---|
| Vacío (documento nuevo) | Una sola fila de alta con el texto guía "Busca un producto por nombre, SKU o código de barras". |
| Carga | Skeleton con 3 filas. |
| Solo lectura (`status != draft` o sin permiso) | Misma rejilla sin controles ni fila de alta; las celdas son texto; columnas de seguimiento visibles. |
| Error de guardado | Resumen arriba con enlaces a la celda (`Enter` en el enlace enfoca la celda). |
| Muchas líneas | Altura máxima con scroll interno y cabecera sticky; el panel de totales queda siempre visible (sticky al pie del documento). |
| Contenido largo | La descripción se parte en varias líneas (la fila crece); los nombres de producto largos se truncan en la celda de selección. |

**Móvil / tablet vertical**: no se edita (§10). En lectura las líneas se muestran como lista de tarjetas.

### 5.6 `TotalsPanel` — totales, impuestos y precios con/sin impuestos

Panel a la derecha bajo las líneas (en `xs` apilado). `aria-live="polite"` con debounce de 500 ms ("Total: 546,76 euros").

```
                                         Base imponible        400,30
 Impuestos                               IVA 21 %  (400,30)     84,06
                                         IVA 4 %    (60,00)      2,40
                                         ---------------------------
                                         Subtotal             460,30
                                         TOTAL            546,76 EUR
 Vista previa; el total oficial lo calcula el servidor al guardar.
```

Regla de cálculo (`02-arquitectura.md` §8.5), reproducida solo para la vista previa:

1. Importe de línea = `round(cantidad × precio × (1 − dto/100), decimales de la moneda)`, `ROUND_HALF_UP`.
2. **Precios sin impuestos** (`prices_include_tax = false`): se agrupa por impuesto (o combinación), `base = Σ importes de línea`, `cuota = round(base × tasa/100)`. Total = Σ bases + Σ cuotas.
3. **Precios con impuestos incluidos**: por grupo de combinación de impuestos `G = Σ importes de línea`; `base = round(G / (1 + Σtasas/100))`; `cuotas = G − base` repartidas entre los impuestos del grupo proporcionalmente a la tasa (el último absorbe el resto). **Total = Σ G**, es decir, exactamente la suma de los precios introducidos.
4. Varios impuestos por línea (IVA + recargo, IVA + retención negativa): la retención aparece como línea negativa en el desglose y se resta del total.

Ejemplo verificado (3 líneas: 10 × 24,50 con dto. 10 % + IVA 21 %; 2 × 89,90 + IVA 21 %; 5 × 12,00 + IVA 4 %):

| | Precios sin impuestos | Precios con impuestos incluidos |
|---|---|---|
| Importes de línea | 220,50 · 179,80 · 60,00 | 220,50 · 179,80 · 60,00 |
| Grupo IVA 21 % | base 400,30 · cuota 84,06 | G 400,30 · base 330,83 · cuota 69,47 |
| Grupo IVA 4 % | base 60,00 · cuota 2,40 | G 60,00 · base 57,69 · cuota 2,31 |
| **Total** | **546,76** | **460,30** |

**Conmutador "Precios"** (cabecera del documento): `Sin impuestos | Impuestos incluidos`. Valor inicial de `default_prices_include_tax` de la empresa (RF/pregunta 7). Al cambiarlo con líneas ya introducidas, un diálogo avisa: "Los precios de las líneas no se modifican; pasarán a interpretarse como precios con impuestos incluidos. El total cambiará de 546,76 a 460,30". No se recalculan los precios. La etiqueta de la columna Precio y del panel cambia en consecuencia ("Base imponible" frente a "Total con impuestos incluidos", con el desglose "de los cuales IVA 21 %: 69,47").

Con documentos en moneda distinta de la base (F2): selector de moneda y tipo de cambio en la cabecera, y el total muestra también el contravalor en moneda base. En F1 el selector no se muestra (solo moneda base, `CURRENCY_NOT_SUPPORTED`).

### 5.7 `RelatedDocuments` y `Timeline`

**`RelatedDocuments`** (trazabilidad, P8): consume `GET /documents/{type}/{id}/related` (`origin` y `targets`) o el campo `related` del documento. Panel lateral (en `lg`+, columna derecha de 300 px) o sección plegable bajo el cuerpo (`< lg`).

```
 Documentos relacionados
 ORIGEN
   Presupuesto  PR-2026-0018   [Aceptado]    02/11/2026
 DESTINOS
   Albarán      AL-2026-0007   [Validado]    05/11/2026
   Albarán      AL-2026-0011   [Borrador]    12/11/2026
   Factura      FV-2026-0042   [Parcial]     12/11/2026
```

Cada elemento: icono del tipo + número (enlace) + `StatusBadge` + fecha. Vacío: "Sin documentos relacionados". Carga: 3 filas skeleton. Error: línea de error con "Reintentar" sin bloquear el documento.

**`Timeline`** (historial): lista vertical de eventos, el más reciente arriba, con icono por acción (`create`, `update`, `state_change`, `confirm`, `cancel`), texto ("Nico confirmó la factura · asignado FV-2026-0042"), fecha relativa con tooltip absoluto en la zona de la empresa y, para `update`, un detalle plegable con el cambio campo a campo (valor anterior → nuevo). Dos fuentes:

| Quién ve | Fuente | Contenido |
|---|---|---|
| Con `core.audit.view` (Admin, Gerente) | `GET /audit-logs?parent_entity_id=&entity_id=` | Historial completo con cambios campo a campo y `request_id`. Enlace "Ver en auditoría" (`/settings/audit?entity_id=`). |
| Resto de usuarios | Campos de la propia ficha (`created_at/by`, `updated_at/by`, `confirmed_at`) y `related` | Resumen mínimo: "Creado por … el …", "Confirmado el …". Ver I-13. |

Valores sensibles enmascarados (`"***"`) se muestran como "(oculto)". Los valores de importes se formatean según empresa; los de campos desconocidos, en monoespaciada.

### 5.8 `PartnerSelect` y `ProductSelect` — selectores con búsqueda

Basados en `Combobox`/`Select` de Mantine con búsqueda remota. Reglas comunes: escribir filtra en servidor (debounce 250 ms, mín. 1 carácter, `page_size=20`); `↑/↓` navegan; `Enter` elige; `Esc` cierra; **desplazamiento infinito** con "Mostrar más" accesible; el valor seleccionado se muestra en el campo y se puede borrar con `×` o `Supr`; el último estado se anuncia con `aria-live` ("12 resultados").

| | `PartnerSelect` (cliente / proveedor) | `ProductSelect` |
|---|---|---|
| Fuente | `GET /customers?q=&is_active=true` o `/suppliers` | `GET /products?q=&is_active=true` |
| Opción | **Nombre** · código atenuado · NIF · ciudad | **Nombre** · SKU en monoespaciada · unidad · precio de venta (o coste con permiso) |
| Atajo de código | — | `Enter` con texto exacto de SKU/código de barras → `GET /products/lookup?code=` |
| Inactivos | No se ofrecen; si el documento ya referencia uno, se muestra con insignia "Inactivo" y error `PARTNER_INACTIVE` / `PRODUCT_INACTIVE` al guardar | Igual |
| Alta rápida | Pie de lista "Crear cliente «texto»" (si `masterdata.customer.create`): abre un cajón con el formulario mínimo (nombre, NIF, dirección fiscal); al guardar, queda seleccionado | Pie de lista "Crear producto" (si permiso), igual |
| Tras elegir | Rellena condición y método de pago, direcciones, vendedor por defecto; muestra aviso ámbar si el cliente tiene `credit_limit` (F2) o está inactivo | Rellena descripción, unidad, precio, impuestos |
| Sin resultados | "Sin resultados para «texto»" + alta rápida | Igual |
| Error de red | Línea de error dentro de la lista con "Reintentar" | Igual |

Carga de datos adicional: la lista de productos devuelve `ProductListItem` (sin impuestos ni coste). Al elegir se hace un `GET /products/{id}` (con caché) para obtener `sale_tax_ids`, `standard_cost`, `uom_id`. Ver I-07.

### 5.9 Campos de importe, cantidad, porcentaje y fecha

| Componente | Reglas |
|---|---|
| `MoneyInput` | Texto (no `type=number`) con `inputmode="decimal"`, alineado a la derecha, cifras tabulares. Acepta coma o punto decimal y lo normaliza al locale de la empresa; al **perder el foco** formatea con los decimales de la moneda (precios unitarios hasta 6 si `unit_price`). Sufijo de moneda no editable (símbolo o código) en el borde derecho. Internamente trabaja con `string` decimal y `big.js`; **nunca** convierte a `number`. Rechaza más de un separador decimal, letras y signo salvo en campos que admiten negativos (ajustes). Emite siempre `"1234.50"` (formato de la API). Estados: normal, foco, error ("Importe no válido"), deshabilitado, solo lectura (texto plano). |
| `QuantityInput` | Igual que `MoneyInput` pero con decimales según la unidad (rounding de la `Uom`; 0 decimales en "Unidad", hasta 6 en el resto). Muestra la unidad como sufijo. Con `min > 0` y mensaje "La cantidad debe ser mayor que 0". Teclas `↑/↓` no cambian el valor (evita cambios accidentales con la rueda del ratón; `onWheel` bloqueado). |
| `PercentInput` | 0 a 100 con 2 decimales y sufijo "%". |
| `DateField` | `DateInput` de `@mantine/dates` con escritura libre en el formato de la empresa (`dd/mm/aaaa`), calendario en popover (icono, `Alt+↓`), "Hoy" calculado en la zona horaria de la empresa, `min`/`max` (p. ej. vencimiento ≥ fecha del documento). Valor `YYYY-MM-DD`. Teclas: `T` = hoy, `+`/`-` = día siguiente/anterior. |
| `DateRangeField` | Para filtros: dos `DateField` con presets (Hoy, Este mes, Mes anterior, Trimestre, Ejercicio). |
| Importes en tablas | Alineados a la derecha, `tabular-nums`, mismos decimales en toda la columna, negativos con signo "−" y color de error **más** el signo (nunca solo color). Moneda indicada en la cabecera de columna o en cada celda si hay varias. |

### 5.10 `StatusBadge` y `KpiCard`

`StatusBadge`: especificado en §3.2. Props: `kind: 'status'|'payment'|'delivery'|'invoice'|'receipt'`, `code`, `size: 'sm'|'md'`, `docType` (para el texto). Contiene `<span class="erp-badge">` con icono `aria-hidden` y texto visible; no depende del color.

`KpiCard` (dashboard):

```
+--------------------------------+
| Ventas del mes             (i) |   <- (i) tooltip con la definición (definition_key) — RF-INF-009
| 18.420,50 EUR                  |   <- cifra 24-30 px
| ▲ 12,4 % vs mes anterior       |   <- delta con icono y texto, colores AA
| Actualizado 09:41              |   <- computed_at
+--------------------------------+
```

- La tarjeta entera es un enlace a `link` (listado filtrado) cuando la API lo da.
- Delta: sube/baja con icono y signo; para "facturas vencidas" subir es **malo** (rojo) y para "ventas" subir es bueno (verde): el sentido lo decide el KPI, no el signo.
- Estados: carga (skeleton de cifra), error (icono de aviso + "No disponible", `aria-label`; el resto del dashboard sigue), sin permiso (la tarjeta no se muestra), sin datos ("0" con texto "Sin ventas este mes").
- Contenido largo: cifras grandes (≥ 1.000.000) se abrevian solo por debajo de 360 px de ancho de tarjeta; nunca se truncan.

### 5.11 Estados de carga, vacío y error

| Componente | Uso | Anatomía |
|---|---|---|
| `Skeleton*` | Carga inicial de listados, fichas, tarjetas | Bloques del color `--erp-bg-subtle`, sin animación con `prefers-reduced-motion`. Reproducen el layout final para evitar saltos (CLS). `aria-busy`. |
| `EmptyState` | Listado o sección sin datos | Icono 32 px (decorativo), título, una línea de ayuda, acción primaria opcional. Variante "sin resultados de filtro". Variante "sin permiso para esta sección". |
| `ErrorState` | Fallo de carga | Icono de aviso, mensaje en español del Problem Details (`detail`), botón "Reintentar", **ID de petición** (`request_id`) copiable. 403: "No tienes permiso para ver esto" sin botón de reintentar. 404: "No existe o no está disponible en esta empresa" (la API no distingue). 500: texto genérico, sin detalles internos. |
| `InlineError` | Error dentro de un panel (relacionados, historial) | Una línea con icono + "Reintentar". |
| `Loader` | Acciones en curso | Dentro del botón (`loading`) y barra de progreso fina bajo la cabecera para recargas de datos. |

### 5.12 Confirmaciones y diálogos

Todos con `Modal` de Mantine: foco atrapado, `Esc` cierra (salvo en ejecución), foco inicial en el botón **seguro** (Cancelar) para las acciones destructivas e irreversibles; título como `h2`, descripción referenciada con `aria-describedby`.

**`ConfirmDialog` — acción irreversible (patrón 3)**

```
+--------------------------------------------------------------+
|  Confirmar factura                                       [x] |
|--------------------------------------------------------------|
|  Se va a confirmar la factura de Ferretería Ríos S.L.        |
|  por 546,76 EUR.                                             |
|                                                              |
|  ● Se asignará el número definitivo FV-2026-0043.            |
|  ● La factura no se podrá editar. Solo se corrige con        |
|    una rectificativa.                                        |
|  ● Vence el 12/12/2026 (30 días).                            |
|                                                              |
|                         [ Cancelar ]  [ Confirmar factura ]  |
+--------------------------------------------------------------+
```

La lista de consecuencias es **específica por acción** (clave i18n `confirm.<doc>.<action>.consequences`). Catálogo:

| Acción | Consecuencias que se listan |
|---|---|
| Confirmar factura de venta | Número definitivo (si se conoce la serie, se muestra el próximo `next_number` como "se asignará FV-2026-0043 o el siguiente disponible"); inmutable; vencimientos generados; fecha no anterior a la última factura de la serie. |
| Confirmar pedido | Se reserva stock disponible (se indica "se reservarán X de Y unidades" si ya se puede calcular); queda pendiente lo no disponible. |
| Validar albarán | Se descontará stock de N productos del almacén X; no se podrá anular; consume las reservas. |
| Validar recepción | Se incrementará stock y se recalculará el coste medio de N productos; no se podrá anular. |
| Confirmar factura de proveedor | Número interno; vencimientos; se comprueba duplicado de número del proveedor. |
| Confirmar ajuste | Variación de stock por producto (resumen: +12 uds, −3 uds; valor estimado con permiso `view_cost`); requiere motivo; se registra en auditoría. |
| Anular documento | Pide **motivo** obligatorio (campo de texto, mín. 3 caracteres) cuando la API lo admite (`reason`); consecuencias específicas (libera reservas, reabre pendiente, etc.). |

**Confirmación destructiva** (borrar borrador, eliminar maestro, desactivar usuario): botón del color de peligro y, para borrados con efecto grande (p. ej. eliminar un rol con usuarios), campo "Escribe ELIMINAR para confirmar" (no en el resto, para no frenar). Texto: qué se elimina, que no se puede deshacer o, si es desactivar, que se puede reactivar.

**`ConflictDialog` (409 `VERSION_CONFLICT`, patrón 5)**: "Otra persona ha modificado este documento (Ana, hace 2 min). Tus cambios no se han guardado." Acciones: **Recargar documento** (primaria; descarta cambios locales tras mostrarlos), **Ver mis cambios** (lista campo a campo de lo editado localmente, copiable), **Cancelar** (permanece en el formulario con los cambios, deshabilitado el guardado). Nunca sobrescribe automáticamente.

**`SessionTimeoutDialog`**: aviso 2 minutos antes de caducar la sesión por inactividad: "Tu sesión caducará en 2:00". Botón "Continuar sesión" (renueva con una petición ligera), "Cerrar sesión". Si caduca con trabajo sin guardar, el borrador del formulario se conserva en `sessionStorage` y se restaura tras volver a iniciar sesión (solo campos de texto del documento; sin datos sensibles).

### 5.13 Toasts, avisos y banners

| Tipo | Componente | Uso | Reglas |
|---|---|---|---|
| Toast de éxito | `@mantine/notifications` | "Factura FV-2026-0043 confirmada", "Guardado" | 4 s; `role="status"`; icono + texto; con enlace al documento cuando aplica; **no** para guardados en borrador silenciosos (indicador "Guardado hace un momento" en la barra). |
| Toast de error | ídem | Error no asociable a un campo (red, 500) | Persistente hasta cerrar o 10 s; `role="alert"`; con `request_id` copiable. |
| Toast con deshacer | ídem | Eliminar línea, desmarcar | 8 s con botón "Deshacer". |
| Alerta en página | `Alert` | Estado del documento, advertencias (cliente inactivo, duplicado de NIF), errores de transición | Persistente, no se cierra solo, icono + título + texto. |
| `ErrorSummary` | `Alert` + lista | Errores de validación tras un envío | Arriba del formulario; título "Hay 2 errores en el formulario"; cada elemento es un enlace que enfoca el campo; recibe el foco al aparecer. |
| `ServerWakeBanner` (patrón 6) | Banner bajo la cabecera | La primera petición tarda más de 3 s | "Arrancando el servidor, puede tardar hasta un minuto." con indicador de progreso indeterminado, `role="status"`; reintenta `/health` con backoff (1, 2, 4, 8 s); se cierra solo al responder; tras 90 s sin respuesta cambia a error con "Reintentar". Mientras tanto las pantallas muestran skeleton, no error. |
| Banner de sesión | Banner | Sesión caducada (401 `SESSION_EXPIRED`) | Redirige a `/login?next=` con mensaje "Tu sesión ha caducado". |
| Banner offline | Banner | `navigator.onLine === false` | "Sin conexión. Los cambios no se guardarán." y deshabilita los botones de guardado. |

### 5.14 Otros componentes transversales

| Componente | Descripción |
|---|---|
| `PermissionGate` | `<PermissionGate perm="sales.invoice.approve" fallback="hide"|"disable"|node>`; `usePermissions().can(code)`. Solo cosmético. |
| `PageHeader` | Migas + `h1` + descripción + acciones de página (máx. 1 primaria + menú ⋯). |
| `FilterBar` | Controles de filtro con `Popover` ("Filtros") y chips. |
| `DocumentSummaryCard` | Tarjeta con tercero (nombre, NIF, dirección fiscal) para cabeceras de documento; muestra la **instantánea** (R-10) en documentos confirmados. |
| `AmountCell` | Celda de importe con signo, decimales y moneda. |
| `Money`, `Qty`, `DateText` | Componentes de solo lectura con formato de empresa para evitar `Intl` repartido. |
| `CopyButton` | Para `request_id`, URLs de restablecimiento, IBAN. |
| `HotkeysHelp` | Diálogo `?` con la lista de atajos de la pantalla actual y los globales (§9). |

---

## 6. Permisos en la interfaz

- `/auth/me` entrega `permissions: string[]` de la empresa activa. `usePermissions().can('sales.invoice.approve')`.
- **Navegación**: un elemento sin `view` no se muestra. Si un grupo se queda vacío, desaparece.
- **Botones**: sin permiso, **se ocultan** las acciones que el usuario nunca podrá usar (p. ej. "Confirmar factura" para el rol Almacén) y **se deshabilitan con tooltip** las que dependen de una regla ("No hay líneas").
- **Campos**: sin `…edit`, la ficha se muestra en lectura. Sin `masterdata.product.view_cost`, desaparecen costes, valoración y márgenes (columnas y campos), no se muestran vacíos ni con "***".
- **Rutas**: acceso directo por URL sin permiso → pantalla 403 amable con enlace al inicio. El servidor sigue siendo la autoridad (RNF-SEG-004): un 403 inesperado durante una acción se muestra como toast de error y se refresca `/auth/me`.
- **Datos sensibles de F3** (RRHH) seguirán la misma técnica con permisos propios.
- **Empleado** y roles sin ningún `view` de negocio ven un dashboard vacío con "Bienvenido" y accesos a su cuenta (F1: solo cambiar contraseña).

---

## 7. Wireframes de las pantallas del MVP

Leyenda: `[ Texto ]` botón · `[Texto____]` campo de texto · `[Texto  v]` selección · `[x]` casilla marcada · `( )`/`(o)` radio · `[Estado]` insignia con icono · `<enlace>` · `*` obligatorio · `...` contenido que se repite. Cada pantalla indica los endpoints de `03-api.md` de los que sale cada dato. Salvo en el dashboard, se dibuja solo el área de contenido (el shell es el de §4.1). Ancho de referencia: 1280 px (menú expandido).

### 7.1 Inicio de sesión (`/login`) — RF-NUC-001, RF-NUC-010

```
+----------------------------------------------------------------------------------+
|                                                          (sol/luna)  Idioma: ES  |
|                                                                                  |
|                         +----------------------------------+                     |
|                         |   [ERP]  Gestión de empresa      |                     |
|                         |                                  |                     |
|                         |   Iniciar sesión                 |  <- h1              |
|                         |                                  |                     |
|                         |   Correo electrónico *           |                     |
|                         |   [ nico@empresa.com           ] |  autocomplete=email |
|                         |   Contraseña *                   |                     |
|                         |   [ ••••••••••••          (ojo)] |  mostrar/ocultar    |
|                         |                                  |                     |
|                         |   [ Entrar                     ] |  Enter envía        |
|                         |   <He olvidado mi contraseña>    |                     |
|                         +----------------------------------+                     |
|                                                                                  |
|   [ Arrancando el servidor, puede tardar hasta un minuto... ]  <- ServerWake     |
+----------------------------------------------------------------------------------+
```

| Estado | Presentación |
|---|---|
| Error `401 INVALID_CREDENTIALS` | `Alert` rojo sobre el formulario: "Correo o contraseña incorrectos". No indica cuál falla. Foco al `Alert`. |
| `429 ACCOUNT_LOCKED` (**ya no se emite**, ver docs/03: la cuenta bloqueada responde `401 INVALID_CREDENTIALS`; mostrar un mensaje genérico) | `Alert` ámbar: "Cuenta bloqueada temporalmente por demasiados intentos. Vuelve a intentarlo en 14 min." con `Retry-After` convertido a minutos; botón deshabilitado con cuenta atrás. |
| `429 TOO_MANY_ATTEMPTS` | "Demasiados intentos desde esta red. Espera un minuto." |
| Primera petición lenta | `ServerWakeBanner`; el botón "Entrar" muestra `loading`. |
| Sesión caducada | Mensaje informativo arriba: "Tu sesión ha caducado. Vuelve a entrar." y `?next=` conservado. |
| Accesibilidad | `autocomplete="username"`/`"current-password"`, errores asociados con `aria-describedby`, foco inicial en el correo. Sin captcha. |

**Recuperar contraseña** (`/forgot-password`): campo de correo y "Enviar enlace"; **siempre** responde "Si el correo existe, recibirás un enlace válido durante 1 hora" (`202`). **Nueva contraseña** (`/reset-password?token=`): contraseña nueva + repetir, medidor de requisitos (mínimo 10 caracteres, `PASSWORD_TOO_WEAK` con explicación), error `TOKEN_INVALID_OR_EXPIRED` con enlace para pedir otro. Sin SMTP configurado (S-09), el administrador entrega el enlace a mano desde la ficha de usuario (§7.18).

### 7.2 Dashboard (`/`) — RF-INF-001

Muestra el shell completo y los 4 KPIs de F1. Las listas inferiores usan los listados con filtros precargados (sin endpoints nuevos).

```
+-----------------------------------------------------------------------------------------------+
| [=] [ERP]  [ Distribuciones Norte S.L.  v ]   [ Buscar o ejecutar...   Ctrl+K ]  (?) (luna) Nico v |
+--------------+--------------------------------------------------------------------------------+
| INICIO       |  Buenos días, Nico                                          Actualizado 09:41  [↻]  |
| > Dashboard  |                                                                                |
| VENTAS       |  +---------------------+ +---------------------+ +-------------------+ +--------+|
|  Presupuestos|  | Ventas del mes  (i) | | Facturas vencidas(i)| | Pedidos pend. (i) | |Sin stock||
|  Pedidos     |  | 18.420,50 EUR       | | 6.310,00 EUR        | | 14                | | 7  (i) ||
|  Albaranes   |  | ▲ 12,4 % vs anterior| | ▼ 3 facturas        | | por entregar      | |productos||
|  Facturas    |  | Actualiz. 09:41     | | Actualiz. 09:41     | | Actualiz. 09:41   | | 09:41  ||
|  Cobros      |  +---------------------+ +---------------------+ +-------------------+ +--------+|
| COMPRAS    v |                                                                                |
| INVENTARIO v |  +-----------------------------------------+ +-------------------------------+ |
| MAESTROS   v |  | Facturas vencidas              <Ver todas>| | Pedidos pendientes de entrega | |
| INFORMES   v |  | FV-2026-0031 Ferretería Ríos    1.210,00  | | PE-2026-0044 Obras Sur   [Parc]| |
| CONFIGURAC.v |  |   [Vencida] hace 12 días                  | | PE-2026-0046 Bar Plaza   [Pend]| |
|              |  | FV-2026-0035 Taller Mena          450,00  | | PE-2026-0047 Hotel Mar   [Pend]| |
|              |  |   [Vencida] hace 4 días                   | | ...                            | |
|              |  | ... (5 filas)                             | |             <Ver todos>        | |
|              |  +-----------------------------------------+ +-------------------------------+ |
|              |                                                                                |
|              |  +-----------------------------------------+ +-------------------------------+ |
|              |  | Ventas por cliente (este mes)  <Informe>| | Accesos rápidos               | |
|              |  | Ferretería Ríos  ████████████  4.200,00 | | [+ Nueva factura]             | |
|              |  | Obras Sur        ████████      2.980,00 | | [+ Nuevo presupuesto]         | |
|              |  | Hotel Mar        █████         1.760,00 | | [+ Nuevo cliente]             | |
|              |  | (top 5, tabla alternativa accesible)    | | [+ Ajuste de stock]           | |
|              |  +-----------------------------------------+ +-------------------------------+ |
+--------------+--------------------------------------------------------------------------------+
```

| Elemento | Origen y reglas |
|---|---|
| 4 KPI | `GET /dashboard` → `KpiOut[]`. Solo se muestran los que la API devuelve para el usuario. Tooltip `(i)` con la definición (`definition_key`). Clic = `link`. Fecha `computed_at`. Cuarto KPI en F1: "Productos sin stock" (`definition_key = kpi.products_without_stock`); en F2 pasa a "Bajo el mínimo". |
| Facturas vencidas | `GET /sales/invoices?payment_status=overdue&sort=date&page_size=5`. Si el usuario no tiene `sales.invoice.view`, el panel no aparece. |
| Pedidos pendientes | `GET /sales/orders?status=confirmed&delivery_status=pending&delivery_status=partial&page_size=5&sort=promised_date`. |
| Ventas por cliente | `GET /reports/sales?group_by=customer&date_from=<inicio mes>&date_to=<hoy>`. Barras horizontales (`@mantine/charts` `BarChart`) con color primario único, valores en etiquetas y **tabla alternativa** accesible (botón "Ver como tabla"). Si no hay `reporting.sales.view`, no aparece. |
| Accesos rápidos | Solo las acciones con permiso `create`. |
| Tarjetas por rol | El contenido sigue los permisos (RF-INF-001 "por rol"): Almacén ve stock y pedidos pendientes; Compras ve compras (F2 añade KPI); Contabilidad ve vencidas. Sin ningún KPI ni panel permitido: tarjeta de bienvenida con enlaces a su cuenta. |
| Estados | Carga: skeleton por tarjeta (cada una carga y falla de forma independiente). Error: la tarjeta muestra "No disponible" + "Reintentar". Sin datos: "Sin facturas vencidas" con icono de verificación. |
| Servidor dormido | Banner de arranque y skeletons hasta responder. |

### 7.3 Listado de clientes (`/masters/customers`) — RF-MAE-001, 013

```
 Maestros > Clientes
 Clientes                                              [ Importar (F2) ] [ Exportar CSV ] [ + Nuevo cliente ]
 [ Buscar por nombre, código o NIF...  /]  [ Filtros (1) ]  [ Columnas ]     Activo: Sí [x]
 +--------------------------------------------------------------------------------------------------+
 |[ ]| Código  ▲ | Nombre / razón social       | NIF         | Ciudad     | Correo           | Estado   |
 +---+-----------+-----------------------------+-------------+------------+------------------+----------+
 |[ ]| C-00001   | Ferretería Ríos S.L.        | B12345678   | Sevilla    | admin@rios.es    | [Activo] |
 |[ ]| C-00002   | Obras y Reformas Sur S.A.   | A87654321   | Málaga     | info@obrassur.es | [Activo] |
 |[ ]| C-00003   | Hotel Mar Azul S.L.         | B55512345   | Cádiz      | compras@mar.es   | [Inactivo]|
 | ...                                                                                              |
 +--------------------------------------------------------------------------------------------------+
 Mostrando 1 a 25 de 318            Filas: [25 v]          [<] 1 2 3 ... 13 [>]
```

- Datos: `GET /customers` (`PartnerListItem`). Orden por defecto: nombre. Filtro "Activo" por defecto en "Sí".
- Acciones masivas: Activar / Desactivar. Menú de fila (⋯): Abrir, Duplicar, Nuevo presupuesto para este cliente, Desactivar.
- Vacío sin filtros: "Aún no hay clientes. Crea el primero o importa un CSV (F2)". Vacío con filtros: "Ningún cliente coincide".
- Importar CSV es F2 (RF-NUC-014): el botón no aparece en F1.
- Proveedores (`/masters/suppliers`) es idéntica con `GET /suppliers` y sin "vendedor".

### 7.4 Ficha de cliente (`/masters/customers/:id`) — RF-MAE-001/002/003

```
 < Clientes
 Ferretería Ríos S.L.   C-00001   [Activo]                  [ Guardar ]  [ ... v ]
 NIF B12345678 · Sevilla · Cliente desde 03/02/2025                       (Duplicar, Desactivar, Eliminar, Nuevo presupuesto)
 [ Datos generales ] [ Direcciones (2) ] [ Contactos (3) ] [ Condiciones ] [ Documentos ] [ Auditoría ]
 -------------------------------------------------------------------------------------------------
  DATOS GENERALES
  Código                 [C-00001      ]  (se autogenera si se deja vacío)
  Razón social *         [Ferretería Ríos S.L.                         ]
  Nombre comercial       [Ríos Ferretería                              ]
  NIF / ID fiscal        [B12345678     ]  (!) Ya existe otro tercero con este NIF: <C-00087 Ríos Hnos.>
  Correo   [admin@rios.es       ]   Teléfono [954 000 000]   Web [https://rios.es ]
  Moneda   [EUR v] (solo moneda base en F1)           [x] Es también proveedor  <Habilitar como proveedor>

  CONDICIONES COMERCIALES (pestaña "Condiciones")
  Condición de pago  [30 días v]   Método de pago [Transferencia v]
  Límite de crédito  [  5.000,00 EUR]   Vendedor [Ana López v]   Tarifa [(F2)]
```

| Pestaña | Contenido y datos |
|---|---|
| Datos generales | Campos de `PartnerIn`. Aviso de NIF duplicado (`warnings`, ámbar, no bloquea con `warn`). |
| Direcciones | Lista de tarjetas: tipo (fiscal / entrega), etiqueta, dirección, "Principal". Exactamente una fiscal principal. Alta, edición en cajón lateral, eliminar. |
| Contactos | Tabla editable inline: nombre, cargo, correo, teléfono, principal. |
| Condiciones | Pago, método, crédito, vendedor, notas. Datos bancarios del proveedor (IBAN con validación mod-97 y máscara de grupos de 4) solo en la ficha de proveedor. |
| Documentos | **Resumen del cliente**: enlaces a los listados filtrados (`/sales/quotes?customer_id=`, pedidos, facturas, cobros) con contadores. Saldo pendiente y consumo del límite de crédito requieren un endpoint que hoy no existe (sugerencia I-08); hasta entonces solo se muestran los enlaces. |
| Auditoría | `Timeline` (§5.7) con `entity_id` del cliente. Solo con `core.audit.view`. |

Estados: carga (skeleton), 404, inactivo (banner informativo "Cliente inactivo: no aparece en los selectores de nuevos documentos", con botón "Reactivar"), `HAS_DEPENDENCIES` al eliminar (ver §5.2), conflicto de versión (§5.12). El cliente puede ser a la vez proveedor (SA-12): la acción "Habilitar como proveedor" llama a `enable-supplier`; si el usuario no tiene `masterdata.supplier.create`, no se muestra.

### 7.5 Listado de productos (`/masters/products`) — RF-MAE-004/005

```
 Productos                                                   [ Exportar CSV ] [ + Nuevo producto ]
 [ Buscar por SKU, nombre o código de barras... /] [Tipo v] [Categoría v (incl. subcat.)] Activo:[Sí]
 +-------------------------------------------------------------------------------------------------+
 |[ ]| SKU ▲      | Producto                       | Tipo        | Categoría         | Ud.  |  Precio venta |
 +---+------------+--------------------------------+-------------+-------------------+------+---------------+
 |[ ]| TOR-M8-100 | Tornillo M8 (caja 100 uds)     | Almacenable | Ferretería > Tor. | caja |        24,50 |
 |[ ]| TAL-18V    | Taladro percutor 18V           | Almacenable | Herramientas      | ud.  |        89,90 |
 |[ ]| SRV-INST   | Instalación a domicilio        | Servicio    | Servicios         | h    |        45,00 |
 +-------------------------------------------------------------------------------------------------+
```

- Datos: `GET /products` (`ProductListItem`); filtro de categoría incluye descendientes. Columna de imagen miniatura opcional (oculta por defecto). El **escáner de código de barras** funciona en el buscador: `Enter` con código exacto abre la ficha (`/products/lookup`).
- Tipo con icono y texto (almacenable, consumible, servicio). Inactivos con insignia.
- Categorías (`/masters/categories`): vista de **árbol** (indentado con expansión por teclado, flechas ← →) y panel de detalle; alta de subcategoría; mover con selector de padre (no drag-and-drop obligatorio); error `CATEGORY_CYCLE` explicado.

### 7.6 Ficha de producto (`/masters/products/:id`)

```
 < Productos
 [img] Tornillo M8 (caja 100 uds)   TOR-M8-100   [Activo]  [Almacenable]            [ Guardar ] [ ... v ]
 [ General ] [ Precios e impuestos ] [ Stock ] [ Imagen ] [ Auditoría ]
 -------------------------------------------------------------------------------------------------
  General
   SKU *  [TOR-M8-100]   Nombre * [Tornillo M8 (caja 100 uds)                      ]
   Descripción [                                                                    ]
   Tipo * (o) Almacenable ( ) Consumible ( ) Servicio       Categoría [Ferretería > Tornillería v]
   Unidad base * [caja v]  (bloqueada si hay movimientos: UOM_LOCKED)   Unidad de compra [caja v]
   Código de barras [8412345678901]
  Precios e impuestos
   Precio de venta * [   24,50]   Coste estándar inicial * [  15,20]  (solo con permiso view_cost)
   Impuestos de venta   [IVA 21 % x] [+ añadir]       Impuestos de compra [IVA 21 % x] [+ añadir]
  Stock (solo con inventory.stock.view; lectura)
   En mano 480 · Reservado 120 · Disponible 360 · Por recibir 200      Coste medio 15,48 EUR
   [ Ver stock por almacén ]  [ Ver kardex ]
```

- `Stock` toma `stock_summary` de `GET /products/{id}`. El coste medio y el coste estándar solo si hay `view_cost`.
- Campos bloqueados por regla (`UOM_LOCKED`) con icono de candado y tooltip.
- Servicio: oculta unidad de stock, código de barras y pestaña Stock.
- Subida de imagen: `PUT /products/{id}/image`, hasta 1 MB, PNG/JPEG/WebP; errores `413` y `UNSUPPORTED_FILE_TYPE` con texto claro.

### 7.7 Presupuesto: editor (`/sales/quotes/:id`) — RF-VEN-001/002

Es el **patrón de documento** que reutilizan los demás documentos comerciales. Se dibuja completo una vez.

```
 < Presupuestos
+-----------------------------------------------------------------------------------------------+
| Presupuesto PR-2026-0018 [Borrador]                              [ Enviar ] [ Guardar ] [ ... v ]|  <- barra de estado (sticky)
| Ferretería Ríos S.L. · 02/11/2026 · Válido hasta 02/12/2026 · Total 546,76 EUR                 |
+-----------------------------------------------------------------------------------------------+
 [!] Hay 2 errores en el formulario:  <Línea 2: la cantidad debe ser mayor que 0>  <Cliente...>   <- ErrorSummary (si aplica)

 CABECERA                                                                   | DOCUMENTOS RELACIONADOS
  Cliente *        [Ferretería Ríos S.L. (C-00001)            v] [+]         |  Origen: —
  Dirección fiscal [C/ Real 12, 41001 Sevilla                  v]            |  Destinos: —
  Dir. de entrega  [Misma que la fiscal                        v]            |  (se rellena al convertir)
  Fecha *          [02/11/2026]    Válido hasta * [02/12/2026]               |
  Cond. de pago    [30 días v]     Método [Transferencia v]  Vendedor [Ana v]|
  Precios          (o) Sin impuestos  ( ) Impuestos incluidos                |

 LÍNEAS
 +----+------------------+--------------------------+--------+------+----------+------+-----------+----------+---+
 | #  | Producto         | Descripción              |Cantid. | Ud.  |   Precio | Dto% | Impuestos |  Importe |   |
 +----+------------------+--------------------------+--------+------+----------+------+-----------+----------+---+
 | 1  | TOR-M8-100  v    | Tornillo M8 (caja 100)   |  10,00 | caja |    24,50 |10,00 | [IVA 21%] |   220,50 | ⋯ |
 | 2  | TAL-18V     v    | Taladro percutor 18V     |   0,00 | ud.  |    89,90 | 0,00 | [IVA 21%] |     0,00 | ⋯ |
 |    |   (!) La cantidad debe ser mayor que 0                                                                |
 | 3  | [Buscar producto, SKU o código de barras...]   <- fila de alta, el foco empieza aquí                |
 +----+---------------------------------------------------------------------------------------------------+
  Ctrl+Enter nueva línea · Alt+↑/↓ mover · Ctrl+Supr eliminar · Tab avanza                                 

                                                          +--------------------------------------+
  Notas (visibles en el PDF)                              | Base imponible 21 %          400,30  |
  [                                      ]                |   IVA 21 %                    84,06  |
  Notas internas                                          | Base imponible 4 %            60,00  |
  [                                      ]                |   IVA 4 %                      2,40  |
                                                          | TOTAL                    546,76 EUR  |
                                                          | Vista previa; el total oficial lo    |
                                                          | calcula el servidor al guardar.      |
                                                          +--------------------------------------+
 HISTORIAL (colapsado)  ▸ Creado por Ana López el 02/11/2026 09:12
```

| Aspecto | Detalle |
|---|---|
| Origen de datos | `GET /sales/quotes/{id}` → `QuoteOut`. Guardado con `PATCH` (reemplazo completo de `lines`, `version`). Numerado al crear (RF-NUC-006), por eso el presupuesto en borrador **sí** muestra número. |
| Autoguardado | No. Guardado manual (`Ctrl+S`) más indicador "Cambios sin guardar" en la barra y aviso al salir. Evita contabilizar versiones y conflictos innecesarios. |
| Estados de la cabecera | Presupuesto `sent`: campos en solo lectura salvo "Reabrir"; `accepted`: botón "Convertir en pedido" (§7.8); caducado (calculado): franja ámbar "Este presupuesto caducó el 02/12/2026" + "Reabrir". |
| Errores | `422 PARTNER_INACTIVE`, `PRODUCT_INACTIVE`, `TAX_SCOPE_MISMATCH`, `UOM_CATEGORY_MISMATCH` se asignan a campo/celda y al resumen. |
| Moneda | Selector oculto en F1 (solo moneda base). |
| Teclado | `Ctrl+S` guardar; `Ctrl+Enter` línea nueva (en rejilla); `Alt+Enter` ejecuta la acción primaria (Enviar/Confirmar), con diálogo si procede. |
| Listado asociado | Columnas: Número, Fecha, Cliente, Válido hasta, Estado, Total, Vendedor. |

### 7.8 Conversión: presupuesto → pedido (`GenerateDocumentDialog`)

```
+-----------------------------------------------------------------------+
|  Convertir presupuesto PR-2026-0018 en pedido                    [x]  |
|-----------------------------------------------------------------------|
|  Se copiarán las 2 líneas y se conservará el vínculo con el presupuesto. |
|  Almacén de salida *   [Almacén central v]                             |
|  Fecha de entrega prometida   [15/11/2026]                             |
|                                                                        |
|  Líneas: TOR-M8-100 ×10 · TAL-18V ×2     Total 546,76 EUR              |
|                                                                        |
|                              [ Cancelar ]  [ Crear pedido (borrador) ] |
+-----------------------------------------------------------------------+
```

`POST /sales/quotes/{id}/convert-to-order` (`warehouse_id`, `promised_date`). Éxito: navega al pedido en borrador con toast "Pedido PE-2026-0031 creado desde PR-2026-0018". Errores: `QUOTE_NOT_ACCEPTED` (el botón ni aparece si no está aceptado), `ALREADY_CONVERTED` (alerta con enlace al pedido existente), `QUOTE_EXPIRED` al aceptar.

### 7.9 Pedido de venta (`/sales/orders/:id`) — RF-VEN-004

```
 < Pedidos
+-----------------------------------------------------------------------------------------------+
| Pedido PE-2026-0031 [Confirmado] Entrega: [Parcial] Facturación: [Pendiente]                    |
| Ferretería Ríos S.L. · 05/11/2026 · Entrega prometida 15/11/2026 · Total 546,76 EUR             |
|                                     [ Crear albarán ] [ Crear factura ] [ ... v ]                |
+-----------------------------------------------------------------------------------------------+
 [!] Hay 1 línea sin stock suficiente: reservado 3 de 10.  [ Reintentar reserva ]                 <- aviso ámbar

 Cabecera (solo lectura) ...                                      | DOCUMENTOS RELACIONADOS
                                                                  |  Origen: Presupuesto PR-2026-0018
 LÍNEAS                                                           |  Destinos:
 | # | Producto    | Cant.| Reserv.| Entreg.| Factur.| Pendiente | Importe |   |  Albarán AL-2026-0007 [Validado]
 | 1 | TOR-M8-100  | 10,00|   3,00 |   4,00 |   0,00 |      6,00 |  220,50 |   |  Albarán AL-2026-0011 [Borrador]
 | 2 | TAL-18V     |  2,00|   2,00 |   2,00 |   0,00 |      0,00 |  179,80 |   |
 | 3 | SRV-INST    |  5,00|      — |      — |   0,00 |      5,00 |  225,00 |   |  (servicio: cuenta como entregado)
                                                      TOTAL 546,76 EUR     |
 [ Líneas ] [ Albaranes y facturas ] [ Historial ]
```

- Datos: `OrderOut` (`delivery_status`, `invoice_status`, `qty_*`). Las columnas Reservado/Entregado/Facturado aparecen desde `confirmed`.
- El pedido `draft` es editable con el mismo editor del presupuesto, más campo **Almacén** y **Fecha prometida**.
- `Confirmar` abre diálogo con efectos (reserva de stock). En F2 el error `CREDIT_LIMIT_EXCEEDED` se resolverá con una solicitud de aprobación (no se diseña en F1).
- Anular: diálogo con motivo obligatorio; `ORDER_HAS_DELIVERIES_OR_INVOICES` se muestra explicado con enlaces a los documentos que lo impiden.
- Listado: Número, Fecha, Cliente, Entrega prometida, Estado, Entrega, Facturación, Total.

### 7.10 Albarán de venta (`/sales/deliveries/:id`) — RF-VEN-006

Se crea desde el pedido con `GenerateDocumentDialog` (§5.4):

```
+--------------------------------------------------------------------------------------+
|  Crear albarán desde PE-2026-0031                                              [x]   |
|--------------------------------------------------------------------------------------|
|  Almacén [Almacén central v]    Fecha [08/11/2026]    (o) Todo lo pendiente  ( ) Elegir |
|  [x] | Producto    | Pedido | Entregado | Pendiente | A entregar | Reservado           |
|  [x] | TOR-M8-100  | 10,00  |      4,00 |      6,00 | [  6,00]   | 3,00  (!) Reserva incompleta |
|  [ ] | SRV-INST    |  5,00  |      0,00 |      5,00 |      —     | Los servicios no se entregan |
|                                                  [ Cancelar ]  [ Crear albarán (borrador) ] |
+--------------------------------------------------------------------------------------+
```

La ficha del albarán es un documento más simple: cabecera (cliente, dirección de entrega, almacén, fecha, notas), líneas (producto, descripción, cantidad, unidad; `unit_cost` tras validar y con `view_cost`) y la barra de estado con **Validar**. El diálogo de validar lista el descuento de stock por producto y falla con `409 INSUFFICIENT_STOCK` mostrando la lista por línea ("TOR-M8-100: disponible 3, solicitado 6") y enlaces a las celdas. Entrega parcial: se pueden crear varios albaranes del mismo pedido (`QUANTITY_EXCEEDS_PENDING` en la celda).

### 7.11 Factura de venta: editor en borrador (`/sales/invoices/:id`) — RF-VEN-007/008/009

Mismo patrón que el presupuesto, con diferencias:

```
 < Facturas
+-----------------------------------------------------------------------------------------------+
| Factura de venta (borrador)  [Borrador]                         [ Confirmar ] [ Guardar ] [ ... v ]|
| Ferretería Ríos S.L. · 12/11/2026 · Vence 12/12/2026 (calculado) · Total 546,76 EUR             |
+-----------------------------------------------------------------------------------------------+
 CABECERA                                                              | DOCUMENTOS RELACIONADOS
  Cliente *   [Ferretería Ríos S.L. v]  Serie [FV v] (si hay >1)       |  Origen
  Fecha *     [12/11/2026]   Cond. de pago [30 días v]  Método [Transf.v]|    Pedido  PE-2026-0031 [Confirmado]
  Vencimientos: 12/12/2026  546,76   [Editar vencimientos...]           |    Albarán AL-2026-0007 [Validado]
  Precios    (o) Sin impuestos  ( ) Impuestos incluidos                 |  Destinos: —
 LÍNEAS (origen: pedido y albarán; las líneas facturadas muestran el vínculo)
 | # | Producto   | Descripción | Cantid. | Ud. | Precio | Dto% | Impuestos | Importe | Origen   |   |
 | 1 | TOR-M8-100 | Tornillo M8 |    4,00 | caja| 24,50  | 10,00| [IVA 21%] |   88,20 | AL-…0007 | ⋯ |
 | 2 | (+ añadir línea)                                                                                  |
                                                                   +-----------------------------+
                                                                   | Base 21 %           400,30 |
                                                                   | IVA 21 %             84,06 |
                                                                   | TOTAL           546,76 EUR |
                                                                   +-----------------------------+
```

- Numeración: el borrador no tiene número ("Factura de venta (borrador)"); el número se asigna al **confirmar** (`SalesInvoiceConfirmed`).
- Si la factura nace de `generate`, las líneas de pedido/albarán solo permiten **reducir** la cantidad hasta el pendiente (`QUANTITY_EXCEEDS_PENDING`) y muestran el documento de origen; las líneas libres son editables.
- Diálogo **Confirmar** (§5.12) con número previsto, inmutabilidad y vencimientos. Errores del servidor: `DATE_BEFORE_LAST_INVOICE` (con la fecha mínima en el texto y botón "Usar esa fecha"), `FISCAL_YEAR_CLOSED` / `NO_FISCAL_YEAR` (con enlace a Ejercicios fiscales si tiene permiso), `EMPTY_INVOICE`, `QUANTITY_EXCEEDS_PENDING`.
- Eliminar borrador: libera las cantidades facturadas del pedido/albarán (lo dice el diálogo).
- PDF de borrador con marca de agua "BORRADOR".

**Asistente de facturación** (`/sales/invoices/generate?source_type=delivery&source_ids=…`): tabla con documentos origen agrupados por cliente, casilla "Agrupar albaranes del mismo cliente en una factura", política (entregado/pedido), fecha y serie, y una vista previa de cuántos borradores se crearán ("3 facturas para 2 clientes"). Salida: `201 InvoiceOut[]` → lista de borradores con enlaces. `NOTHING_TO_INVOICE` y `MIXED_CUSTOMERS` se explican en una alerta.

**Factura confirmada** (misma ruta, solo lectura):

```
+-----------------------------------------------------------------------------------------------+
| Factura FV-2026-0043  [Confirmado] Cobro: [Parcial]             [ Registrar cobro ] [ ... v ]   |
| Ferretería Ríos S.L. · 12/11/2026 · Vence 12/12/2026 · Total 546,76 EUR · Pendiente 346,76 EUR  |
+-----------------------------------------------------------------------------------------------+
 (i) Factura confirmada: no se puede editar. Para corregirla, crea una rectificativa.
 VENCIMIENTOS                                  COBROS ASIGNADOS
  12/12/2026   546,76   cobrado 200,00          RC-2026-0009  15/11/2026  200,00  <ver>
  Pendiente 346,76 · [Pendiente]
 (líneas y totales en solo lectura, con la instantánea del cliente y de los impuestos)
 ⋯ menú: Crear rectificativa (total/parcial) · PDF · Ver auditoría
```

`Crear rectificativa`: diálogo con motivo obligatorio, modo total/parcial y, en parcial, tabla de líneas con cantidad a abonar (máximo lo facturado: `CREDIT_EXCEEDS_INVOICED`). Crea un borrador de tipo `credit_note` (insignia "Rectificativa"), vinculado, con su propio flujo de confirmación y numeración (`sales_credit_note`).

Listado de facturas (`/sales/invoices`): columnas Número (o "Borrador"), Tipo, Fecha, Cliente, **Estado** (combinado, §3.2), Total, Vendedor. Fila vencida con icono de reloj y texto "Vencida". Acción masiva: Facturar / PDF / Exportar. Atajo: `n` crea nueva.

### 7.12 Orden de compra (`/purchases/orders/:id`) — RF-COM-002

Mismo patrón de documento; cambia el tercero (`PartnerSelect` de proveedores), los impuestos (ámbito `purchase`) y los campos.

```
+-----------------------------------------------------------------------------------------------+
| Orden de compra OC-2026-0012 [Confirmado] Recepción: [Parcial] Facturación: [Pendiente]          |
| Suministros Peña S.L. · 03/11/2026 · Esperada 12/11/2026 · Total 3.025,00 EUR                    |
|                     [ Registrar recepción ] [ Registrar factura ] [ ... v ] (Dar por recibida, Anular) |
+-----------------------------------------------------------------------------------------------+
 Proveedor * [Suministros Peña S.L. v]   Almacén de recepción * [Almacén central v]
 Fecha * [03/11/2026]  Fecha esperada [12/11/2026]  Cond. pago [60 días v]  Precios (o)Sin imp. ( )Incl.
 LÍNEAS
 | # | Producto    | Cantidad | Ud. | Coste unit. | Dto% | Impuestos | Recibido | Facturado | Importe |
 | 1 | TOR-M8-100  |   500,00 | caja|       15,00 | 0,00 | [IVA 21%] |   200,00 |      0,00 | 7.500,00|
```

- `Registrar recepción`: `GenerateDocumentDialog` con cantidades pendientes de recibir, albarán del proveedor (`supplier_delivery_note`) y almacén.
- `Dar por recibida` (`close`): diálogo con motivo; consecuencia: "lo no recibido deja de contarse como pendiente".
- Sin PDF ni envío por correo en F1 (RF-COM-010 es F2).
- Listado: Número, Fecha, Proveedor, Fecha esperada, Estado, Recepción, Facturación, Total.

### 7.13 Recepción de mercancía (`/purchases/receipts/:id`) — RF-COM-005

```
+-----------------------------------------------------------------------------------------------+
| Recepción RE-2026-0008 [Borrador]  desde OC-2026-0012                       [ Validar ] [ Guardar ] [ ... v ] |
| Suministros Peña S.L. · 12/11/2026 · Almacén central                                            |
+-----------------------------------------------------------------------------------------------+
 Albarán del proveedor [AL-77812      ]    Fecha * [12/11/2026]    Notas [                      ]
 | # | Producto    | Pedida | Pendiente | Recibida ahora | Ud. | Coste unitario* (solo lectura) |
 | 1 | TOR-M8-100  | 500,00 |    300,00 | [   300,00]    | caja|                 15,00 EUR      |
 | 2 | TAL-18V     |  40,00 |     40,00 | [    38,00]    | ud. |                 52,00 EUR      |
 * El coste de entrada sale de la orden (neto de descuento, en moneda base). Las cantidades superiores al pendiente dan error.
```

Barra de estado: **Validar**. Diálogo: "Se incrementará el stock de 2 productos en Almacén central y se recalculará su coste medio. No se podrá anular". Con lector de código de barras: el campo de búsqueda superior ("Escanear producto") encuentra la línea y suma 1 a "Recibida ahora" (RF-INV-017 completo es F3; en F1 funciona como teclado).

**Factura de proveedor** (`/purchases/invoices/:id`): mismo editor que la factura de venta con estas diferencias: campo **Nº de factura del proveedor** * (aviso temprano `DUPLICATE_SUPPLIER_INVOICE` al salir del campo: "Ya existe una factura 2026-118 de este proveedor: <FP-2026-0020>"), número interno asignado al confirmar, vencimientos editables (`due_dates_override`), líneas precargadas desde orden/recepción con el pendiente de facturar. Estados y acciones en §5.3. La comparación a tres vías (F2) añadirá avisos por línea.

### 7.14 Stock por almacén (`/inventory/stock`) — RF-INV-005

```
 Inventario > Stock
 Stock                                                                    [ Exportar CSV ]
 [ Buscar producto... /] [Almacén v: Todos] [Categoría v] [ ] Solo con stock  [ ] Solo negativo
 +---------------------------------------------------------------------------------------------------+
 | Producto               | Almacén         |  Existencias | Reservado | Disponible | Por recibir | Valor |
 +------------------------+-----------------+--------------+-----------+------------+-------------+-------+
 | TOR-M8-100 Tornillo M8 | Almacén central |       480,00 |    120,00 |     360,00 |      200,00 | 7.430 |
 | TOR-M8-100 Tornillo M8 | Almacén Norte   |        50,00 |      0,00 |      50,00 |        0,00 |   774 |
 | TAL-18V    Taladro 18V | Almacén central |        -2,00 |      0,00 |  (!) -2,00 |       40,00 |  -104 |
 +---------------------------------------------------------------------------------------------------+
 Totales de la página: Existencias 528,00 ...                              Mostrando 1 a 25 de 640
```

- Datos: `GET /inventory/stock` (`StockRow`). Las columnas **Coste medio** y **Valor** solo con `view_cost` (opcionales, ocultas por defecto).
- **Disponible negativo o ≤ 0**: icono de aviso + texto en negrita, no solo color. `Disponible = Existencias − Reservado`.
- Vista alternativa **agrupada por producto** (suma de almacenes, con expansión) para empresas con varios almacenes.
- Fila: clic abre el **kardex** (`/inventory/stock/:productId/kardex?warehouse_id=`); menú ⋯: Ver kardex, Ver producto, Nuevo ajuste para este producto.
- Con un solo almacén se omite la columna y el filtro de almacén.
- Vacío: "No hay stock registrado. Los productos almacenables aparecerán al recibir mercancía o hacer un ajuste de entrada".

### 7.15 Kardex (`/inventory/stock/:productId/kardex`) — RF-INV-006

```
 < Stock
 Kardex · TOR-M8-100 Tornillo M8 (caja 100 uds)               Almacén [Todos v]  Desde [01/01/2026] Hasta [hoy]
 [ Exportar CSV ]                                          Saldo inicial: 0,00 uds · 0,00 EUR (a 01/01/2026)
 +------------------------------------------------------------------------------------------------------------+
 | Fecha      | Tipo          | Origen            | Almacén | Entrada | Salida |    Saldo | Coste unit. | Valor saldo |
 +------------+---------------+-------------------+---------+---------+--------+----------+-------------+-------------+
 | 02/11/2026 | Entrada compra| <RE-2026-0008>    | Central |  300,00 |      — |   300,00 |       15,00 |    4.500,00 |
 | 05/11/2026 | Salida venta  | <AL-2026-0007>    | Central |       — |   4,00 |   296,00 |       15,00 |    4.440,00 |
 | 09/11/2026 | Ajuste (−)    | <AJ-2026-0003>    | Central |       — |   1,00 |   295,00 |       15,00 |    4.425,00 |
 +------------------------------------------------------------------------------------------------------------+
 Mostrando 1 a 25 de 61                                                                    [<] 1 2 3 [>]
```

- Datos: `GET /inventory/products/{id}/kardex` (`KardexOut`: `opening`, `rows`, paginado). El **saldo es acumulado en el servidor** y se muestra tal cual; si la página no es la primera, la primera fila ya trae su saldo.
- Origen = enlace al documento (`source: RelatedDocRef`), `source_type` define el icono.
- Entradas en verde con "+" y salidas en rojo con "−" **y** columnas separadas (no solo color). Coste y valor solo con `view_cost`.
- Sin movimientos: "Este producto no tiene movimientos en el periodo". Producto de servicio: la ruta muestra "Los servicios no tienen kardex".
- El listado global `Movimientos` (`/inventory/moves`) usa la misma tabla con los filtros de producto, almacén, tipo, fecha y origen, sin saldo.

### 7.16 Ajuste de stock (`/inventory/adjustments/:id`) — RF-INV-007

```
 < Ajustes
+-----------------------------------------------------------------------------------------------+
| Ajuste AJ-2026-0004 [Borrador]                                  [ Confirmar ] [ Guardar ] [ ... v ]|
| Almacén central · 08/11/2026                                                                    |
+-----------------------------------------------------------------------------------------------+
 Almacén *  [Almacén central v]      Fecha * [08/11/2026]
 Motivo *   [Recuento de pasillo B: faltan unidades por rotura                        ] (mín. 3 caracteres)
 LÍNEAS
 | # | Producto      | Existencias hoy | Variación (±) | Existencias tras ajuste | Coste unit.* | Nota      |
 | 1 | TOR-M8-100    |          480,00 |      [-5,00]  |                  475,00 |        (auto)| [rotura ] |
 | 2 | TAL-18V       |           -2,00 |      [+4,00]  |                    2,00 |   [ 52,00 ]  |           |
 | 3 | [Buscar producto o escanear código...]                                                         |
 * El coste solo se pide en entradas de productos sin stock (existencias ≤ 0). En el resto se usa el coste medio vigente.
 Resumen:  Entradas +4,00 uds · Salidas −5,00 uds · Valor estimado −61,20 EUR (con permiso view_cost)
```

- Datos: `AdjustmentOut` / `AdjustmentIn`. "Existencias hoy" se obtiene de `GET /inventory/stock?product_id=&warehouse_id=` al elegir producto (referencia **informativa**: el servidor valida de nuevo al confirmar).
- Variación con signo: campo numérico que admite negativo, con etiqueta "Entrada (+) / Salida (−)" y texto de apoyo; el resultado se muestra con **icono + texto** ("Salida"), no solo color.
- Motivo obligatorio: error `VALIDATION_ERROR` junto al campo. Sin permiso `approve`, el botón Confirmar no aparece (el usuario puede guardar el borrador).
- `Confirmar` → diálogo con resumen de variaciones, aviso "No se podrá deshacer; para corregir, crea otro ajuste". Error `INSUFFICIENT_STOCK` con la lista por línea (RF-INV-012) si el almacén no permite stock negativo.
- Listado: Número, Fecha, Almacén, Motivo (truncado), Estado, Nº de líneas, Usuario.

### 7.17 Registro de cobro (`/treasury/payments/new?direction=inbound`) — RF-VEN-015 (F1 mínimo)

Se abre desde "Registrar cobro" en una factura (con `document_id` preseleccionado) o desde Cobros > Nuevo.

```
 < Cobros
 Nuevo cobro                                                              [ Cancelar ] [ Registrar cobro ]
 Cliente *      [Ferretería Ríos S.L. v]       Fecha * [15/11/2026]
 Importe *      [   200,00] EUR                 Método * [Transferencia v]     Referencia [TRF-554812   ]
 Notas          [                                                                      ]

 FACTURAS PENDIENTES DE ESTE CLIENTE                                                    Asignado 200,00 / 200,00
 | [x] | Factura       | Vence       | Total    | Pendiente | A cobrar   |
 | [x] | FV-2026-0043  | 12/12/2026  |  546,76  |    546,76 | [ 200,00 ] |   [Cobrar el total]
 | [ ] | FV-2026-0031  | 03/11/2026 [Vencida]   1.210,00 | 1.210,00 | [    0,00 ] |
 Sin asignar: 0,00 EUR  (si > 0: "No se admiten anticipos en esta versión")
```

- Datos: `GET /treasury/open-items?direction=inbound&partner_id=` (obligatorio) y `POST /treasury/payments`. Al elegir cliente se cargan sus pendientes **ordenados por vencimiento**; las vencidas con insignia.
- Reglas en pantalla: `Σ asignaciones = importe` (contador "Asignado X / Y" con color y texto: "Faltan 50,00" o "Sobran 20,00" en rojo); cada asignación ≤ pendiente (error de celda `AMOUNT_EXCEEDS_RESIDUAL`); el importe se puede **repartir automáticamente** de las más antiguas a las nuevas (botón "Asignar automáticamente").
- Si se llega desde una factura: se preselecciona cliente y esa factura con su pendiente como importe.
- Éxito: toast "Cobro RC-2026-0009 registrado", vuelta a la factura con el estado actualizado.
- Pagos (`direction=outbound`): idéntico con proveedor y facturas de proveedor.
- Listado de cobros: Número, Fecha, Cliente, Método, Referencia, Importe, Estado (`posted`/`cancelled`). Anular con motivo (reabre el pendiente).
- Quién lo ve: ver I-04 (permisos de tesorería en F1).

### 7.18 Usuarios (`/settings/users`) — RF-NUC-002

```
 Configuración > Usuarios                                                         [ + Nuevo usuario ]
 [ Buscar nombre o correo... /]  Activo: [Sí v]  Rol: [Todos v]
 +-------------------------------------------------------------------------------------------------+
 | Nombre        | Correo               | Roles (empresa activa)      | Último acceso   | Estado    |
 +---------------+----------------------+-----------------------------+-----------------+-----------+
 | Nico Pérez    | nico@empresa.com     | Admin                       | hoy 09:12       | [Activo]  |
 | Ana López     | ana@empresa.com      | Ventas                      | ayer 18:40      | [Activo]  |
 | Luis Gómez    | luis@empresa.com     | Almacén                     | hace 3 días     | [Bloqueado hasta 10:20] |
 +-------------------------------------------------------------------------------------------------+
```

**Ficha de usuario** (`/settings/users/:id`):

```
 < Usuarios
 Ana López   ana@empresa.com   [Activo]                 [ Guardar ] [ ... v ]
                                                       (Restablecer contraseña, Desbloquear, Desactivar)
 DATOS         Nombre * [Ana López      ]  Correo * [ana@empresa.com   ]  Idioma [Español v]
 ACCESO POR EMPRESA Y ROLES
  +-------------------------------------------------------------------------------+
  | Empresa                       | Roles                              | Por defecto |
  | Distribuciones Norte S.L.     | [Ventas x] [+ añadir rol]           |    (o)      |
  +-------------------------------------------------------------------------------+
  (con una sola empresa, la tabla muestra una fila y no hay selección de empresa)
 SEGURIDAD   Último acceso: ayer 18:40 · Intentos fallidos: 0 · Bloqueo: no
```

- Alta: modal o página con correo, nombre, empresa y roles, y una de dos: **contraseña inicial** (con medidor) o **"Generar enlace de alta"**. Tras crear con enlace, se muestra la URL **una sola vez** con botón copiar (`reset_url`) y el texto "No se podrá volver a mostrar".
- `Restablecer contraseña`: diálogo con elegir "Enviar por correo" o "Generar enlace"; `SMTP_NOT_CONFIGURED` deshabilita la primera con explicación.
- `Desbloquear` (`unlock`) visible cuando `locked_until` futuro. `Desactivar` explica "Cerrará sus sesiones; tiene historial por lo que no se puede eliminar"; `CANNOT_DEACTIVATE_SELF` explicado. `ROLE_NOT_IN_COMPANY` como error de campo. Eliminar solo si no hay historial (`HAS_DEPENDENCIES` → "Solo se puede desactivar").
- Cambios de roles propios: aviso "Cambiarás tus propios permisos".

### 7.19 Roles y permisos (`/settings/roles/:id`) — RF-NUC-003

```
 < Roles
 Ventas   [Rol de sistema]  12 usuarios                          [ Copiar como rol nuevo ] [ Guardar ]
 (i) Los roles de sistema no se pueden modificar. Cópialo para crear uno personalizado.
 Nombre *  [Ventas        ]   Descripción [Gestión comercial: clientes, presupuestos, pedidos y facturas]
 Buscar permiso... [          ]   [Expandir todo]  Mostrar: ( ) Todos (o) Solo concedidos

 +-------------------------+------+--------+--------+---------+--------+---------+
 | Módulo / recurso        | Ver  | Crear  | Editar | Aprobar | Anular | Exportar|
 +-------------------------+------+--------+--------+---------+--------+---------+
 | v Ventas                [x]    [x]      [x]      [x]       [x]      [x]       |  <- casilla de fila/columna
 |    Presupuestos          [x]    [x]      [x]       —         [x]      [x]      |
 |    Pedidos               [x]    [x]      [x]      [x]        [x]      [x]      |
 |    Albaranes             [x]    [ ]      [ ]      [ ]        [ ]      [x]      |
 |    Facturas              [x]    [x]      [x]      [x]        [ ]      [x]      |
 | > Compras                [ ]    [ ]      [ ]      [ ]        [ ]      [ ]      |
 | v Maestros                                                                      |
 |    Clientes              [x]    [x]      [x]       —         [ ]      [x]      |
 |    Productos (ver coste) [x]    [ ]      [ ]       —          —       [ ]   Coste: [ ] |
 | > Inventario / Tesorería / Informes / Configuración / Auditoría ...             |
 +-------------------------+------+--------+--------+---------+--------+---------+
 " — " = acción que no existe para ese recurso.  Aprobar = confirmar o validar.
```

- Datos: `GET /permissions` (catálogo con `module`, `resource`, `action`, `label_key`) agrupado a **matriz módulo/recurso × acción** (6 columnas fijas). `GET /roles/{id}` y `PATCH` (con `version`, lista completa de `permission_codes`).
- Casilla de módulo/recurso/columna activa todo el grupo (estado intermedio con `aria-checked="mixed"`). Dependencias lógicas: conceder cualquier acción activa **Ver**; quitar Ver quita el resto (con aviso).
- Cada casilla tiene `aria-label` "Facturas: Aprobar" y la tabla es `role="grid"` navegable con flechas y `Espacio`.
- Rol de sistema: matriz en solo lectura (`SYSTEM_ROLE_READONLY`). Crear rol: nombre + "Partir de" (copia de un rol existente) + matriz.
- Resumen de diferencias antes de guardar ("Se añaden 3 permisos y se quitan 1") y aviso si el rol está asignado a usuarios ("12 usuarios cambiarán sus permisos").
- Listado de roles: Nombre, Descripción, Tipo (sistema/personalizado), Usuarios, Acciones (Copiar, Eliminar si no es de sistema ni tiene usuarios: `HAS_DEPENDENCIES`).

### 7.20 Configuración de empresa (`/settings/company`) — RF-NUC-004/006/007

```
 Configuración > Empresa                                                              [ Guardar ]
 [ Empresa ] [ Ajustes ] [ Series de numeración ] [ Ejercicios fiscales ]
 -------------------------------------------------------------------------------------------------
 EMPRESA
  Razón social * [Distribuciones Norte S.L.        ]   Nombre comercial [Dist. Norte      ]
  NIF *          [B11122233]
  Dirección *    [C/ Mayor 5                ]  C.P. [28001] Ciudad [Madrid] Provincia [Madrid] País [ES v]
  Moneda base *  [EUR v]  (bloqueada si hay documentos: CURRENCY_LOCKED)   Mes de inicio del ejercicio [Enero v]
  Logotipo       [ logo actual ]  [ Cambiar... ]  PNG, JPEG o SVG, máx. 512 KB (aparece en los PDF)
 AJUSTES (pestaña)
  Idioma / formato [es-ES v]   Zona horaria [Europe/Madrid v]   Formato de fecha [dd/mm/aaaa v]
  Caducidad de sesión por inactividad [30] min
  Precios con impuestos incluidos por defecto  ( ) Sí (o) No
  Unicidad del NIF de terceros  (o) Avisar  ( ) Bloquear
  Almacén por defecto [Almacén central v]    Condición de pago por defecto [30 días v]
```

| Pestaña | Contenido |
|---|---|
| Empresa | `CompanyOut` + subida de logotipo (`PUT /companies/current/logo`, vista previa, errores `413` y `UNSUPPORTED_FILE_TYPE`). |
| Ajustes | `SettingsOut`. Cada cambio con efecto relevante lleva texto de ayuda (p. ej. "Con Bloquear no se podrán crear dos terceros con el mismo NIF"). Con `version` y `ConflictDialog`. |
| Series de numeración | Tabla `GET /document-series`: tipo de documento, código, prefijo, relleno, por defecto, activa, **próximo número por ejercicio**. Editar prefijo y relleno bloqueado si `SERIES_IN_USE` (candado y tooltip). Vista previa viva: "FV-2026-0001". |
| Ejercicios fiscales | Lista con código, inicio, fin, estado (abierto/cerrado); alta con validación `OVERLAPPING_FISCAL_YEAR`. Sin ejercicio abierto para una fecha → los errores `NO_FISCAL_YEAR` del servidor enlazan aquí. |
| Estado del sistema (`/settings/system`) | Tarjetas: tamaño de BD frente al límite (barra con texto "812 MB de 1 GB" y aviso ámbar a ≥ 80 %, rojo a ≥ 95 %), último backup, resultado de la comprobación de integridad del stock con botón "Comprobar ahora". |

**Auditoría** (`/settings/audit`): tabla `GET /audit-logs` (Fecha y hora, Usuario, Acción, Entidad, Identificador, Cambios resumidos). Filtros: usuario, entidad, acción, rango de fechas; fila expandible con detalle campo a campo (anterior → nuevo, monoespaciada), `request_id` e IP. Exportar CSV. Solo lectura total: ningún botón de edición.

### 7.21 Informe de ventas (`/reports/sales`) — RF-INF-003

Filtros arriba (`DateRangeField` obligatorio, máx. 366 días; agrupar por cliente / producto / categoría / vendedor; incluir rectificativas), tabla de resultados (`rows`: clave, nº de facturas, cantidad si agrupa por producto, base neta), **fila de totales** y `generated_at`. Gráfico de barras opcional con tabla accesible. Exportar CSV (`export?format=csv`). Vacío: "Sin ventas en el periodo". Rango > 366 días: error en el campo de fecha con el texto del servidor.

### 7.22 Estados transversales: vacío, carga, error

```
 VACÍO (listado)                      CARGA (listado)                       ERROR
+-----------------------------+  +-----------------------------+  +-----------------------------+
|        (icono caja)         |  | [buscar........] [Filtros]  |  |       (icono aviso)         |
|   Aún no hay facturas       |  | ▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒ |  |  No se han podido cargar    |
|   Crea la primera factura   |  | ▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒ |  |  las facturas               |
|   [ + Nueva factura ]       |  | ▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒ |  |  Error de red · ID 01JF…[⧉] |
+-----------------------------+  +-----------------------------+  |  [ Reintentar ]             |
                                                                  +-----------------------------+
```

Diálogo de confirmación y conflicto: ver §5.12. Banner de arranque: §5.13.

---

## 8. Flujos de usuario

Los flujos siguen `01-requisitos.md` §6 y muestran **lo que ve y hace la persona**, pantalla a pantalla. Los rombos son decisiones del sistema o de la persona; las notas indican el endpoint o la regla.

### 8.1 Ciclo de venta: presupuesto a cobro (RF-VEN-001 a 009, 015; §6.1)

```mermaid
flowchart TD
  A["Ventas: Presupuestos > Nuevo presupuesto"] --> B["Elegir cliente (PartnerSelect). Se rellenan pago, direcciones, vendedor"]
  B --> C["Añadir líneas con LinesEditor: producto por nombre, SKU o código de barras"]
  C --> D["Ctrl+S Guardar. Se numera PR-2026-NNNN. Totales oficiales del servidor"]
  D --> E["Enviar: estado Enviado. PDF para el cliente"]
  E --> F{"¿Respuesta del cliente?"}
  F -- "Rechaza" --> F1["Marcar rechazado con motivo. Fin. Se puede duplicar"]
  F -- "No responde y pasa la validez" --> F2["Aparece Caducado. Reabrir con nueva fecha de validez"]
  F2 --> E
  F -- "Acepta" --> G["Marcar aceptado"]
  G --> H["Convertir en pedido: elegir almacén y fecha prometida"]
  H --> I["Pedido en borrador con líneas copiadas y vínculo al presupuesto"]
  I --> J["Revisar y Confirmar pedido. Diálogo: se reservará stock"]
  J --> K{"¿Hay stock disponible para todo?"}
  K -- "Sí" --> L["Pedido Confirmado. Reserva completa"]
  K -- "Parcial o no" --> K1["Aviso ámbar: reservado X de Y. Opciones: esperar, Reintentar reserva, o Compras crea orden de compra (flujo 8.2)"]
  K1 --> L
  L --> M["Almacén: Crear albarán. Elegir líneas y cantidades pendientes"]
  M --> N["Albarán en borrador. Comprobar cantidades"]
  N --> O["Validar albarán. Diálogo: se descontará stock"]
  O --> P{"¿Stock suficiente?"}
  P -- "No: INSUFFICIENT_STOCK" --> P1["Lista de líneas con el disponible. Reducir cantidad, o ajustar stock (flujo 8.3), o esperar recepción"]
  P1 --> M
  P -- "Sí" --> Q["Albarán Validado. Movimientos de salida a coste medio"]
  Q --> R{"¿Queda pendiente de entregar?"}
  R -- "Sí" --> M
  R -- "No" --> S["Facturar: desde pedido, o asistente con varios albaranes del cliente agrupados"]
  S --> T["Factura en borrador sin número. Revisar líneas, fecha, vencimientos y precios con o sin impuestos"]
  T --> U["Confirmar factura. Diálogo: número FV-2026-NNNN, inmutable, vencimientos"]
  U --> V{"¿Error de servidor?"}
  V -- "Fecha anterior a la última factura / ejercicio cerrado" --> V1["Mensaje con la causa y acción: usar la fecha mínima / ir a Ejercicios fiscales"]
  V1 --> T
  V -- "No" --> W["Factura Confirmada. PDF disponible"]
  W --> X["Registrar cobro: se abren los pendientes del cliente ordenados por vencimiento"]
  X --> Y{"¿Cubre todo el pendiente?"}
  Y -- "Parcial" --> Y1["Factura Parcial. Quedan vencimientos pendientes. Repetir cobro"]
  Y1 --> X
  Y -- "Total" --> Z["Factura Cobrada. Si todo entregado, facturado y cobrado, el pedido pasa a Cerrado"]
  W --> R1["Corrección: Crear rectificativa total o parcial con motivo, confirmar, queda vinculada"]
```

Puntos de decisión de diseño de este flujo:
- Cada transición ofrece **la siguiente acción lógica como botón primario** de la barra de estado (Enviar → Convertir en pedido → Confirmar → Crear albarán → Crear factura → Registrar cobro).
- Los documentos relacionados permiten saltar entre pedido, albaranes y facturas sin volver al menú.
- Un pedido con líneas sin stock **no se bloquea**: se avisa y se permite seguir (el albarán fallará si no hay stock), conforme a RF-VEN-004.

### 8.2 Ciclo de compra: necesidad a pago (RF-COM-002, 005, 006, 008, 011; §6.2)

```mermaid
flowchart TD
  A["Necesidad detectada: producto sin stock en Stock (filtro Solo negativo o Disponible bajo), o pedido de venta con falta de stock"] --> B["Compras: Órdenes de compra > Nueva orden. Elegir proveedor y almacén"]
  B --> C["Añadir líneas: producto, cantidad, coste, impuestos de compra"]
  C --> D["Guardar. Se numera OC-2026-NNNN"]
  D --> E["Confirmar orden. Suma a Por recibir en Stock"]
  E --> F["La mercancía llega: Almacén abre la orden y pulsa Registrar recepción"]
  F --> G["Recepción en borrador: cantidades pendientes precargadas. Anotar el albarán del proveedor. Ajustar lo realmente recibido"]
  G --> H["Validar recepción. Diálogo: entrada de stock y recálculo del coste medio"]
  H --> I{"¿Se ha recibido todo?"}
  I -- "No" --> I1["Orden en Recibida parcial. Pueden llegar más recepciones, o Dar por recibida con motivo"]
  I1 --> F
  I -- "Sí" --> J["Orden Recibida"]
  J --> K["Compras: Registrar factura desde la orden o la recepción. Introducir el nº de factura del proveedor"]
  K --> L{"¿Número duplicado para este proveedor?"}
  L -- "Sí" --> L1["Aviso en el campo con enlace a la factura existente. No se puede confirmar"]
  L1 --> K
  L -- "No" --> M["Revisar líneas y vencimientos. Confirmar factura"]
  M --> N["Factura confirmada con número interno. Pendiente de pago"]
  N --> O["Registrar pago antes del vencimiento: asignar a una o varias facturas del proveedor"]
  O --> P{"¿Cubre todo?"}
  P -- "Parcial" --> O
  P -- "Total" --> Q["Factura Pagada. Con todo recibido, facturado y pagado la orden pasa a Cerrada"]
```

### 8.3 Ajuste de inventario (RF-INV-003, 007, 012)

```mermaid
flowchart TD
  A["Almacén detecta una diferencia al contar. Inventario > Ajustes > Nuevo ajuste, o Nuevo ajuste desde la fila de Stock"] --> B["Elegir almacén y fecha. Escribir el motivo obligatorio"]
  B --> C["Añadir productos: buscar o escanear código. Ver existencias actuales"]
  C --> D["Indicar variación con signo por producto. Si es entrada de un producto sin stock, indicar el coste"]
  D --> E["Guardar borrador. Se numera AJ-2026-NNNN"]
  E --> F{"¿El usuario tiene permiso de aprobar ajustes?"}
  F -- "No" --> F1["El borrador queda guardado. Otra persona con permiso lo abre desde el listado filtrado por Borrador y lo confirma. No hay notificaciones en F1"]
  F -- "Sí" --> G["Confirmar ajuste. Diálogo: resumen de variaciones y que no se puede deshacer"]
  F1 --> G
  G --> H{"¿Deja stock negativo en un almacén que no lo permite?"}
  H -- "Sí: INSUFFICIENT_STOCK" --> H1["Lista de líneas en error. Corregir la variación y repetir"]
  H1 --> D
  H -- "No" --> I["Ajuste Confirmado. Movimientos inmutables creados"]
  I --> J["Ver el resultado: Stock actualizado y movimientos del ajuste en el kardex del producto"]
  I --> K["Equivocación: crear otro ajuste de signo contrario. El original no se edita"]
```

### 8.4 Otros flujos cortos

| Flujo | Pasos |
|---|---|
| Alta de cliente desde un documento | En el selector de cliente escribir un nombre inexistente, elegir "Crear cliente «…»", completar nombre, NIF y dirección fiscal en el cajón, guardar: queda seleccionado sin perder el documento. |
| Duplicado de NIF | Al salir del campo NIF, aviso ámbar con enlace al tercero existente (si el ajuste es `warn`) o error (si es `block`). |
| Restablecer contraseña sin correo (S-09) | Usuarios > ficha > Restablecer contraseña > "Generar enlace" > copiar la URL mostrada una vez y entregarla. |
| Conflicto de edición | Dos personas editan un presupuesto: la segunda al guardar ve `ConflictDialog` con "Recargar" y "Ver mis cambios". |
| Servidor dormido | Primera pantalla muestra skeletons y `ServerWakeBanner`; al despertar, los datos aparecen sin recargar la página. |

---

## 9. Atajos de teclado

Principios: no pisar atajos del navegador ni del lector de pantalla; todo atajo tiene alternativa con ratón; son **descubribles** (`?`, tooltips con `aria-keyshortcuts`, paleta de comandos). Los de **una sola tecla** (`/`, `n`, `?`, `g` + letra) solo actúan cuando el foco no está en un campo editable y se pueden **desactivar** en Preferencias (WCAG 2.1.4 Character Key Shortcuts). `Mod` = `Ctrl` en Windows/Linux, `Cmd` en macOS. Implementación con `useHotkeys` de `@mantine/hooks`.

### 9.1 Globales

| Atajo | Acción |
|---|---|
| `Mod+K` | Abrir la paleta de comandos / buscador |
| `?` | Mostrar ayuda de atajos de la pantalla actual |
| `g` luego `d` / `p` / `o` / `a` / `f` | Ir a Dashboard / Presupuestos / Pedidos / Albaranes / Facturas |
| `g` luego `c` / `r` / `s` / `i` | Ir a Clientes / Proveedores / Stock / Ajustes de inventario |
| `Alt+Shift+T` | Alternar esquema claro/oscuro |
| `Alt+0` | Saltar al contenido principal (equivale al enlace "Saltar al contenido") |
| `Alt+1` | Enfocar el menú lateral |
| `Esc` | Cerrar diálogo, cajón, menú o paleta; limpiar selección en listados |

### 9.2 Listados

| Atajo | Acción |
|---|---|
| `/` | Enfocar el buscador del listado |
| `n` | Nuevo documento o registro (si hay permiso) |
| `f` | Abrir panel de filtros |
| `↑` `↓` | Mover la fila activa |
| `Enter` | Abrir la ficha de la fila activa |
| `Espacio` | Marcar o desmarcar la fila activa |
| `Mayús+↑/↓` | Extender selección |
| `Mod+A` | Seleccionar todas las filas de la página |
| `Alt+←` / `Alt+→` | Página anterior / siguiente (sin colisión con "atrás" del navegador cuando el foco está en la tabla; alternativa visible en el pie) |
| `e` | Exportar CSV (si hay permiso) |

### 9.3 Fichas y formularios

| Atajo | Acción |
|---|---|
| `Mod+S` | Guardar |
| `Alt+Enter` | Ejecutar la acción primaria de la barra de estado (Confirmar, Validar, Enviar...), siempre con diálogo cuando es irreversible |
| `Esc` | Cancelar edición del campo; si no hay cambios, volver al listado (con `Backspace` solo fuera de campos, no se usa) |
| `Alt+P` | Abrir PDF |
| `Alt+H` | Mostrar/ocultar historial |
| `Alt+R` | Mostrar/ocultar documentos relacionados |

### 9.4 Editor de líneas (`LinesEditor`)

| Atajo | Acción |
|---|---|
| `Tab` / `Mayús+Tab` | Celda siguiente / anterior; al final, crea línea |
| `Enter` | Confirmar celda y bajar a la misma columna |
| `↑` `↓` | Cambiar de fila |
| `F2` | Editar la celda |
| `Esc` | Cancelar celda; segundo `Esc` sale de la rejilla |
| `Mod+Enter` | Añadir línea debajo y enfocar Producto |
| `Mod+D` | Duplicar línea |
| `Mod+Supr` o `Mod+Retroceso` | Eliminar línea (con deshacer) |
| `Alt+↑` / `Alt+↓` | Mover línea |
| `Mod+Z` | Deshacer última operación de líneas |
| (escáner) texto + `Enter` en Producto | Añadir producto por código exacto |

### 9.5 Pantallas concretas

| Pantalla | Atajos adicionales |
|---|---|
| Registro de cobro/pago | `Alt+A` asignar automáticamente de la más antigua; `Alt+T` cobrar el total de la factura activa |
| Kardex / Stock | `Alt+K` abre el kardex del producto de la fila activa |
| Ajuste de stock | `+` / `-` en el campo de variación fijan el signo |
| Roles y permisos | `Espacio` marca la casilla activa; `←/→/↑/↓` navegan la matriz; `Mayús+Espacio` marca toda la fila |
| Paleta de comandos | `↑/↓` navegar; `Enter` ejecutar; `Tab` cambia de grupo; `>` filtra solo acciones; `#` filtra solo navegación |
| Diálogos de confirmación | `Enter` activa el botón con foco (por defecto el seguro); `Esc` cancela |

---

## 10. Comportamiento responsive

Alcance de los requisitos: **crear y editar desde 1024 px**, consulta usable desde 360 px, móvil para consulta y aprobaciones (S-04, RNF-ACC-003, `02-arquitectura.md` §10.8). Se detecta por ancho (`min-width: 64em` para editar) y por tipo de puntero (`pointer: coarse` aumenta densidad a 44 px).

| Elemento | Escritorio (≥ `lg`, 1280+) | Tablet horizontal (`md`, 1024-1279) | Tablet vertical (`sm`, 768-1023) | Móvil (`xs`, 320-767) |
|---|---|---|---|---|
| **Menú lateral** | Expandido 232 px, colapsable | Raíl de 60 px con tooltips; se expande sobre el contenido al pulsar | Cajón (`Drawer`) desde el botón de la cabecera | Cajón de pantalla completa; grupos plegables |
| **Cabecera** | Selector de empresa, buscador de campo completo, iconos | Buscador reducido | Buscador como icono; selector en el cajón | Logo, buscador (icono), menú de usuario |
| **Listados** | Tabla completa, selección masiva, columnas configurables | Tabla con columnas secundarias ocultas | Tabla con scroll horizontal interno | **Tarjetas** (número, tercero, fecha, importe, insignia); sin selección masiva; filtros en cajón inferior |
| **Fichas de maestro** | 2 columnas de campos; pestañas | 2 columnas | 1 columna | 1 columna, solo lectura (edición deshabilitada con aviso) |
| **Fichas de documento** | Cabecera sticky; editor de líneas; panel de totales a la derecha; relacionados en columna lateral | Totales bajo las líneas; relacionados plegable | Solo lectura de líneas en tarjetas; **acciones de estado disponibles** | Solo lectura: cabecera con resumen, líneas en tarjetas, totales, relacionados y acciones de estado |
| **Editor de líneas** | Rejilla completa con teclado | Rejilla completa; entrada táctil con teclado numérico (`inputmode`) | No editable (aviso: "Gira el dispositivo o usa una pantalla de al menos 1024 px") | No editable |
| **Diálogos** | Modal centrado | Modal centrado | Modal casi a pantalla completa | Cajón inferior (*bottom sheet*) o pantalla completa |
| **Acciones de estado** (aprobar) | Barra superior | Barra superior | Barra fija inferior con la acción primaria | Barra fija inferior con la acción primaria y menú ⋯ |
| **Dashboard** | 4 KPI en una fila + 2 columnas de paneles | 2×2 KPI + paneles apilados 2 col | 2 columnas | 1 columna; KPI apilados |
| **Informes** | Tabla + gráfico | ídem | ídem | Tabla en tarjetas; gráfico oculto con enlace "Ver como tabla" |
| **Registro de cobro** | Formulario + tabla de facturas | ídem | Formulario en 1 columna | Solo lectura (registrar un cobro es edición) |

Acciones permitidas en móvil y tablet vertical (interpretación de "aprobaciones", ver I-03): consultar y **ejecutar transiciones de estado ya preparadas en escritorio** (Confirmar, Validar, Aprobar ajuste, Marcar aceptado, Anular con motivo), ver PDF, abrir y copiar el enlace de un documento. No se crean ni editan documentos ni maestros.

Reglas de implementación:
- Un único componente por pantalla con `useMediaQuery`; no hay "versión móvil" separada. Las tarjetas son una variante de render de `DataTable` (`renderMobileRow`).
- Objetivos táctiles ≥ 44 px, separación ≥ 8 px entre ellos, ningún control solo accesible con hover, `touch-action: manipulation` para evitar el zoom por doble toque.
- Orientación libre: ninguna pantalla bloquea la rotación.
- `viewport-fit=cover` y `env(safe-area-inset-*)` en barras fijas inferiores.
- Reflujo a 320 px sin scroll horizontal de página; las tablas anchas desplazan dentro de su `role="region"` con `tabindex="0"`.
- Zoom del navegador hasta 200 % sin pérdida de funciones (a 200 % de 1280 px el layout es el de 640 px: tarjetas).

---

## 11. Pantallas de las fases 2 a 4 (lista breve)

Solo enumeración; se diseñarán al empezar cada fase reutilizando los componentes de §5.

| Fase | Pantallas nuevas | Componentes nuevos o extendidos |
|---|---|---|
| **2** (Contabilidad, tesorería, control) | Selector y administración de **empresas** (alta, asignación de usuarios); **adjuntos** en documentos (panel, subida, vista previa); **importación CSV** con mapeo y informe de errores por fila; tarifas de precios; proveedores por producto; **devoluciones** de cliente y a proveedor; **solicitudes de compra** y aprobaciones (bandeja `/approvals`); control de tres vías en factura de proveedor; transferencias entre almacenes (con estado en tránsito); ubicaciones (árbol); reglas de stock mínimo/máximo; valoración de inventario; plan de cuentas (árbol), diarios, **asientos** (editor debe/haber con cuadre en vivo), libro diario, libro mayor, sumas y saldos, balance de situación, PyG, liquidación de impuestos; ejercicios y periodos contables con cierre y reapertura; cuentas bancarias; **extractos** (importación y mapeo); **conciliación** (dos paneles con sugerencias); vencimientos; antigüedad de saldos; anticipos; KPIs financieros; informe de compras; PDF y CSV en todo informe; PDF y correo de orden de compra | `AttachmentsPanel`, `ImportWizard`, `ApprovalBanner`, `JournalEntryEditor`, `ReconciliationBoard`, `TreeTable`, `PeriodCloseWizard`, multimoneda en `MoneyInput` y cabecera |
| **3** (RRHH, CRM, refinamientos) | **Empleados** (ficha con datos sensibles y permisos propios), departamentos (organigrama), tipos de ausencia, solicitud y aprobación de **ausencias**, calendario de ausencias, nóminas (concepto, validación, PDF), autoservicio "Mi perfil / Mis nóminas / Mis ausencias"; **CRM**: leads, oportunidades en **tablero kanban**, etapas configurables, conversión de lead, actividades y "Mis pendientes", informe de embudo; cierre de ejercicio; inventario físico (hoja de conteo con lector); previsión de tesorería a 90 días; 2FA (alta con QR y códigos de recuperación, paso extra en login); **notificaciones** (campana en cabecera y bandeja); **búsqueda global** real; envío de documentos por correo; informe de márgenes | `KanbanBoard` (accesible por teclado), `CalendarGrid`, `NotificationBell`, `TwoFactorSetup`, `CountSheet` |
| **4** (Opcionales) | Proyectos, tareas y **partes de horas** (rejilla semanal), facturación de horas, rentabilidad de proyecto; **lotes y números de serie** (selección en albarán y recepción; trazabilidad); variantes de producto (atributos y matriz); facturas recurrentes; fichaje; diferencias de cambio; nómina contabilizada; **informes guardados** y filtros favoritos | `TimesheetGrid`, `LotSerialPicker`, `VariantMatrix`, `SavedViews` |

---

## 12. Prototipo y verificación

### 12.1 Prototipo estático (`design/prototipo.html`)

HTML + CSS + JS mínimo, **un solo archivo sin dependencias externas** (sin CDN ni fuentes remotas; usa la pila tipográfica del sistema como respaldo de Inter). Ábrelo con doble clic o `xdg-open design/prototipo.html`.

Muestra, con los tokens de `design/tokens.css` incrustados:

| Vista | Qué valida |
|---|---|
| Shell | Cabecera con selector de empresa y buscador, menú lateral oscuro con grupos y estado activo, migas y título de página. |
| Dashboard | 4 tarjetas KPI (con delta, definición y hora), listados de facturas vencidas y pedidos pendientes con `StatusBadge`, barras de ventas por cliente con tabla alternativa, y galería de las 11 insignias de estado. |
| Editor de factura | Barra de estado sticky con insignias y acción primaria, cabecera con selector de precios sin/con impuestos, **`LinesEditor` funcional** (alta de líneas, `Tab`, `Ctrl+Enter`, eliminar, importes), **totales e impuestos recalculados en vivo** con el algoritmo de §5.6, documentos relacionados, diálogo de confirmación con consecuencias, estado de error de línea. |
| Controles de la vista | **Conmutador claro/oscuro** (respeta `prefers-color-scheme` al cargar), **conmutador de densidad** (compacta/normal), `Ctrl+K` abre una paleta de ejemplo, `Esc` cierra diálogos, foco visible y `prefers-reduced-motion` respetados. |

No incluye: datos reales, navegación completa entre pantallas ni llamadas a la API. Es una referencia estética y de interacción para validar el sistema de diseño antes de implementar.

### 12.2 Checklist de verificación para `frontend-dev` (tarea S7.5 del plan)

1. `axe-core` (Playwright) sin errores críticos en login, dashboard, un listado, una ficha de documento y el editor de líneas, en **claro y oscuro**.
2. Recorrido solo con teclado de los flujos 8.1 y 8.2 (E2E): sin trampas de foco, orden de tabulación lógico, foco visible en cada paso.
3. Contraste: test automático que lee `tokens.css` y comprueba los pares de §3.1.2 y §3.2 (≥ 4,5:1 texto, ≥ 3:1 controles).
4. Zoom 200 % y ancho de 320 px sin pérdida de contenido ni scroll horizontal de página.
5. Lector de pantalla (NVDA o VoiceOver) en el editor de líneas y en los diálogos de confirmación: cabeceras de columna anunciadas, errores anunciados, totales anunciados con debounce.
6. `prefers-reduced-motion` y `forced-colors` (alto contraste de Windows): la insignia mantiene borde y texto.
7. Estados vacío, carga, error y contenido largo presentes en cada pantalla (historias de Storybook o pruebas de componente).

### 12.3 Decisiones que debe revisar el usuario

| # | Decisión | Propuesta |
|---|---|---|
| D-01 | Marca: color primario azul `#1D5FC4`, menú lateral azul marino y tipografía Inter. | Validar con el prototipo; cambiar la escala `brand` de §3.1.1 es una edición de 10 valores. |
| D-02 | Esquema oscuro incluido y densidad configurable (no pedido en los requisitos). | Mantener; coste bajo al partir de tokens. |
| D-03 | Edición solo desde 1024 px (tablet vertical y móvil, lectura y transiciones). | Alternativa: permitir edición de maestros desde 768 px. |
| D-04 | Guardado manual con `Ctrl+S` (sin autoguardado) y borrador local en caso de caducar la sesión. | Mantener. |
| D-05 | Facturas confirmadas: el diálogo muestra el número previsto de la serie. | Mantener; el número definitivo lo asigna el servidor. |
| D-06 | Atajos de una sola tecla (`n`, `/`, `g`+letra) activados por defecto con opción de desactivarlos. | Mantener (accesibilidad 2.1.4). |
| D-07 | Paleta de comandos con `@mantine/spotlight` en F1 (solo navegación y acciones; sin búsqueda de documentos). | Mantener; la búsqueda real llega en F3. |
| D-08 | Acciones masivas en F1 ejecutadas por documento desde el cliente (sin endpoint de lote). | Aceptar o pedir endpoints de lote en F2. |
| D-09 | Sugerencias de API de §13 (I-06, I-07, I-08). | Pedir al arquitecto que decida cuáles entran en F1. |

---

## 13. Incoherencias y huecos detectados entre documentos

Revisión cruzada de `01-requisitos.md`, `02-arquitectura.md`, `03-api.md` y `05-plan-desarrollo.md` desde el punto de vista de la interfaz. Gravedad: **A** bloquea o cambia el diseño; **M** requiere decisión; **B** menor.

| ID | Gravedad | Documentos | Descripción | Propuesta / impacto en el diseño |
|---|---|---|---|---|
| I-01 | B | `05` S0.1, `02` §10 | El plan pide `docs/DISENO.md` con "wireframes de los 6 patrones", y el arquitecto lista **8** patrones. Este entregable se llama `07-diseno-ui.md` por encargo del usuario. | **Resuelta** (referencia del plan corregida; ver `08-revision-coherencia.md`). Los 8 patrones están cubiertos: 1 (§5.1), 2 (§5.3, 5.5, 5.6, 5.7), 3 (§5.12), 4 (§5.4), 5 (§5.12), 6 (§5.13), 7 (§5.13 `ErrorSummary` y §5.2), 8 (§10). |
| I-02 | M | `01` §3, `03` §5.2 | La matriz de requisitos da a Almacén solo lectura en Compras, pero el flujo 6.2.4 le asigna la recepción. `03` ya lo resuelve concediendo `purchasing.receipt.*`. | El diseño asume que Almacén ve **Recepciones** y no el resto de Compras. Confirmar en la matriz. |
| I-03 | M | `01` S-04, `02` §10.8 | "Móvil: consulta y aprobaciones", pero en F1 no existe entidad de aprobación (`ApprovalRequest` es F2): "aprobar" en F1 es el permiso `approve` para confirmar/validar. | §10 interpreta "aprobaciones" como ejecutar transiciones de estado desde móvil. Confirmar. En F2 se añadirá la bandeja `/approvals`. |
| I-04 | M | `01` §3, `02` §10, `03` §6 | La navegación sitúa **Cobros** en Ventas y **Pagos** en Compras, pero la matriz solo da Tesorería a Admin y Contabilidad (L para Gerente). `03` §6 propone que Ventas cobre y Compras pague hasta F2 con permisos `create_inbound/outbound` (decisión pendiente). | La pantalla de cobro (§7.17) se muestra si el usuario tiene `treasury.payment.view` o `create_inbound/outbound`. Si el usuario no decide, Ventas no vería el botón "Registrar cobro". |
| I-05 | M | `01` RF-NUC-015 (F3, Could), petición de shell | El buscador global de documentos es F3 y no hay endpoint `/search` en F1. | F1: paleta de comandos en cliente (navegación, creación y filtros de listado). Ver SD-06. |
| I-06 | M | `01` RF-INF-001, `03` §7 | El dashboard tiene 4 KPIs y no hay series temporales ni "actividad reciente". "Productos bajo mínimo" es "sin stock" en F1. El gráfico de ventas necesita agrupar por mes, que `GET /reports/sales` no ofrece (`group_by` solo cliente, producto, categoría, vendedor). | El dashboard de F1 usa KPIs, listados filtrados y "ventas por cliente". **Sugerencia**: añadir `group_by=month` a `/reports/sales` para un gráfico de evolución. Etiqueta del KPI según `definition_key`. |
| I-07 | M | `03` §2.2, §4 | `DocListItem` no trae vencimiento ni `amount_residual`; `ProductListItem` no trae impuestos, unidad ni coste. El editor de líneas necesita impuestos y unidad por defecto al elegir producto; los listados de facturas querrían Pendiente y Vence. | **Sugerencia**: incluir `due_date` y `amount_residual` en `DocListItem` de facturas, y `uom_id`, `sale_tax_ids`/`purchase_tax_ids` en `ProductListItem` (o `GET /products/{id}` con caché, que es lo asumido en §5.8, a costa de una petición por línea). |
| I-08 | M | `03` §2.1 | No hay resumen del cliente (saldo pendiente, crédito consumido, últimos documentos). La ficha de cliente solo puede enlazar a listados filtrados. RF-VEN-005 (F2) lo necesitará. | **Sugerencia**: `GET /customers/{id}/summary` con `open_balance`, `overdue_balance`, `credit_used`, y contadores de documentos. |
| I-09 | B | `02` §2.1 | El stack de frontend no lista `@mantine/spotlight` (paleta de comandos) ni `@mantine/hooks` (`useHotkeys`, `useMediaQuery`), que forman parte de la familia Mantine, ni la librería de iconos. | Añadir `@mantine/spotlight`, `@mantine/hooks` y `@tabler/icons-react` al stack (SD-05, D-07). |
| I-10 | M | `02` §7.4 | La CSP `default-src 'self'` bloquea fuentes de Google y CDNs. Además, Mantine usa atributos `style` en línea y, en su configuración por defecto, inyecta variables CSS en un `<style>`, lo que exige `style-src 'unsafe-inline'` o un *nonce*. | Fuentes autoalojadas (SD-04). Decidir CSP de estilos: nonce vía `MantineProvider nonce` o `style-src 'self' 'unsafe-inline'` (riesgo bajo para estilos). Anotar en `vercel.json`. |
| I-11 | B | `01` §3, `03` §3 | El permiso `masterdata.product.view_cost` existe en la API pero no en la matriz de requisitos. Define quién ve costes, coste medio y valoración. | Documentarlo en la matriz. El diseño oculta costes sin él (SD-08). |
| I-12 | B | `01` RF-VEN-002, `03` §4.1 | Los requisitos listan estados de presupuesto borrador, enviado, aceptado, rechazado, caducado; la API añade `cancelled` y calcula `expired`. | Insignias para los 6 (§3.2); "Caducado" es calculado. |
| I-13 | M | `01` §3, `03` §1.6 | La auditoría solo es visible con `core.audit.view` (Admin y Gerente), pero los requisitos y la UX esperan un **historial del documento** para quienes lo gestionan. | Historial completo solo con `core.audit.view`; el resto ve un resumen derivado de la propia ficha (§5.7). **Sugerencia**: endpoint de historial por documento filtrado por permiso `view` del tipo, con campos sensibles enmascarados. |
| I-14 | B | `03` §4.1 a §4.4, §5 | Solo las facturas (venta y proveedor) tienen `DELETE` de borrador; presupuestos, pedidos, albaranes, órdenes, recepciones y ajustes en borrador solo se pueden anular, y consumen número aunque nunca se usen. | La UI ofrece "Anular" en esos borradores y "Eliminar borrador" solo en facturas. Confirmar que es lo deseado (alternativa: permitir `DELETE` de borradores no confirmados). |
| I-15 | B | `01` RF-COM-010, RF-VEN-011, `03` §5 | No hay PDF de orden de compra, recepción ni factura de proveedor en F1 (RF-COM-010 es F2). | Sin botón PDF en esos documentos hasta F2. |
| I-16 | B | `03` §1.1 | `MeOut.session.expires_at` no aclara si es la caducidad absoluta (12 h) o por inactividad deslizante (30 min). El aviso de sesión a punto de caducar (§5.12) necesita la segunda. | Aclarar. El cliente calcula la inactividad con `idle_timeout_minutes` y la última petición. |
| I-17 | B | implementación Fase A (`apps/web`) | **Versiones reales**: Mantine 8.3 (como asume §3.9, el tema se aplicó sin cambios), React Router 7.18 (modo datos, `createBrowserRouter`), TanStack Table 8, Zod 4 y TypeScript 6 (`baseUrl` sustituido por `paths` relativos). ESLint 9 (el plugin `jsx-a11y` aún no admite 10). | Sin cambio de diseño. `eslint-plugin-react-refresh` se descartó (solo afecta a Fast Refresh). |
| I-18 | B | `DataTable` §5.1 | Fase A: sin tarjetas en móvil, sin `Mayús+↑/↓` más allá de extender un paso, sin "seleccionar todos los N resultados" ni prefetch al pasar el ratón. El selector de columnas y los filtros funcionan; `Ctrl+A`, `Espacio`, `Enter`, `Alt+←/→`, `/` y `Esc` están implementados. Los maestros que devuelven un array simple (impuestos, almacenes, categorías, unidades, monedas, condiciones y métodos de pago, roles) paginan, ordenan y filtran en cliente con `localPage`. | Tarjetas móviles y prefetch quedan para la fase siguiente. |
| I-19 | B | `PermissionMatrix` §7.19 | La matriz es una tabla con casillas operables con `Tab` (cada una con `aria-label` "Recurso: Acción"), no un `role="grid"` con flechas. Casillas de fila, columna y módulo con estado `mixed`; dependencia Ver implementada; las acciones fuera de las 6 estándar (p. ej. `view_cost`) van en la columna "Otros". Los nombres de módulo y recurso salen de `settings.permissions.*` (i18n), no de `label_key`. | Si la API fija `label_key`, sustituir las claves locales. |
| I-20 | M | `03` §1.2, §1.3, §2.1, `03` §3 | Huecos de contrato detectados al construir: (1) `PartnerListItem` y `UserOut` no son homogéneos: el listado de terceros no trae `version`, por lo que las acciones masivas hacen `GET` + `POST` por elemento; (2) no hay endpoint para reactivar un almacén (solo `deactivate`); (3) `PartnerIn` no expone un listado de vendedores sin `core.user.view`, por eso la ficha no ofrece `salesperson_id`; (4) `POST /users` no devuelve el enlace de alta si se omite la contraseña (hay que usar luego `password-reset`). | Añadir `version` a `PartnerListItem`, `POST /inventory/warehouses/{id}/activate` y un selector de vendedores. |
| I-21 | B | `02` §6.6, §7.1 | `idle_expires_at` caduca con cada petición, pero `/auth/me` solo se pide al cargar. El cliente calcula la inactividad como el mayor entre `idle_expires_at` y (última respuesta + `idle_timeout_minutes`). "Continuar sesión" llama a `/auth/me`. | Coherente con I-16. |
| I-22 | B | Fase B (`apps/web`) | Desviaciones del `LinesEditor`: sin virtualización (100 líneas probadas en jsdom, memoizado por fila); una celda en tabulación por vez (roving tabindex) no implementado: `Tab` recorre los controles; `Esc` desenfoca a la rejilla y un segundo `Esc` llama a `onExit`; selector de impuestos como desplegable con casillas; pegado de varias líneas (F2) y `Alt+K`/`Alt+A` en Stock/Kardex no implementados (sí `Alt+A` en pagos). | Pendiente de siguiente iteración. |
| I-23 | B | `03` §3, §5 vs backend | Las líneas de documento no traen SKU ni nombre de producto (solo `product_id` y `description`); el kardex no tiene `/export`; `PendingLine` trae `sku`/`uom_id` en lugar de objeto producto. La UI muestra la descripción como etiqueta del producto en documentos cargados. | Sugerencia: añadir `product: ProductRef` a `DocumentLineOut` y `kardex/export`. |
| I-24 | B | `03` §2.2 vs backend | No existe `PUT /products/{id}/image` ni `code` en impuestos: la ficha de producto muestra la imagen sin permitir subirla y el formulario de impuestos no pide código. | Decidir si se añade el endpoint o se retira del diseño. |
| I-25 | B | Fase C (`apps/web`) | **Resuelta**: `/customers/{id}/summary`, `/reports/receivables-aging`, `/dashboard` y `/reports/sales` existen y la UI usa el cliente generado (sin tipos manuales). La pestaña «Documentos» del cliente y el aging ya no se calculan en cliente. | Ninguno. |
| I-26 | B | Fase C | Sin asistente masivo `/sales/invoices/generate` (solo facturar desde un pedido o un albarán, con política entregado/pedido); sin selector de vendedor; la serie se elige en la factura en borrador solo si hay más de una activa; «Usar esa fecha» tras `DATE_BEFORE_LAST_INVOICE` no implementado. El backend permite editar un presupuesto `sent` (03 solo lo prevé en `draft`). | Pendiente. |
| I-27 | B | Ronda de seguridad (`apps/web`) | Adaptado: bloqueo de cuenta = 401 genérico (sin cuenta atrás); `standard_cost` puede ser null; mensajes de `USER_IN_OTHER_COMPANY`, `TARGET_MORE_PRIVILEGED`, `CANNOT_GRANT` (lista `codes[]`), `CANNOT_EDIT_OWN_ROLES`, `PAYLOAD_TOO_LARGE`, `CREDIT_*`; `CONCURRENT_MODIFICATION` ofrece «Reintentar»; logo solo PNG/JPEG; `page` ≤ 100000; rectificativa en borrador con editor restringido (solo cantidad y precio ≤ original). El backend valida el exceso de la rectificativa al confirmar, no al guardar el borrador: la UI lo bloquea en cliente. | Sugerencia: validar también en `PATCH`. |
| I-28 | B | Modo demo | Se añade una sesión demo de solo lectura (`POST /auth/demo`, `is_demo` en `/auth/me`, 403 `DEMO_READ_ONLY`) no prevista en el diseño original. | Botón "Ver demo (solo lectura)" en el login (aviso "Despertando el servidor…" si la API tarda y oculto si responde 404) y franja fija "Modo demo · Solo lectura · Los datos son ficticios" en la cabecera del shell con "Salir de la demo". `usePermissions().can` descarta en demo todo permiso que no sea `view`, `view_cost` o `export`; `useReadOnly()` cubre `MasterForm`, `DocumentHeader` (solo queda el PDF) y las acciones masivas de `DataTable`. Sin selector de empresa ni cambio de contraseña. |

---

## 14. Historial de revisiones

| Versión | Fecha | Cambios |
|---|---|---|
| 0.1 | 2026-12-08 | Primera versión: principios, sistema de diseño y tema Mantine, shell y rutas, catálogo de componentes, wireframes del MVP, flujos, atajos, responsive y prototipo. |
