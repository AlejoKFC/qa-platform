# Archivos de ejemplo para importar interacciones

Datos **100 % sintéticos**: nombres de clientes, correos (`@example.com`), teléfonos (`555`) y la
tarjeta de prueba `4111 1111 1111 1111` son inventados o de prueba. Sirven para ver la
anonimización en acción.

| Archivo | Para qué |
|---|---|
| `sample_interactions.csv` | 6 casos válidos de la campaña `demo-ecommerce` (un agente nuevo, uno escrito en minúsculas, un canal `email` y una fecha sin zona horaria) |
| `sample_interactions_with_errors.csv` | 1 caso válido y 5 con errores típicos (canal no habilitado, fecha inválida, agente vacío, id repetido, sin líneas del agente) |

## Formato

Una fila por conversación, codificado en UTF-8 (en Excel: *CSV UTF-8*).

| Columna | Obligatoria | Detalle |
|---|---|---|
| `external_id` | Sí | Id del ticket o chat en el sistema de origen (p. ej. Zendesk). Evita cargar un caso dos veces. |
| `channel` | Sí | `chat` o `ticket` (`email` se toma como `ticket`). Debe estar habilitado en la campaña. |
| `agent_name` | Sí | Nombre completo del agente. Se busca sin distinguir mayúsculas; si no existe, se crea. |
| `agent_id` | No | Id del agente en el sistema de origen. Si viene, manda sobre el nombre. |
| `occurred_at` | Sí | Fecha ISO 8601, p. ej. `2026-12-03T14:05:00-05:00`. Sin zona horaria se toma `REPORT_TIMEZONE`. |
| `transcript` | Sí | La conversación, una intervención por línea: `Agent: …` / `Customer: …`. Máx. 50.000 caracteres. |

Límites: 5 MB y 5.000 filas por archivo.
