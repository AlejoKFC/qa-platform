# Plataforma de QA con IA supervisada (MVP)

Plataforma interna para evaluar chats y emails con una rúbrica por campaña (cliente), donde la IA
propone y el analista aprueba. **Estado actual:** base técnica (login por campaña, aislamiento de
datos, PostgreSQL, migraciones) y módulo de IA (evaluación con rúbrica por campaña, probado con un
simulador). Pendiente: flujo de aprobación del analista, panel y reporte diario.

> Todos los datos son sintéticos. Las campañas de demo son ficticias.

## Arranque rápido (Docker)

```bash
cp .env.example .env
# edita .env: cambia POSTGRES_PASSWORD (y la misma clave dentro de DATABASE_URL)
# y genera JWT_SECRET con: openssl rand -hex 32
docker compose up --build
docker compose exec backend python -m app.cli seed-demo
```

- Frontend: http://localhost:5173
- API y documentación: http://localhost:8000/docs
- Usuarios demo (clave `DEMO_PASSWORD`, por defecto `demo-1234-only`):
  `analista.ecommerce` y `analista.fintech`. Cada uno ve solo su campaña.

## Administración (sin rol admin en la app)

El equipo de desarrollo prepara cada campaña con comandos:

```bash
docker compose exec backend python -m app.cli create-campaign --slug cliente-x --name "Cliente X" --color "#1f6f5c"
docker compose exec backend python -m app.cli create-user --username ana.perez --campaign cliente-x
```

## Evaluación con IA

```bash
docker compose exec backend python -m app.cli evaluate --campaign demo-ecommerce --limit 20
```

- Por defecto usa el **simulador** (`AI_PROVIDER=mock`): corre sin API key, pero puntúa por palabras
  clave y se equivoca en casos que un modelo real resolvería (por ejemplo, exigir verificación de
  identidad en una conversación donde no aplica). Sirve para probar el flujo, no la calidad de la IA.
- El proveedor real (`AI_PROVIDER=anthropic`) está implementado pero **sin probar**: necesita una API
  key y un modelo válido en `.env`.
- Solo evalúa interacciones sin evaluación previa con la rúbrica activa, con tope por corrida
  (`AI_MAX_EVALS_PER_RUN`) y de texto por interacción (`AI_MAX_CHARS`).
- Solo se dispara por CLI (equipo de desarrollo), no desde la web, para que un analista no pueda
  generar gasto sin control.

## Paleta

Los colores base (índigo `#28285b`, azul noche `#131834`, fondo `#f8f9fc`, acentos coral `#ff5c5c`,
amarillo `#ffdc64` y azul `#a0b9fc`) se muestrearon de una captura de hirehoratio.com. Viven en
`frontend/src/theme.css`, el único archivo que hay que tocar para ajustar la marca. Los colores de
estado del puntaje (verde, ámbar, rojo) son semánticos y no vienen de la marca. Si Horatio tiene una
guía de marca oficial, esa prevalece.

El logo no está incluido: guarda el archivo blanco de la marca como
`frontend/public/logo-horatio-white.svg` y aparecerá en la cabecera.

## Tests y calidad

```bash
docker compose exec backend pytest        # corre sobre PostgreSQL real y aplica las migraciones
docker compose exec backend ruff check .
docker compose exec backend mypy app tests
```

## Estructura

```
backend/   FastAPI + SQLAlchemy + Alembic (app/core, db, api, services, ai, jobs)
frontend/  React + Vite + TypeScript
data/      datos sintéticos (a futuro)
docs/      decisiones de diseño y preguntas de entrevista
```

## Decisiones clave

- **Una campaña por usuario**, derivada del usuario al iniciar sesión (no hay selector de compañía,
  que expondría la lista de clientes).
- **Aislamiento en tres capas:** todas las consultas pasan por `scoped_select` (backend),
  las rutas responden 404 ante recursos de otra campaña, y la BD rechaza evaluaciones que mezclen
  campañas (claves foráneas compuestas).
- **La campaña se lee de la BD en cada request**, no del token: reasignar o desactivar un usuario
  aplica de inmediato.
- Contraseñas con argon2; login con mensaje genérico y tiempos igualados.

Detalle y respuestas para entrevista en `docs/decisiones.md`.

## Siguientes pasos

1. Probar el proveedor real con una API key y comparar contra puntajes de un analista humano.
2. Flujo de revisión: aprobar o corregir y medir el tiempo (base del "tiempo ahorrado").
3. Cola priorizada, panel, job nocturno y reporte diario.
4. Fase 2: SSO con el proveedor de identidad de la empresa y Row-Level Security en PostgreSQL.
