# Plataforma de QA con IA supervisada (MVP) — interfaz en inglés

Plataforma interna para evaluar chats y emails con una rúbrica por campaña (cliente), donde la IA
propone y el analista aprueba. **Estado actual:** base técnica (login por campaña, aislamiento de
datos, PostgreSQL, migraciones) y módulo de IA (evaluación con rúbrica por campaña, probado con un
simulador y con evaluaciones importadas), flujo de revisión del analista con métricas de
concordancia y tiempo, panel de agentes, reporte diario por correo, alertas a Slack e ingesta de
interacciones por CSV con anonimización. Pendiente: conector directo con Zendesk y probar un modelo
de IA real.

> Todos los datos son sintéticos. Las campañas de demo son ficticias.

## Arranque rápido (Docker)

La forma más fácil es **GitHub Codespaces** (sección siguiente): arranca solo. En tu computador:

```bash
bash .devcontainer/setup.sh   # crea .env con contraseña de BD y JWT_SECRET aleatorios
docker compose up --build
docker compose exec backend python -m app.cli seed-demo
# datos de demo completos (69 interacciones y 15 agentes ficticios):
docker compose exec backend python -m app.cli import-evaluations --campaign demo-ecommerce --file data/evaluations/demo-ecommerce.claude-chat.json
docker compose exec backend python -m app.cli import-evaluations --campaign demo-fintech --file data/evaluations/demo-fintech.claude-chat.json
docker compose exec backend python -m app.cli evaluate --campaign demo-ecommerce --limit 50
docker compose exec backend python -m app.cli evaluate --campaign demo-fintech --limit 50
```

Analistas demo: `analista.ecommerce` y `analista.fintech`. La interfaz completa está en inglés.

- Frontend: http://localhost:5173 (el navegador llama a la API en `/api`, y Vite la reenvía al
  backend: un solo puerto, sin CORS)
- API y documentación: http://localhost:8000/docs
- Bandeja de correo de prueba (Mailpit): http://localhost:8025
- Usuarios demo (clave `DEMO_PASSWORD`, por defecto `demo-1234-only`):
  `analista.ecommerce` y `analista.fintech`. Cada uno ve solo su campaña.
- Portal de staff (desarrolladores y managers): agrega `#/staff` a la URL del frontend.
  Usuarios `dev.demo` y `manager.demo`, misma clave demo.

## Correrlo sin instalar nada (GitHub Codespaces)

El repo trae una configuración de Codespaces (`.devcontainer/`). Al crear el Codespace todo
arranca solo: crea el `.env` con claves aleatorias, levanta Docker, carga los datos demo y envía un
primer reporte a la bandeja de prueba. Se puede crear desde el teléfono y abrir la página en otro
equipo.

### 1. Crear el Codespace (teléfono o computador)

En github.com (en el teléfono usa el navegador, no la app): tu repo → botón verde **Code** →
pestaña **Codespaces** → **Create codespace on main**.

La primera vez tarda unos **5 a 10 minutos** (construye las imágenes). No hace falta escribir
nada en la terminal. Para ver el avance, en la terminal del Codespace:

```bash
tail -f /tmp/qa-start.log
```

Termina con `==> Ready` y las direcciones de la página y de la bandeja de prueba.

### 2. Abrir la página (en la laptop)

1. Entra a **github.com/codespaces** con la misma cuenta y abre el Codespace.
2. Pestaña **Ports** → puerto **5173** (*QA Platform (web)*) → clic en el globo 🌐.
3. Puerto **8025** (*Mailpit*) para ver los correos del reporte diario.

También puedes abrir directo `https://<nombre-del-codespace>-5173.app.github.dev`. Los puertos
son privados: solo entra quien tenga la sesión de GitHub iniciada con tu cuenta. No hace falta
volverlos públicos.

Usuarios demo (clave `demo-1234-only`): `analista.ecommerce`, `analista.fintech`; portal de
staff en `#/staff` con `dev.demo` y `manager.demo`.

### 3. Encender, apagar y reiniciar

- Se apaga solo tras 30 minutos sin uso. Al encenderlo de nuevo (github.com/codespaces) la app
  vuelve a arrancar sola, con los mismos datos.
- Apagarlo a mano: github.com/codespaces → **⋯** → **Stop codespace**.
- Si algo falló al arrancar: `bash .devcontainer/start.sh` (se puede repetir sin duplicar datos).

### Problemas conocidos

- **La página no carga**: revisa `tail -50 /tmp/qa-start.log` y `docker compose ps`; los cinco
  servicios (`db`, `backend`, `scheduler`, `mailpit`, `frontend`) deben estar `Up`.
- **La laptop no abre `*.app.github.dev`**: algunas redes corporativas lo bloquean. Pruébalo antes
  de una presentación.
- **Codespace creado antes de esta configuración**: bórralo y crea uno nuevo, o corre
  `bash .devcontainer/start.sh`.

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

## Portal de staff (developers y managers)

Entra por `http://localhost:5173/#/staff` (enlace "Staff access" en el login de analistas). Es un
portal aparte, con sesiones separadas: un token de analista no sirve en staff y al revés. **Staff nunca
ve conversaciones de clientes**, solo la configuración de las campañas.

- **Developer:** ve el menú con todas las campañas, entra a cada una, y crea una nueva con un
  asistente de 3 pasos: (1) datos básicos, (2) subir la rúbrica de la empresa y analizarla (si falla:
  mensaje, pistas, reintentar o subir otro archivo), (3) revisar los criterios extraídos y enviar la
  solicitud. Queda **pendiente de aprobación**. Los borradores se guardan en el servidor y se pueden
  **borrar** mientras nunca hayan estado activos (borrador o con cambios pedidos).
- **Página de campaña:** menú lateral (Overview, Data import, Notifications, Contact topics, Rubric,
  Analysts). *Overview* muestra conteos (interacciones, pendientes de decisión, revisadas, analistas)
  y una lista de configuración: rúbrica, última importación, destinatarios del reporte, Slack y analistas.
- **Manager:** pestaña "Approvals": aprueba o pide cambios (con nota). **No puede aprobar su propia
  solicitud.** Al aprobar nace la rúbrica activa y se pueden crear cuentas de analistas.
- Usuarios demo: `dev.demo` y `manager.demo` (clave `DEMO_PASSWORD`). Hay una campaña "Healthcare Demo"
  ya pendiente de aprobación.
- Staff por línea de comandos: `python -m app.cli create-staff --username ... --role developer|manager`.
- Archivos de ejemplo para probar el asistente: `backend/data/rubrics/` (CSV, TXT).

**Qué significa "analizar la rúbrica":** la rúbrica se convierte en criterios estructurados (nombre,
descripción, peso, crítico) con una **cita textual** del archivo de la empresa, y se usa como
instrucciones en cada evaluación. **No se entrena ni ajusta ningún modelo.** CSV, XLSX y JSON se leen de
forma determinista; TXT/DOCX/PDF con criterios numerados como `1. Nombre (25%, critical): descripción`
también. Texto libre sin ese formato requiere un proveedor de IA real (`AI_PROVIDER=anthropic`, sin
probar); con el simulador se rechaza con un mensaje claro.

## Análisis de la IA en cada conversación

Cada conversación tiene dos pestañas: **Conversation** (con los fragmentos problemáticos resaltados) y
**AI analysis** (puntaje, el porqué, evidencia textual y la **cita de la rúbrica** de la empresa usada).
Las citas de la conversación se verifican en código: si el modelo cita algo que no está textualmente en
una línea, se descarta y no se resalta. El analista puede **aprobar**, **corregir** o **mantener en
revisión** (con nota obligatoria; el tiempo en espera no cuenta como revisión).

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
si hace falta y guarda: queda **aprobada** (sin cambios) o **corregida**.

**Pantalla de revisión (solo escritorio):** ocupa exactamente la ventana, sin scroll de página. Desde
1440 px la conversación y el análisis se ven lado a lado; en pantallas más chicas se cambian con
pestañas. La barra de decisión queda fija al pie del análisis y, al decidir, la cola pasa sola al
siguiente caso. Atajos: <kbd>J</kbd>/<kbd>K</kbd> siguiente/anterior, <kbd>Ctrl</kbd>+<kbd>Enter</kbd>
aprobar o guardar la corrección, <kbd>H</kbd> mantener en revisión (abre la nota), <kbd>/</kbd> filtrar
por agente y <kbd>?</kbd> ver la lista. Sin animaciones en esta pantalla: se usa decenas de veces por hora.

De ahí salen:

- **Concordancia IA–analista:** % de criterios donde ambos difieren 10 puntos o menos (umbral provisional).
  Es la misma cuenta en *Home* y en el correo diario (una sola función, `criterion_agreement`).
- **Tiempo de revisión** por interacción (tope de 30 min para ignorar pestañas olvidadas).
- **Ahorro estimado:** requiere una línea base que medirás tú cronometrando revisiones manuales:

```bash
docker compose exec backend python -m app.cli set-baseline --campaign demo-ecommerce --seconds 300
```

Sin esa línea base no se calcula ahorro (el 300 del ejemplo es solo un ejemplo).

**Sesión y borradores:** 5 minutos antes de que venza la sesión aparece un aviso con *Stay signed
in*. Si el analista estaba corrigiendo un caso y la sesión vence igual, sus cambios quedan como
borrador en esa pestaña y se recuperan al volver a entrar. La sesión se puede renovar mientras se
usa, pero nunca más de `MAX_SESSION_HOURS` (12 h) desde el login.

## Paleta

Todos los colores viven en `frontend/src/theme.css`, el único archivo que hay que tocar para
ajustar la marca:

| Color | Uso |
|---|---|
| `#9fe7f5` | fondos suaves, pasos completados, citas |
| `#419ebd` | acentos interactivos: pestaña activa, foco, barras |
| `#063f5c` | cabecera, botones principales y títulos |
| `#f7ad1a` | acento cálido único: puesto #1 del ranking, insignias y avisos |

Los colores de estado del puntaje (verde, ámbar, rojo) son semánticos y no vienen de la marca:
deben leerse bien como texto sobre blanco. Bordes suaves (8-16 px), sombras casi planas y
animaciones cortas con curvas `ease-out` (todas por debajo de 320 ms).

El logo no está incluido: guarda el archivo blanco de la marca como
`frontend/public/logo-horatio-white.svg` y aparecerá en la cabecera.

## Ingesta de interacciones (CSV)

Los chats y tickets entran desde un CSV exportado (por ejemplo, de Zendesk). Es la capa 1 de la
plataforma: lo importado lo analiza la IA en la siguiente corrida nocturna.

- **Portal de staff** → campaña activa → *Import interactions*: elegir el archivo, *Check file*
  (revisa todo y no guarda nada) y luego *Import*. Muestra filas listas, ya cargadas, con error
  (fila y motivo), agentes nuevos y cuántos datos personales se ocultaron. Solo developers.
- **Consola:** `python -m app.cli import-interactions --campaign demo-ecommerce --file
  ../data/imports/sample_interactions.csv [--dry-run]`.
- **Formato y ejemplos:** `data/imports/README.md` (columnas `external_id`, `channel`,
  `agent_name`, `agent_id`, `occurred_at`, `transcript`) y dos archivos sintéticos de prueba, uno
  con errores a propósito.

Reglas:

- **Anonimización antes de guardar:** correos, teléfonos, tarjetas (con verificación Luhn), SSN,
  PIN/CVV junto a la palabra y números largos se reemplazan por `[EMAIL]`, `[PHONE]`, `[CARD]`…
  El archivo original no se guarda. **No detecta nombres ni direcciones** (eso pide un modelo de
  reconocimiento de entidades).
- **Sin duplicados:** `external_id` es único por campaña; importar el mismo export dos veces no
  cambia nada. Dos importaciones simultáneas de una campaña se hacen una después de la otra.
- **Agentes:** se buscan por `agent_id` y, si no viene, por nombre completo sin distinguir
  mayúsculas; si no existen, se crean.
- **Filas malas no frenan el archivo:** se reportan y se saltan; el resto se guarda junto.
- **Trazabilidad:** cada importación queda en `import_batches` (quién, cuándo, archivo, conteos)
  y cada interacción sabe de qué importación vino.
- Límites: 5 MB, 5.000 filas y 50.000 caracteres por conversación.

## Seguridad e integridad (resumen)

- **Login:** 5 intentos fallidos por usuario (50 por IP) en 15 minutos y luego 429; máximo 4
  verificaciones de contraseña a la vez para que un ataque no agote la memoria.
- **Revisión:** la fila se bloquea al decidir; dos decisiones simultáneas no se pisan (la segunda
  recibe 409).
- **Tiempo de revisión:** solo cuenta tiempo activo (caso abierto, pestaña visible, sin inactividad),
  acotado por el servidor.
- **IA:** el tope de respuesta crece con la rúbrica, se detectan respuestas cortadas y las
  conversaciones largas se marcan como "análisis parcial". Las citas de menos de 8 caracteres
  ("ok", "Thanks") se descartan porque resaltarían media conversación.
- **Sesión:** renovable mientras se usa, con tope de 12 h desde el login; staff y analistas
  renuevan por rutas separadas.
- **Reporte por correo:** destinatarios solo de dominios permitidos (`REPORT_ALLOWED_DOMAINS`),
  quién y cuándo cambió la lista queda registrado, y *Send now* tiene un tope de 5 envíos por hora.
- **Mensajes:** todos los errores que llegan a la interfaz están en inglés, como el resto de la UI.
- **Ingesta:** los datos personales del cliente se ocultan antes de llegar a la BD y la respuesta
  de la API nunca incluye texto de las conversaciones (solo conteos y motivos por fila).

Detalle y respuestas para la entrevista en `docs/decisiones.md`.

## Tests y calidad

```bash
docker compose exec backend pytest        # corre sobre PostgreSQL real y aplica las migraciones
docker compose exec backend ruff check .
docker compose exec backend mypy app tests
```

## Estructura

```
.devcontainer/  GitHub Codespaces: arranque automático (setup.sh crea .env, start.sh levanta todo)
backend/   FastAPI + SQLAlchemy + Alembic (app/core, db, api, services, ai, ingest, reports, jobs)
frontend/  React + Vite + TypeScript (Vite reenvía /api al backend)
data/      archivos sintéticos de ejemplo para importar (data/imports)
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

## Evaluación nocturna

El servicio `scheduler` corre cada noche a `EVALUATION_TIME` (02:00 por defecto, hora de
`REPORT_TIMEZONE`) y la IA analiza todo lo pendiente de cada campaña activa, antes del reporte de
las 07:00. Así el reporte ya incluye lo de la noche.

- Trabaja por lotes (`AI_MAX_EVALS_PER_RUN`) hasta `NIGHTLY_EVAL_LIMIT` interacciones por campaña
  (control de costo). Lo que quede, sale la noche siguiente.
- Si el proveedor de IA falla, se detiene en vez de insistir; los casos quedan para la próxima
  corrida.
- Cada corrida queda en la tabla `job_runs` con su resumen. Corre una sola vez por día (índice
  único); si falla, reintenta hasta 3 veces.
- Para correrla ya, sin esperar a la noche: `python -m app.cli run-nightly`.

## Alertas a Slack

Los casos con alerta grave no esperan al reporte del día siguiente: el `scheduler` revisa cada
minuto y publica en el canal de Slack de la campaña **un solo mensaje** con los casos nuevos (si
son más de 10, resume el resto).

- Se configura en el portal de staff → campaña activa → *Slack alerts*: se pega un
  [Incoming Webhook](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
  de Slack (solo se aceptan URLs `https://hooks.slack.com/services/…`) y se prueba con
  *Send test message*.
- Solo se publican casos analizados después de conectar el webhook: conectar nunca inunda el canal
  con el historial.
- **Privacidad:** igual que el correo, sin texto de conversaciones ni datos del cliente (referencia,
  agente, puntaje y tipo de alerta). La URL del webhook es un secreto: la API nunca la devuelve
  (solo los últimos 4 caracteres) y no aparece en los logs.
- Si Slack falla, el error queda visible en el portal y se reintenta a los 15 minutos sin perder
  casos.

## Temas recurrentes

La IA clasifica cada interacción en un **motivo de contacto** de una lista cerrada por campaña
("Order status", "Returns and refunds", "Billing and payments"… y siempre "Other"). Una lista
cerrada se puede contar; etiquetas libres se fragmentan ("refund", "refund request", "money back").

- *Home* → *Recurring topics*: los motivos de los últimos 30 días con cantidad, porcentaje, puntaje
  promedio, alertas graves y la tendencia frente a los 30 días anteriores.
- La lista de Chats/Tickets se puede filtrar por motivo.
- Cada campaña puede tener su propia lista (portal de staff → *Contact topics*); la demo de fintech
  usa una lista propia. Los cambios aplican a los análisis nuevos.

## Reporte diario por correo

Cada campaña activa recibe a las `REPORT_SEND_TIME` (hora de `REPORT_TIMEZONE`, por defecto
07:00 America/Bogota) un correo con lo que pasó **el día anterior**:

- Interacciones, cobertura de la IA, puntaje promedio, alertas altas, revisiones del día,
  concordancia IA–analista y tamaño de la cola de revisión.
- **Needs attention**: hasta 5 casos, primero los de alerta alta y luego los de menor puntaje
  (id del ticket, canal, agente, tipos de alerta).
- Criterios que más fallan y agentes con promedio menor a 70 (mínimo 2 análisis).

**Privacidad:** el correo no lleva texto de las conversaciones ni datos del cliente, solo
agregados, nombres de agentes e ids. Los destinatarios van en `Bcc`.

Cómo se usa:

- **Portal de staff** → abre una campaña activa → tarjeta *Daily email report*: agregar o quitar
  destinatarios, vista previa de cualquier día ya cerrado, *Send now* e historial de envíos.
- **Destinatarios controlados:** solo se aceptan correos de los dominios en
  `REPORT_ALLOWED_DOMAINS` (p. ej. el dominio de la empresa; vacío = cualquiera) y la tarjeta
  muestra quién cambió la lista y cuándo. *Send now* admite 5 envíos por hora por campaña.
- **Consola:** `set-report-recipients`, `send-report [--date AAAA-MM-DD]` y `scheduler`.
- **Docker:** el servicio `scheduler` revisa cada minuto si ya es la hora y envía una sola vez por
  campaña y día (un índice único en la BD lo garantiza). Si el servidor de correo falla, reintenta
  hasta 3 veces y deja el error en el historial.
- **Desarrollo:** los correos van a **Mailpit** (`http://localhost:8025`), no salen a internet.
  Para enviar de verdad, llena `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS=true`, `SMTP_USERNAME` y
  `SMTP_PASSWORD` en el `.env` (nunca en el código).

## Siguientes pasos

**Ya hecho en el MVP:** ingesta por CSV con anonimización, cola de revisión priorizada, panel de
agentes (perfil y ranking), temas recurrentes, evaluación nocturna, alertas a Slack, reporte diario
por correo y los pendientes de la
revisión de seguridad (límite de login, bloqueo de decisiones simultáneas, tiempo activo, dominios
permitidos, sesión con aviso y borrador).

### Prioridad alta (antes de un piloto)

1. **Probar el proveedor real** con una API key (la API de Anthropic es de pago) y medir la
   concordancia contra puntajes de un analista humano sobre la misma muestra.
2. **Conector con Zendesk:** hoy se importa un CSV exportado a mano. El siguiente paso es un job
   que traiga los tickets y chats cerrados desde la API de Zendesk y los pase por el mismo
   `ingest()` (mismas reglas, anonimización y deduplicación). Requiere un token de Zendesk de la
   empresa y confirmar el formato real de sus exportaciones.
   Mejorar la anonimización con un modelo que detecte nombres y direcciones.
3. **Confirmar con Horatio** qué herramientas usa (Zendesk, Slack, correo corporativo), el volumen
   por campaña y la política de datos de los clientes de EE. UU. antes de conectar nada real.

### Prioridad media

4. **Fase 2:** SSO con el proveedor de identidad de la empresa y Row-Level Security en PostgreSQL.
5. **Costo:** tope diario en dinero por campaña, registro de tokens por evaluación y modo por lotes
   del proveedor para la corrida nocturna.
6. **Varias instancias:** mover el límite de intentos de login a Redis o al gateway (hoy vive en
   memoria de un proceso) y completar la bitácora de auditoría.
7. **Zona horaria por campaña** para el reporte y la evaluación nocturna (hoy es global).

### Prioridad baja

8. **Fase 3 — apartado de analistas:** muestra los analistas de la empresa, sus campañas asignadas,
   % de producción, contacto y opciones (editar, eliminar, asignar campaña). Al crear una campaña,
   el sector de analistas se divide en dos: a la izquierda los asignados y a la derecha los
   disponibles.
   - Hoy el portal de staff ya crea analistas dentro de una campaña; esta fase lo vuelve una vista
     global (un analista en varias campañas pide cambiar el modelo "una campaña por usuario").
   - **% de producción** hay que definirlo antes de construirlo (p. ej. casos revisados frente a
     asignados en el periodo) para que no se lea como una métrica de desempeño sin acordarla.
   - **Contacto:** solo el correo corporativo; nada de teléfono ni datos personales.
   - Eliminar debería ser desactivar, para no perder el historial de revisiones.
