# Bloque 4 — Créditos de tienda

Estado: **especificación cerrada, lista para implementar.**
Prioridad del dueño: es lo primero que hay que construir. Tiene cajas en su casa
(unas entregadas por Luis, otras recogidas por él) y necesita **saber qué tiene**
antes de pensar en reclamar nada.

## Qué es un crédito

Mercancía que sale de la tienda porque **caducó** o **salió del planograma**.
GLCD es responsable de esa mercancía. La tienda la prepara y entrega un
**recibo de crédito** que respalda lo que se está devolviendo.

Hoy esas cajas están en el domicilio del dueño, sin registro: no se sabe cuántas
son, de qué tienda, ni qué se puede reclamar.

## Las dos etapas (en este orden)

**Etapa A — regularizar lo que ya está en casa (entra primero).**
Carga manual y rápida desde el panel de administrador: cuántas cajas, de qué
tienda, qué trae, con foto del recibo si lo tiene. Sirve para inventariar todo
lo acumulado en una tarde.

**Etapa B — registrar desde la tienda (entra en el mismo bloque, después de A).**
El merchandiser, antes de llevarse las cajas al storage, registra el crédito
desde el teléfono: tienda, número de recibo, cajas y foto del papel.

## Modelo de datos

Tabla `creditos`:

| Columna | Tipo | Nota |
|---|---|---|
| `id` | entero autoincremental | sumar a `_TABLAS_CON_ID` |
| `fecha` | texto ISO | día del crédito (puede ser pasado: carga histórica) |
| `tienda` | texto | nombre o número de tienda |
| `numero_recibo` | texto, opcional | el que imprime la tienda |
| `motivo` | texto | `vencido`, `planograma`, `otro` |
| `cajas` | entero | cuántas cajas |
| `descripcion` | texto, opcional | qué producto trae (texto libre) |
| `monto` | real, opcional | **si el recibo trae monto**; si no, queda vacío |
| `estado` | texto | `en_casa`, `entregado_glcd`, `acreditado` |
| `usuario_id` | entero | quién lo registró |
| `momento` | texto ISO | cuándo se cargó en el sistema |
| `notas` | texto, opcional | observaciones |

Tabla `fotos_credito` (mismo patrón que `recibos_visita`):

| Columna | Tipo |
|---|---|
| `id` | entero autoincremental (sumar a `_TABLAS_CON_ID`) |
| `credito_id` | entero, `ON DELETE CASCADE` |
| `imagen` | binario (`BYTEA` / `BLOB`) |
| `tipo_mime` | texto |
| `orden` | entero |
| `momento` | texto ISO |

Reglas:
- El monto es **opcional a propósito**: hay recibos que solo dicen cajas y
  producto. El sistema no puede obligar a un dato que el papel no tiene.
- `cajas` mayor que cero siempre.
- Los listados **no** traen los bytes de las fotos; hay una función aparte
  (`obtener_imagen_credito`), igual que en los comprobantes de entrega.
- Borrar un crédito borra sus fotos.

## Pantalla del administrador — "Créditos"

Debe permitir el inventario rápido, que es lo urgente:

1. **Carga rápida**: un formulario corto (fecha, tienda, cajas, descripción,
   motivo, foto opcional) y botón **"Agregar crédito"**. Después de guardar,
   el formulario se limpia y el cursor vuelve a fecha/tienda, para poder cargar
   veinte cajas seguidas sin pelear con la pantalla.
2. **Resumen arriba**: total de cajas por estado (`en_casa`, `entregado_glcd`,
   `acreditado`) y total en dólares **solo si hay montos cargados**.
3. **Lista** con filtros por estado, tienda y rango de fechas; cada fila muestra
   fecha, tienda, cajas, motivo y un botón para ver la foto.
4. **Cambiar estado** de un crédito (de `en_casa` a `entregado_glcd`, etc.).
5. **Descargar PDF/CSV** del período filtrado, con el detalle y los totales,
   para reclamar a GLCD.

## Pantalla del merchandiser — registrar en la tienda (etapa B)

- Sección "Crédito de tienda", ubicada **antes** de la carga al storage.
- Botón **"Registrar crédito"**: tienda (precargada si tiene ruta del día),
  número de recibo, motivo, cajas, descripción y fotos con `capturar_foto`
  (cámara nativa, se cierra sola).
- Después de guardar, muestra "Crédito registrado: N cajas en [tienda]" y deja
  seguir agregando.
- Lista de los créditos que registró hoy.

## Reportes

PDF de créditos por período:
- Encabezado con rango de fechas y totales por estado.
- Tabla: fecha, tienda, recibo, motivo, cajas, monto (si hay).
- Cada crédito con su foto debajo, numerada.
- Si una foto no se puede leer: "foto no disponible" y el PDF sigue.
- Al pie: total de cajas y total en dinero (si aplica).

## Pruebas obligatorias

1. Crear un crédito mínimo (fecha, tienda, cajas) funciona.
2. Monto vacío no rompe el listado ni el PDF.
3. Varias fotos por crédito se guardan y se leen en orden.
4. Los listados no traen bytes de imágenes.
5. Borrar un crédito borra sus fotos.
6. Totales por estado correctos (suma de cajas, no de filas).
7. PDF de un período con y sin fotos se genera.
8. Todo corre en SQLite y en Postgres (esquema temporal).
9. Las 153 pruebas actuales siguen pasando.

## Fuera de alcance de este bloque

- Conciliación automática contra el sistema de GLCD.
- Cálculo de pago de créditos al merchandiser.
- Lectura automática del texto del recibo (OCR).
