# Plataforma de QA con IA supervisada (MVP)

Plataforma interna para evaluar chats y emails con una rúbrica por campaña (cliente), donde la IA
propone y el analista aprueba. **Estado actual:** base técnica (login por campaña, aislamiento de
datos, PostgreSQL, migraciones) y módulo de IA (evaluación con rúbrica por campaña, probado con un
simulador y con evaluaciones importadas), flujo de revisión del analista con métricas de
concordancia y tiempo. Pendiente: cola priorizada, panel de agentes y reporte diario.

> Todos los datos son sintéticos. Las campañas de demo son ficticias.

## Arranque rápido (Docker)

```bash
cp .env.example .env
# edita .env: cambia POSTGRES_PASSWORD (y la misma clave dentro de DATABASE_URL)
# y genera JWT_SECRET con: openssl rand -hex 32
docker compose up --build
docker compose exec backend python -m app.cli seed-demo
# datos de demo completos (69 interacciones y 15 agentes ficticios):
docker compose exec backend python -m app.cli import-evaluations --campaign demo-ecommerce --file data/evaluations/demo-ecommerce.claude-chat.json
docker compose exec backend python -m app.cli import-evaluations --campaign demo-fintech --file data/evaluations/demo-fintech.claude-chat.json
docker compose exec backend python -m app.cli evaluate --campaign demo-ecommerce --limit 50
docker compose exec backend python -m app.cli evaluate --campaign demo-fintech --limit 50
```

- Frontend: http://localhost:5173
- API y documentación: http://localhost:8000/docs
- Usuarios demo (clave `DEMO_PASSWORD`, por defecto `demo-1234-only`):
  `analista.ecommerce` y `analista.fintech`. Cada uno ve solo su campaña.

## Administración (sin rol admin en la app)

El equipo de desarrollo prepara cada campaña con comandos:

```bash
docker compose exec backend python -m app.cli create-campaign --slug cliente-x --name "Cliente X" --color "#1f6f5c" --channels chat,ticket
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

## Evaluaciones hechas por Claude en un chat (proveedor temporal)

Mientras no haya API key, las 9 interacciones demo fueron evaluadas por Claude en una conversación y
guardadas en `backend/data/evaluations/*.claude-chat.json`. Se cargan con el mismo pipeline de
validación (el total y las alertas críticas los calcula el código):

```bash
docker compose exec backend python -m app.cli import-evaluations --campaign demo-ecommerce --file data/evaluations/demo-ecommerce.claude-chat.json
docker compose exec backend python -m app.cli import-evaluations --campaign demo-fintech --file data/evaluations/demo-fintech.claude-chat.json
```

Cada evaluación guarda su origen (`provider = claude-chat`). **No es una integración automática ni
un resultado de producción:** es una muestra de 9 casos sintéticos, no determinista, pensada para
probar el flujo. Nunca pegues datos reales de clientes en un chat.

## Navegación, agentes y ranking

- **Pestañas:** Inicio, Chats y Tickets. Tickets (donde entra el correo) solo aparece si la campaña
  maneja ese canal (`--channels`).
- **Filtro por agente:** se busca por nombre completo; sirve en Chats y Tickets y se conserva al
  cambiar de pestaña.
- **Perfil del agente:** QA promedio, historial, dónde destaca (criterios con promedio de 80 o más)
  y áreas de mejora (menos de 70). Usa el puntaje del analista si ya revisó; si no, el de la IA.
- **Ranking:** solo el top 5 de la campaña, y solo agentes con al menos 3 evaluaciones. Los demás no
  se exponen en el ranking (el perfil individual sí se puede consultar buscando por nombre).
- Los nombres de los agentes de demo son inventados. No uses nombres de empleados reales en pruebas.

## Flujo de revisión y métricas

El analista abre una interacción evaluada (arranca el cronómetro en el servidor), ajusta los puntajes
si hace falta y guarda: queda **aprobada** (sin cambios) o **corregida**. De ahí salen:

- **Concordancia IA–analista:** % de criterios donde ambos difieren 10 puntos o menos (umbral provisional).
- **Tiempo de revisión** por interacción (tope de 30 min para ignorar pestañas olvidadas).
- **Ahorro estimado:** requiere una línea base que medirás tú cronometrando revisiones manuales:

```bash
docker compose exec backend python -m app.cli set-baseline --campaign demo-ecommerce --seconds 300
```

Sin esa línea base no se calcula ahorro (el 300 del ejemplo es solo un ejemplo).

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
2. Cola priorizada (alertas y puntajes bajos primero), panel de agentes y temas recurrentes.
3. Job nocturno y reporte diario.
4. Fase 2: SSO con el proveedor de identidad de la empresa y Row-Level Security en PostgreSQL.
