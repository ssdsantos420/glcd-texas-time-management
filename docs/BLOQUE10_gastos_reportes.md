# Bloque 10 — Gastos por ruta y reportes de días sin ruta

Estado: **especificación cerrada; implementación después del bloque 7.**

## Pedido del dueño
1. Una sección de **gastos en cada ruta/día** (gasolina, peajes, comida,
   estacionamiento, hotel…).
2. **Generar reportes de días sin ruta** con el mismo formato de siempre:
   el dueño viajó unos días y necesita reportar esos días pasados aunque no
   tuvieran tiendas.

## Modelo de datos

**`gastos`**
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `fecha` | texto ISO |
| `usuario_id` | entero |
| `concepto` | texto (`gasolina`, `peaje`, `comida`, `estacionamiento`, `hotel`, `materiales`, `miscelaneos`, `otro`) |
| `descripcion` | texto opcional |
| `monto` | real |
| `nota` | texto opcional |
| `foto` | opcional: id de imagen en una tabla `gastos_fotos` (mismo patrón que comprobantes, con CASCADE) |
| `momento` | texto ISO |

**`eventos_dia`** (para los días sin ruta: qué se hizo ese día)
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `fecha` | texto ISO |
| `usuario_id` | entero |
| `titulo` | texto |
| `texto` | texto |
| `momento` | texto ISO |

Ambas a `_TABLAS_CON_ID`, esquema Postgres y auto-migración.

## Reglas
- Los gastos pertenecen a un día (no a una visita): se pueden cargar aunque
  no haya ruta.
- El merchandiser carga sus gastos del día; el admin puede cargar los propios
  y los de un viaje.
- Monto siempre > 0; si no hay monto (perdido el recibo), se puede cargar
  "pendiente de confirmar" con monto vacío y el reporte lo marca.
- Foto del recibo del gasto opcional, comprimida, dentro de la base.

## Reporte sin ruta (el pedido central)
- El reporte del día ya no requiere ruta: muestra jornada (si hay marcajes),
  millas (si hay puntos), **gastos** (tabla con total), **eventos del día** y
  visitas (si las hubo).
- Si el día no tiene nada más que gastos y eventos, el reporte sale igual,
  con encabezado, sección de gastos, total y el pie de página de siempre.
- En el panel del admin: selector de fecha para reportar un día pasado
  (hoy por defecto).
- El formato es el mismo de siempre (marca, tarjetas, tablas, pie "Página X
  de Y").

## Reporte en texto (WhatsApp)
- La sección GASTOS entra también en el texto generado, con una línea por
  gasto y el total del día.

## Pruebas obligatorias
1. Crear gastos en un día sin ruta y generar el PDF: no rompe, trae gastos y
   total.
2. Gasto sin monto se marca "pendiente de confirmar".
3. Gasto con foto guarda y muestra la foto.
4. Eventos del día aparecen en el reporte.
5. Los gastos de un usuario no aparecen en el reporte de otro.
6. SQLite y Postgres; no se rompen las pruebas existentes.
