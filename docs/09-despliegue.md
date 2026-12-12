# 09 - Guía de despliegue gratuito (Vercel + Render + Neon + GitHub Actions)

> Estado: BORRADOR. Preparado el 2026-12-09. **Nada de esto se ha ejecutado contra plataformas reales**: no hay cuentas creadas ni despliegue hecho. Lo que sí se ha comprobado en local está en la sección 12.
> Decisiones de origen: ADR-017 (despliegue), ADR-025 (todo gratuito), ADR-026 (auditoría), RC-08, RC-17, RC-19, RC-40 (`docs/08-revision-coherencia.md`). Alcance: **demo y uso personal** (Vercel Hobby no es para uso comercial).

## 1. Arquitectura de despliegue

```
Navegador ──https──> Vercel (apps/web: SPA estática)
                        │  /api/*  (rewrite a origen externo, mismo origen para el navegador)
                        ▼
                     Render Free (apps/api: contenedor Docker, FastAPI + uvicorn, 1 proceso)
                        │  postgresql+psycopg, TLS
                        ▼
                     Neon Free (PostgreSQL 17)  <── GitHub Actions: backup nocturno cifrado,
                                                    particiones de auditoría mensuales
```

| Pieza | Plataforma | Configuración en el repo |
|---|---|---|
| SPA (React + Vite) | Vercel Hobby, raíz `apps/web` | `apps/web/vercel.json` |
| API | Render Free, runtime Docker, región Frankfurt | `render.yaml`, `apps/api/Dockerfile`, `apps/api/docker-entrypoint.sh`, `apps/api/.dockerignore` |
| Base de datos | Neon Free, PostgreSQL 17, AWS eu-central-1 (Frankfurt) | migraciones Alembic (`apps/api/migrations`) |
| CI | GitHub Actions | `.github/workflows/ci.yml` |
| Backups | GitHub Actions (artifact cifrado) | `.github/workflows/backup.yml` |
| Mantenimiento | GitHub Actions | `audit-partitions.yml`, `migrate.yml` (manual), `keep-warm.yml` (desactivado) |

Flujo de despliegue: `git push` a `main` → CI (`ci.yml`) → si pasa, Render construye la imagen y despliega (`autoDeployTrigger: checksPass`) → al arrancar el contenedor se ejecuta `alembic upgrade head` con `DATABASE_URL_DIRECT` y después uvicorn. Vercel despliega la SPA por su cuenta en cada push (ver límite en sección 11).

**Migraciones.** Render Free no tiene *pre-deploy command* (`preDeployCommand` solo está disponible en planes de pago, [Blueprint spec](https://render.com/docs/blueprint-spec)). Por eso el contenedor aplica las migraciones al arrancar (`RUN_MIGRATIONS=true`). Con una sola instancia no hay carreras entre migraciones, pero el paso se repite en cada despertar del servicio (es idempotente y rápido) y una migración destructiva se ejecutaría sin pedir confirmación. Alternativa más prudente: pon `RUN_MIGRATIONS=false` en Render y lanza a mano el workflow **Migraciones (manual)** antes de desplegar un cambio de esquema (sección 9).

## 2. Qué haces tú y qué está ya hecho

Ya está en el repositorio: Dockerfile, `render.yaml`, `vercel.json`, workflows y esta guía. Tú tienes que: crear las cuentas, crear los tres proyectos, pegar variables y secrets, y editar **una** línea de `apps/web/vercel.json` (la URL de Render). **Orden obligatorio**: GitHub → Neon → Render → Vercel → secrets de Actions → primer administrador → verificación.

## 3. Paso 1 - GitHub (repositorio privado)

1. Crea cuenta en <https://github.com> si no la tienes.
2. Desde la raíz del proyecto, con `gh` ya autenticado por ti (`gh auth login`):
   ```bash
   gh repo create erp --private --source=. --remote=origin --push
   ```
3. En GitHub: **Actions** → comprueba que `CI` se ejecuta y termina en verde (el job `docker` es el primero que construye la imagen de verdad; ver sección 12).
4. Recomendado: **Settings → Branches → Add branch ruleset** sobre `main`: exigir que pasen los checks `API (ruff, mypy, pytest)`, `Web (lint, test, build)` y `API (build de la imagen Docker)` antes de fusionar.

## 4. Paso 2 - Neon (PostgreSQL)

1. Crea cuenta en <https://neon.com> (plan Free).
2. **New project**: nombre `erp`, **Postgres version 17**, región **AWS Europe (Frankfurt) `eu-central-1`** (misma zona que Render Frankfurt), base de datos `neondb` (por defecto). Rol por defecto: `neondb_owner`.
3. **Roles.**
   - `neondb_owner` es el **propietario**: crea el esquema y es el rol de las migraciones. Los roles creados desde la consola o la API son administradores con `neon_superuser` (incluye `BYPASSRLS` y `CREATEROLE`) ([Neon, Roles](https://neon.com/docs/manage/roles)).
   - `erp_app` es el rol de la **aplicación** (sin DDL, sin `UPDATE/DELETE` sobre `audit_log` ni `stock_moves`). **Créalo con SQL, no desde la consola**: un rol creado con `CREATE ROLE` no recibe `neon_superuser` (misma fuente). En Neon: **SQL Editor** (rama `main`, base `neondb`), ejecuta con una contraseña que generes tú (`openssl rand -hex 24`, solo caracteres seguros para una URL):
     ```sql
     CREATE ROLE erp_app LOGIN PASSWORD '<contraseña-generada>';
     ```
     La migración 0001 hace `CREATE ROLE erp_app NOLOGIN` solo si no existe y después concede los privilegios; por eso hay que crearlo **antes** del primer despliegue. Si se te olvida: `ALTER ROLE erp_app LOGIN PASSWORD '...';`.
4. **Extensiones (RC-19).** En el SQL Editor:
   ```sql
   select name, default_version from pg_available_extensions where name in ('pg_trgm','btree_gist');
   ```
   Deben salir las dos filas (Neon documenta ambas para Postgres 14 a 19, [Neon, extensiones](https://neon.com/docs/extensions/pg-extensions)). La propia migración 0001 las crea (`create extension if not exists`). Tras el primer despliegue: `select extname from pg_extension;` debe incluir `pg_trgm` y `btree_gist`. **Si faltara alguna o `CREATE EXTENSION` fallara por permisos, para y avisa**: es el riesgo RC-19. Anota en la consola (Billing/Usage) el límite real de almacenamiento y la ventana de restauración y compáralos con la sección 11.
5. **Cadenas de conexión.** Botón **Connect** del proyecto. Necesitas dos:

   | Variable | Rol | Pooler (**Connection pooling**) | Uso |
   |---|---|---|---|
   | `DATABASE_URL` | `erp_app` | **activado** (host con `-pooler`) | la API en ejecución |
   | `DATABASE_URL_DIRECT` | `neondb_owner` | **desactivado** (host directo) | migraciones (y `pg_dump` en GitHub) |

   Neon usa PgBouncer en modo transacción en el pooler y recomienda la conexión directa para migraciones y `pg_dump` ([Neon, pooling](https://neon.com/docs/connect/connection-pooling)). La API ya está preparada (`prepare_threshold=None`).
6. **Cambia el esquema de la URL.** Neon entrega `postgresql://usuario:clave@host/neondb?sslmode=require&...`. La API usa SQLAlchemy con psycopg 3, así que en `DATABASE_URL` y `DATABASE_URL_DIRECT` cambia el comienzo a `postgresql+psycopg://`. Quita `&channel_binding=require` si aparece (no se necesita). Ejemplo (valores inventados):
   ```
   postgresql+psycopg://erp_app:CLAVE@ep-ejemplo-123456-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require
   ```
   Para el secret de GitHub `NEON_DIRECT_URL` (sección 8) usa la **misma cadena directa pero con el esquema original `postgresql://`**, porque la usan `pg_dump` y `psql`.
7. Guarda las cadenas solo en tu gestor de contraseñas y en los paneles; **nunca** en el repositorio ni en chats.

## 5. Paso 3 - Render (API)

1. Crea cuenta en <https://render.com> (con GitHub es lo más simple). Plan Free.
2. **New → Blueprint** → autoriza la app de GitHub de Render sobre el repositorio `erp` (puedes limitarla a ese repo) → selecciona el repo y la rama `main`. Render lee `render.yaml` y propone el servicio `erp-api` (Docker, Free, Frankfurt).
3. Render te pedirá los valores marcados `sync: false`:
   - `DATABASE_URL`: la cadena `erp_app` con pooler y esquema `postgresql+psycopg://`.
   - `DATABASE_URL_DIRECT`: la cadena `neondb_owner` directa y esquema `postgresql+psycopg://`.
   - `APP_BASE_URL`: aún no conoces la URL de Vercel; pon `https://pendiente.invalid` y corrígela en el paso 4.
   `SECRET_KEY` la genera Render (256 bits, una sola vez). El resto de variables ya viene en `render.yaml`.
4. **Apply**. Sigue **Logs** del servicio. Debe verse: `[entrypoint] alembic upgrade head`, las migraciones `0001` a `0003`, y después `Application startup complete`. Si falla `create extension` o los `grant`, revisa la sección 4 (roles y extensiones).
5. Anota la URL pública (`https://erp-api-xxxx.onrender.com`). Comprueba desde tu terminal:
   ```bash
   curl -s https://erp-api-xxxx.onrender.com/api/v1/health        # {"status":"ok","version":"..."}
   curl -s https://erp-api-xxxx.onrender.com/api/v1/health/ready  # {"status":"ok",...} si la BD responde
   ```
   La primera llamada tras dormir puede tardar alrededor de un minuto.
6. **Región**: no se puede cambiar después de crear el servicio.

## 6. Paso 4 - Vercel (frontend)

1. **Antes de crear el proyecto**, edita `apps/web/vercel.json` y sustituye el destino de la primera regla de `rewrites`:
   ```json
   "destination": "https://cambiar-por-tu-servicio.onrender.com/api/:path*"
   ```
   por tu URL de Render (conserva `/api/:path*`). Compruébalo: `grep -n cambiar-por apps/web/vercel.json` no debe devolver nada. Haz commit y push (lo haces tú). Vercel no admite variables de entorno dentro de `rewrites`, por eso la URL va en el archivo.
2. Crea cuenta en <https://vercel.com> (plan **Hobby**).
3. **Add New → Project** → importa `erp` → **Root Directory**: `apps/web` → **Framework Preset**: Vite. `installCommand` y `buildCommand` vienen de `vercel.json` (suben a la raíz del monorepo porque el workspace npm y el `package-lock.json` están en la raíz); deja activada la opción **Include source files outside of the Root Directory**.
4. **No definas `VITE_API_URL`.** El frontend usa `/api/v1` relativo; si lo apuntaras a la URL de Render, las cookies dejarían de ser de mismo origen y la CSP (`connect-src 'self'`) bloquearía las llamadas.
5. **Deploy**. Anota la URL (`https://erp-xxxx.vercel.app`).
6. Vuelve a Render → servicio `erp-api` → **Environment** → `APP_BASE_URL` = esa URL → guarda (redespliega).
7. Si al abrir la URL aparece un muro de login de Vercel, es la *Deployment Protection* de Vercel para esa URL; usa el dominio de producción del proyecto (**Settings → Domains**) o ajusta la protección en **Settings → Deployment Protection**.

### Cómo se comporta con el rewrite (cookies, CSRF, CORS, hosts, proxies)

Revisado leyendo `apps/api/src/erp/shared/security.py`, `config.py`, `main.py`, `middleware.py` y `rate_limit.py`. **No se ha probado de extremo a extremo** (sección 10, paso de verificación).

| Aspecto | Comportamiento | Valor que debes usar |
|---|---|---|
| Origen | El navegador solo habla con `erp-xxxx.vercel.app`; Vercel reenvía `/api/*` a Render sin cambiar la URL visible ([Vercel, rewrites](https://vercel.com/docs/routing/rewrites)). | - |
| Cookie `erp_session` | `HttpOnly; Secure; SameSite=Lax; Path=/api`, sin `Domain`: queda ligada al host de Vercel. El rewrite conserva el prefijo `/api`, así que el navegador la envía. | `COOKIE_SECURE=true` (obligatorio en `production`; la API no arranca sin ello) |
| Cookie `erp_csrf` | Legible por JS, `Path=/`, `SameSite=Lax`. La SPA la copia a la cabecera `X-CSRF-Token` (doble envío, HMAC ligado a la sesión). Todo es del mismo sitio, así que `Lax` basta. | - |
| CORS | Con mismo origen no hay CORS. Si `CORS_ORIGINS` está vacío, la API ni monta el middleware. | **`CORS_ORIGINS` sin definir** (no pongas la URL de Vercel) |
| `ALLOWED_HOSTS` | `TrustedHostMiddleware` solo si no es `*`. Render enruta por `Host`, así que el tráfico que llega desde Vercel lleva `*.onrender.com`; las comprobaciones de salud de Render podrían usar otro `Host` (no verificado). | `*` en el primer despliegue. Opcional, después de verificar que el despliegue sigue sano: `erp-api-xxxx.onrender.com` |
| `TRUSTED_PROXIES` / `TRUSTED_PROXY_HOPS` | uvicorn arranca con `--no-proxy-headers` (`docker-entrypoint.sh`, `tools/dev.sh`): la app es la **única** fuente de la IP del cliente (`client_ip()`). `TRUSTED_PROXIES` admite IPs y redes CIDR: si el par TCP está en la lista se recorre `X-Forwarded-For` de derecha a izquierda saltando proxies de confianza. `TRUSTED_PROXY_HOPS=n` indica cuántos proxies de confianza hay delante de la app: el cliente es el n-ésimo valor de `X-Forwarded-For` contando desde la derecha (lo que añade cada proxy; lo anterior lo controla el atacante). El par TCP en Render no tiene IP fija, por eso se usan saltos y no CIDR. | **`TRUSTED_PROXY_HOPS=2`** (Vercel + Render) y `TRUSTED_PROXIES` vacío |
| Cabeceras de seguridad | `vercel.json` aplica la CSP y demás a todo salvo `/api/*`; la API añade las suyas (`nosniff`, HSTS, `frame-ancestors 'none'`, `Cache-Control: no-store`). Se excluye `/api` de la CSP de Vercel para no romper la visualización de PDF. | - |
| Caché | Vercel puede cachear respuestas de orígenes externos si traen `Cache-Control`; la API envía `no-store` y además `vercel.json` desactiva la caché de rewrites en `/api/*` (`x-vercel-enable-rewrite-caching: 0`). | - |
| Tiempo máximo | 120 s para peticiones proxied ([Vercel, límites](https://vercel.com/docs/limits)); cubre el arranque en frío de Render (~1 min). | - |

**Valor recomendado: `TRUSTED_PROXY_HOPS=2`.** Vercel añade la IP del visitante a `X-Forwarded-For` y Render añade la de Vercel: la cabecera llega como `visitante, ip_de_vercel` y el cliente es el 2.º valor desde la derecha. Un visitante que falsifique la cabecera solo añade valores a la izquierda, que se ignoran. **Verifícalo tras el primer despliegue** (no se ha probado contra Vercel/Render): haz un login fallido y comprueba en `audit_log.ip` que aparece tu IP pública y no una IP de Render/Vercel; si aparece la de Vercel, baja a `TRUSTED_PROXY_HOPS=1`; si es privada de Render, el rewrite no está pasando la cabecera: déjalo en `0`. Con `0`/vacío la IP que ve la API es la del proxy (límite de login compartido por todos y `audit_log.ip` poco útil), que es lo seguro cuando no se ha verificado. No pongas un valor mayor que el número real de proxies: el visitante podría elegir su propia IP.

CSP aplicada (RC-17, `docs/02-arquitectura.md` §7.4): `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests`. Comprobado contra `apps/web/dist/index.html`: no hay scripts en línea; la fuente Inter está autoalojada (`@fontsource-variable/inter`). `img-src data: blob:` es una holgura para iconos/logos incrustados; si no los usas, quítala. Si la consola del navegador muestra violaciones de CSP, **no** relajes `script-src`: avisa.

## 7. Paso 5 - Secrets de GitHub Actions

En el repo: **Settings → Secrets and variables → Actions → New repository secret**.

1. Clave de backup (en tu equipo, nunca en GitHub):
   ```bash
   sudo pacman -S age            # Arch/CachyOS; en otros sistemas, el paquete "age"
   age-keygen -o ~/erp-backup.key
   ```
   Imprime `Public key: age1...`. **Guarda `~/erp-backup.key` (clave privada) en tu gestor de contraseñas y haz copia fuera del equipo**: sin ella los backups son irrecuperables.
2. Secrets:

   | Secret | Valor |
   |---|---|
   | `NEON_DIRECT_URL` | cadena **directa** del rol `neondb_owner` con esquema `postgresql://` (sin `+psycopg`) |
   | `BACKUP_AGE_PUBLIC_KEY` | `age1...` (la clave pública) |

3. Prueba: **Actions → Backup de la base de datos → Run workflow**. Debe terminar en verde y subir un artifact `erp-AAAAMMDDThhmmssZ.dump.age`. Prueba igual **Particiones de auditoría**.
4. **Probar la restauración antes de usar el sistema en serio** (RNF-BCK-002):
   ```bash
   gh run download <id-del-run> -n erp-AAAAMMDDThhmmssZ.dump.age
   age -d -i ~/erp-backup.key erp-*.dump.age > erp.dump
   pg_restore --list erp.dump | head          # comprobación rápida
   # restaurar en una rama nueva de Neon o en PostgreSQL local (nunca sobre producción):
   pg_restore --no-owner --dbname "<url de destino>" erp.dump
   ```
   Si restauras en una BD nueva, crea antes los roles `erp_app` (y `neondb_owner` si procede) y vuelve a conceder privilegios, o usa `--no-owner` y relanza `alembic upgrade head` en una BD vacía y carga solo datos.

**Los artifacts caducan** (RC-40): `backup.yml` usa `retention-days: 30` (el valor por defecto de GitHub es 90 días, [GitHub Docs](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/removing-workflow-artifacts)). Pasado el plazo se borran solos. GitHub Free da **500 MB** de almacenamiento para artifacts y Packages en repos privados ([GitHub Docs, facturación](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions)): 30 copias diarias exigen que cada copia pese menos de unos 16 MB. Con una BD pequeña sobra; si crece, baja `retention-days` o descarga copias a tu equipo. Para guardar algo más de 30 días, descárgalo y archívalo fuera de GitHub.

## 8. Variables de entorno

Nunca se guardan valores reales en el repositorio (`.env` está en `.gitignore`; `apps/api/.env.example` solo trae valores de desarrollo).

### 8.1 Render (servicio `erp-api`)

| Variable | ¿Secreta? | Dónde se define | Valor / ejemplo |
|---|---|---|---|
| `ENVIRONMENT` | no | `render.yaml` | `production` |
| `COOKIE_SECURE` | no | `render.yaml` | `true` |
| `LOG_LEVEL` | no | `render.yaml` | `INFO` |
| `EXPOSE_OPENAPI` | no | `render.yaml` | `false` (pon `true` solo para depurar) |
| `RUN_MIGRATIONS` | no | `render.yaml` (también en `apps/api/.env.example`) | `true` (o `false` si migras con `migrate.yml`) |
| `SECRET_KEY` | **sí** | Render lo genera (`generateValue`) | no la copies a ningún sitio; cambiarla cierra todas las sesiones |
| `DATABASE_URL` | **sí** | panel de Render (te la pide el Blueprint) | `postgresql+psycopg://erp_app:CLAVE@ep-xxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require` |
| `DATABASE_URL_DIRECT` | **sí** | panel de Render | `postgresql+psycopg://neondb_owner:CLAVE@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require` |
| `APP_BASE_URL` | no | panel de Render | `https://erp-xxxx.vercel.app` |
| `ALLOWED_HOSTS` | no | `render.yaml` | `*` (ver sección 6) |
| `TRUSTED_PROXIES` | no | **sin definir** | vacío; admite IPs y CIDR (ver sección 6) |
| `TRUSTED_PROXY_HOPS` | no | panel de Render | `2` (Vercel + Render); `0` si no lo has verificado (ver sección 6) |
| `CORS_ORIGINS` | no | **sin definir** | vacío: mismo origen |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | no | `render.yaml` | `3` / `2` |
| `SESSION_IDLE_MINUTES` / `SESSION_ABSOLUTE_HOURS` | no | `render.yaml` | `30` / `12` |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_LOCK_MINUTES` / `RATE_LIMIT_PER_MINUTE` | no | opcional (por defecto 5 / 15 / 20) | - |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | `SMTP_PASSWORD` y `SMTP_USER` sí | opcional, panel de Render | Sin `SMTP_HOST` el admin genera el enlace de restablecimiento (RC-15). Render Free bloquea salida por los puertos 25, 465 y 587 ([Render, plan gratuito](https://render.com/docs/free)): elige un proveedor con otro puerto (p. ej. 2525) |
| `DEMO_ENABLED` | no | `render.yaml` | `true`: activa `POST /auth/demo` y siembra la empresa demo al arrancar si no existe (sección 9.1). `false`/ausente: `POST /auth/demo` responde 404 y no se siembra nada |
| `DEMO_SESSION_HOURS` / `DEMO_RATE_LIMIT_PER_MINUTE` | no | opcional (por defecto 2 / 10) | caducidad absoluta de la sesión demo; intentos de `POST /auth/demo` por IP y minuto |
| `PORT` | no | lo fija Render | no la definas |
| `DEV_ADMIN_PASSWORD` | - | **no la definas en producción** | solo desarrollo; `seed-dev` se niega a correr en `production` |

### 8.2 Vercel (proyecto `apps/web`)

| Variable | ¿Secreta? | Valor |
|---|---|---|
| `VITE_API_URL` | no | **no definir** (por defecto `/api/v1`). La URL de Render va en `vercel.json`, no en variables |

### 8.3 GitHub Actions

| Nombre | Tipo | ¿Secreta? | Usada por | Ejemplo |
|---|---|---|---|---|
| `NEON_DIRECT_URL` | Secret | **sí** | `backup.yml`, `audit-partitions.yml`, `migrate.yml` | `postgresql://neondb_owner:CLAVE@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require` |
| `BACKUP_AGE_PUBLIC_KEY` | Secret | no es sensible, pero se guarda como secret | `backup.yml` | `age1qxxxxxxxx...` |
| `KEEP_WARM_ENABLED` | Variable | no | `keep-warm.yml` | `true` (por defecto no existe: desactivado) |
| `API_HEALTH_URL` | Variable | no | `keep-warm.yml` | `https://erp-api-xxxx.onrender.com/api/v1/health` |

No hacen falta `RENDER_DEPLOY_HOOK` ni `CRON_SECRET` (mencionados en `docs/02` §11.3): el despliegue de Render se dispara por Git con `checksPass`, y no hay endpoint cron.

### 8.4 Solo en tu equipo

| Qué | Dónde |
|---|---|
| Clave privada `age` (`~/erp-backup.key`) | gestor de contraseñas + copia fuera del equipo. Nunca en GitHub, Render ni Vercel |
| Contraseña de `erp_app` y de `neondb_owner` | gestor de contraseñas |

## 9. Primer arranque: crear empresa y administrador (sin datos demo)

`python -m erp.cli create-admin` crea, en una BD vacía y con `ENVIRONMENT=production` si hace falta: la empresa, sus ajustes, el ejercicio y las series, los permisos, los roles de sistema (Admin, Gerente, Ventas...) y el usuario administrador con rol Admin. **No uses `seed-dev` contra Neon** (crearía `admin@demo.erp.local` con una contraseña conocida; además se niega a correr en `production`).

Render Free no ofrece shell ni SSH ([Render, SSH](https://render.com/docs/ssh)): se ejecuta **desde tu equipo**, con el venv de `apps/api` y `DATABASE_URL_DIRECT` apuntando a Neon (rol propietario), **solo cuando tú lo decidas** y después de que las migraciones estén aplicadas (el primer despliegue con `RUN_MIGRATIONS=true`, o `alembic upgrade head` a mano):

```bash
cd apps/api
export DATABASE_URL_DIRECT="postgresql+psycopg://neondb_owner:CLAVE@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require"
export ENVIRONMENT=production COOKIE_SECURE=true SECRET_KEY="valor-cualquiera-de-32-o-mas-caracteres-............"
# Opcion A: contrasena por variable de entorno (nunca como argumento: se veria en `ps` y en el historial)
read -rs ADMIN_PASSWORD && export ADMIN_PASSWORD
.venv/bin/python -m erp.cli create-admin --email tu@correo.es --name "Tu Nombre" \
    --company-name "Mi Empresa S.L." --tax-id B12345674 --base-currency EUR
# Opcion B: sin contrasena -> imprime un enlace de alta (caduca en 1 hora; APP_BASE_URL debe ser la URL de Vercel)
APP_BASE_URL=https://erp-xxxx.vercel.app .venv/bin/python -m erp.cli create-admin ... --no-password
# Opcion C: interactivo (en una terminal pregunta lo que falte y pide la contrasena con getpass)
.venv/bin/python -m erp.cli create-admin
```

Notas:
- `create-admin` se conecta con `DATABASE_URL_DIRECT` (propietario, sin pooler) si está definida y, si no, con `DATABASE_URL`. Usa el rol propietario: crea empresa, roles y permisos fuera de una petición de la API. `SECRET_KEY` y `COOKIE_SECURE` solo hacen falta para que `ENVIRONMENT=production` pase la validación de configuración; el CLI no firma nada con ellos.
- Datos por flags o por variables: `ADMIN_EMAIL`, `ADMIN_NAME`, `COMPANY_NAME`, `COMPANY_TAX_ID`, `COMPANY_CURRENCY`; la contraseña, por `ADMIN_PASSWORD` (o la variable que indiques con `--password-env`). Se valida con la política de contraseñas (≥ 10 caracteres, no común) y **nunca se imprime ni se registra**.
- **Idempotente**: si el usuario y la empresa (por NIF) ya existen no cambia nada ("sin cambios") y no toca la contraseña existente. Si la empresa existe y el usuario no, lo crea y lo añade como Admin; si el usuario existe y la empresa no, crea la empresa con él como Admin.
- Después entra en la web con ese email, cambia lo que quieras desde *Empresa* y crea el resto de usuarios desde *Usuarios*.

### 9.1 Empresa y acceso de demostración (vivero ficticio, solo lectura)

La API incluye una empresa demo *Vivero Los Andes S.A.S.* (Bogotá, COP, ~45 productos, 12 clientes, 6 proveedores, ~6 meses de compras, ventas, cobros y pagos) y un acceso **sin iniciar sesión y sin poder cambiar nada**: `POST /api/v1/auth/demo` (docs/03 §1.1). No necesita secretos: no hay contraseña (el usuario `demo@vivero.invalid` tiene un hash imposible).

- **Activarlo**: `DEMO_ENABLED=true` (ya está en `render.yaml`). Al arrancar, un hilo en segundo plano comprueba si existe la empresa y, si no, la siembra; no retrasa `/health` (a los 5 s empieza). Mientras se siembra, `POST /auth/demo` responde `503 DEMO_NOT_READY` (el frontend puede reintentar).
- **Manualmente** (opcional): `python -m erp.cli seed-demo` (válido en `production`; usa `DATABASE_URL_DIRECT` si existe).
- **Seguro y repetible**: todo ocurre en **una única transacción** con un *advisory lock* (`pg_try_advisory_xact_lock`): dos procesos no siembran a la vez, un corte a mitad (Render Free duerme el servicio tras 15 min sin tráfico) deja la BD sin nada a medias y en el siguiente arranque se reintenta. Si la empresa ya existe no hace nada (solo resincroniza los permisos del rol demo con el catálogo actual).
- **Solo DML**: el seed no ejecuta DDL (`erp_app` basta: `select/insert/update/delete` concedidos en las migraciones 0001-0003; `audit_log` y `stock_moves` siguen siendo append-only y el seed solo inserta).
- **Tiempo**: ~700 llamadas a la API en proceso; ≈ 75 s con PGlite local. En Render Free (CPU compartida) y Neon espera unos minutos tras el primer despliegue; mantén la API despierta (abre la URL) hasta que `POST /auth/demo` devuelva 200.
- **Fechas**: los documentos van fechados en los últimos ~6 meses en orden cronológico (reloj simulado solo para el hilo del seed). Las marcas de auditoría y `created_at` son las reales de la carga (para no escribir en la partición `audit_log_default`); el historial se ve por la fecha de cada documento.
- **Separación**: el administrador real **no** es miembro de la demo y el usuario demo **no** lo es de ninguna otra empresa. Los vendedores ficticios (`*@vivero.invalid`) tampoco pueden iniciar sesión; el operador de carga `seed@vivero.invalid` queda desactivado al terminar.
- **Quitarla**: pon `DEMO_ENABLED=false` (el endpoint pasa a 404). Los datos quedan en la BD (la auditoría y los movimientos de stock son inmutables); para retirar la empresa hay que hacerlo a mano con el rol propietario.

## 10. Verificación final (checklist)

1. `curl -s https://<render>/api/v1/health` → `status: ok`; `/api/v1/health/ready` → `status: ok` (BD alcanzable).
2. Abre `https://<vercel>/`: carga la pantalla de acceso. Recarga en una ruta interna (por ejemplo `/ventas`): no debe dar 404 (fallback de SPA).
3. Inicia sesión con el administrador creado en la sección 9. En DevTools → Application → Cookies: `erp_session` con `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/api`; `erp_csrf` con `Path=/` y `Secure`.
4. Haz una operación de escritura (por ejemplo editar un ajuste de empresa): debe responder 2xx, no `403 CSRF_FAILED`.
5. DevTools → Network: la petición al documento trae `content-security-policy`; la consola no muestra violaciones de CSP.
6. DevTools → Network en una llamada `/api/v1/...`: cabeceras `x-content-type-options`, `strict-transport-security`, `cache-control: no-store`.
7. En Neon (SQL Editor): `select extname from pg_extension where extname in ('pg_trgm','btree_gist');` → 2 filas; `select count(*) from audit_log;` → hay filas de auditoría; revisa el tamaño en la consola frente al límite de 1 GB.
8. Espera más de 15 minutos sin usar la app y vuelve a abrirla: debe aparecer el aviso de arranque y recuperarse en ~1 minuto.
9. (Demo) `curl -s -X POST https://<vercel>/api/v1/auth/demo -i`: `200` con `"is_demo": true` y las cookies; un `POST` posterior con esa sesión devuelve `403 DEMO_READ_ONLY`.
10. Lanza a mano **Backup** y **Particiones de auditoría** en Actions (sección 7) y prueba la restauración.

## 11. Límites del plan gratuito que afectan a la app (verificados el 2026-12-09)

Los planes cambian: vuelve a comprobar las fuentes antes de depender de un límite (RK-07).

| Plataforma | Límite | Efecto en el ERP | Fuente |
|---|---|---|---|
| Render Free | Se duerme tras 15 min sin tráfico entrante; despertar tarda "about one minute" | Primer acceso lento; la SPA muestra `ServerWakeBanner` | [render.com/docs/free](https://render.com/docs/free) |
| Render Free | 750 horas de instancia/mes por workspace; si se agotan se suspende hasta el mes siguiente | Un servicio 24/7 (744 h) cabe; dos no | ídem |
| Render Free | 0.1 CPU, 512 MB de RAM, disco efímero | WeasyPrint con documentos grandes puede quedarse sin memoria (RK-08); nada se guarda en disco; un solo proceso uvicorn | ídem |
| Render Free | Sin `preDeployCommand`; sin shell ni SSH; sin salida por puertos 25, 465 y 587 | Migraciones en el arranque del contenedor o con `migrate.yml`; SMTP solo por otros puertos | [blueprint-spec](https://render.com/docs/blueprint-spec), [ssh](https://render.com/docs/ssh), [free](https://render.com/docs/free) |
| Render | Rollback desde el panel desactiva los autodeploys | Hay que reactivarlos después | [render.com/docs/rollbacks](https://render.com/docs/rollbacks) |
| Neon Free | 1 GB por proyecto; 100 CU-h/mes por proyecto; escala a cero a los 5 min (no se puede desactivar); restauración de hasta 6 h; 5 GB de transferencia salida/mes | El primer acceso tras inactividad suma el despertar de Neon; vigilar el tamaño (auditoría limitada a 12 meses, ADR-026) | [neon.com/docs/introduction/plans](https://neon.com/docs/introduction/plans) |
| Vercel Hobby | Proxy a origen externo: 120 s máximo | Cubre el arranque en frío de Render | [vercel.com/docs/limits](https://vercel.com/docs/limits) |
| Vercel Hobby | Cuotas incluidas (100 GB de transferencia, 1 M de peticiones CDN, 100 despliegues/día); Vercel puede pausar un equipo Hobby que las supere | Holgado para uso personal | [plans/hobby](https://vercel.com/docs/plans/hobby), [fair use](https://vercel.com/docs/limits/fair-use-guidelines) |
| Vercel Hobby | **Uso no comercial** (RK-03, RC-08). No he podido confirmar la redacción exacta en la documentación consultada; revisa los [Términos de Vercel](https://vercel.com/legal/terms#fair-use) | Si el ERP se usa en una empresa real, migrar a Netlify/Cloudflare Pages o VM propia | `docs/02` §13 RK-03 |
| Vercel Hobby | Rollback instantáneo solo a la versión inmediatamente anterior | Ver sección 12 (revertir) | [instant-rollback](https://vercel.com/docs/instant-rollback) |
| Vercel (general) | Despliega en cada push, **no espera a GitHub Actions** por defecto | La web puede publicarse con CI en rojo: protege `main` con reglas de rama y fusiona solo con PR verdes | - |
| GitHub Free (repo privado) | 500 MB de artifacts/Packages; cómputo incluido de 12 USD/mes (~2.000 min en runner Linux de 2 núcleos) | Backups pequeños; `keep-warm` gasta casi la mitad de los minutos | [GitHub billing](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions) |
| GitHub Actions | Los artifacts caducan (aquí 30 días) | Los backups no son un archivo permanente (RC-40) | [artifacts](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/removing-workflow-artifacts) |
| GitHub Actions | Las tareas programadas se desactivan solas tras 60 días sin actividad **solo en repos públicos** | En repo privado no aplica; si lo haces público, sí | [GitHub Docs](https://docs.github.com/en/actions/using-workflows/disabling-and-enabling-a-workflow) |

**Keep-warm** (`keep-warm.yml`): desactivado. Para activarlo define la variable `KEEP_WARM_ENABLED=true` y `API_HEALTH_URL`. Lee antes el comentario del workflow: gasta minutos de Actions, los crons de GitHub no son puntuales y no garantiza que Render no se duerma.

## 12. Cómo revertir

- **API (Render)**: servicio → **Deploys** → en un despliegue anterior correcto, **Rollback** → confirmar. Ojo: el rollback desde el panel desactiva los autodeploys; reactívalos en **Settings** cuando arregles el problema. Solo es posible si el artefacto de esa versión sigue disponible ([Render, rollbacks](https://render.com/docs/rollbacks)). Alternativa sin depender de eso: `git revert <commit>` y push; el CI valida y Render redespliega.
- **Web (Vercel)**: proyecto → tarjeta de **Production Deployment** → **Instant Rollback** (en Hobby, a la versión inmediatamente anterior). Después Vercel deja de asignar automáticamente los nuevos pushes: pulsa **Manage** y promociona un despliegue para volver a la normalidad ([Vercel, rollback](https://vercel.com/docs/instant-rollback)).
- **Base de datos**: el rollback de código **no** deshace migraciones. Antes de una migración arriesgada, lanza el workflow **Backup**. Para deshacer una migración: `alembic downgrade -1` desde tu equipo con `DATABASE_URL_DIRECT` (solo si la migración tiene `downgrade`; revisa y confirma antes). Como red de seguridad, Neon permite restaurar a un punto de las últimas 6 horas desde la consola (**Restore**); restaura primero en una rama nueva y comprueba antes de sustituir nada.
- Las migraciones deben ser compatibles hacia atrás con la versión anterior del código (patrón expand/contract, `docs/02` §11.4); si no lo son, el rollback de la API dejará de funcionar tras migrar.

## 13. Qué se ha validado y qué no

Validado en local (2026-12-09):
- Sintaxis y esquema: los cinco workflows contra el JSON Schema de GitHub Workflow (SchemaStore), `render.yaml` con un parser YAML, `apps/web/vercel.json` contra el esquema oficial de Vercel.
- `npm run build:web` desde `apps/web` con los mismos comandos de `vercel.json` (`cd ../.. && npm run build:web`): compila y genera `dist`.
- Empaquetado de la API fuera de editable: instalación de dependencias extraídas de `pyproject.toml` y `pip install --no-deps .` en un venv limpio (Python 3.14 local; la imagen usa 3.13); las plantillas PDF y `common_passwords.txt` se incluyen.
- `docker-entrypoint.sh` con uvicorn real en modo `ENVIRONMENT=production`: responde 200 en `/api/v1/health`, `/health/ready` da 503 sin BD (esperado), SIGTERM produce apagado ordenado, y falla con mensaje claro si falta `DATABASE_URL_DIRECT`.
- `ruff check`, `ruff format --check`, `mypy src`, `eslint` y `pytest` (212 tests, 4 min 25 s) pasan en el estado actual del árbol (otros agentes están editando código a la vez). `vitest`: 152 pasan y 1 falla de forma repetible (`LinesEditor.test.tsx`, "100 líneas se montan y editan", timeout de 5 s): el CI web fallará hasta que se arregle o se amplíe el timeout (tarea del frontend).

**No validado:**
- **El `Dockerfile` no se ha construido**: este equipo no tiene Docker (no se ha intentado instalarlo). El job `docker` de `ci.yml` lo construirá en el primer push; hasta entonces es una incógnita (en particular, el nombre exacto de los paquetes Debian de WeasyPrint en `python:3.13.18-slim-trixie`).
- Los workflows no se han ejecutado en GitHub (`backup.yml` necesita Neon real; `pg_dump`, `age` y `psql` no están instalados aquí).
- Nada contra Vercel, Render ni Neon: el comportamiento de cookies/CSRF a través del rewrite está deducido del código y de la documentación, no medido.
- Lockfile de Python: `apps/api/requirements.lock` fija las versiones exactas de las dependencias de runtime (cierre transitivo) y el `Dockerfile` las instala con `--no-deps`. Se generó con Python 3.14 (el del entorno de desarrollo) y se comprobó que instala en un venv limpio y que el paquete importa y exporta el OpenAPI; la imagen usa Python 3.13, que **no se ha probado** (no hay Docker en este entorno): si algún paquete no tuviera rueda para 3.13, regenera el lock con 3.13. Para regenerarlo tras cambiar dependencias: instalar en un venv limpio `pip install -e ".[dev]"` y volcar el cierre de `[project].dependencies` (ver cabecera del archivo); revisa el diff antes de desplegar.

## 14. Pendientes que dependen del backend

1. ~~Primer administrador y empresa en producción~~: hecho, `erp.cli create-admin` (sección 9).
2. ~~IP real del cliente tras Vercel + Render~~: hecho en código (`TRUSTED_PROXY_HOPS`, CIDR en `TRUSTED_PROXIES`, uvicorn con `--no-proxy-headers`). Falta **verificar el valor `2` contra el despliegue real** (sección 6).
3. **Opcional - restringir el origen a Vercel**: cabecera secreta que Vercel añade en el rewrite y que la API exige (recomendado en la documentación de Vercel, apartado *Restricting your origin to Vercel traffic*). Hoy la API también es accesible directamente en `*.onrender.com` (con CORS cerrado, pero sin esa barrera).
4. ~~`RUN_MIGRATIONS` en `.env.example`~~ y ~~lockfile de Python~~: hechos (`apps/api/.env.example`, `apps/api/requirements.lock`).
6. Archivo de auditoría exportada (ADR-026, RC-40): `fn_audit_detach_old_partitions` existe, pero el procedimiento de exportación a Assets de GitHub Release no está automatizado. No hace falta hasta que existan particiones de más de 12 meses.

## 15. Plan B gratuito (documentado, no montado; RC-08)

- **Local**: `tools/dev.sh` (PGlite + API en :8000) para desarrollo, o PostgreSQL 17 con `db/docker-compose.yml` y la API con `uvicorn --factory erp.main:create_app`. No hay todavía un `docker-compose.yml` completo (API + web) en el repositorio.
- **Oracle Cloud Always Free (VM ARM)**: sin límites prácticos de volumen, pero pide tarjeta para verificar la cuenta, hay que administrarla (Caddy para HTTPS, actualizaciones) y existe el riesgo de que reclamen instancias ociosas (`docs/02` §11.2). No he comprobado los límites actuales de Oracle: verifícalos antes de elegirlo.
- Para uso empresarial real en lugar de Vercel Hobby: Netlify o Cloudflare Pages (este último necesitaría una Function como proxy) o VM propia (RK-03).
