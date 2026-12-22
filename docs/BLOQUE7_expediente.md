# Bloque 7 — Expediente de tienda y reporte automático

Estado: **especificación de etapa 1.** Prioridad del dueño: que la app produzca
sola el reporte que hoy se arma a mano con chats y notas de voz.

Origen: visión del dueño (21-dic-2026). La app ya guarda visitas, POD
fotografiado, incidencias, créditos, sucesos y millas. Este bloque agrega lo que
falta para que el reporte salga de los datos y no de un chat.

## Qué contiene el "expediente" de cada tienda

1. **Datos de la visita**: tienda, hora, tipo (ya existe).
2. **Checklist**: tareas del día por tienda.
3. **Productos**: líneas con producto, cantidad y estado.
4. **Pedidos**: líneas con producto y cantidad.
5. **Acuerdos y programas**: pruebas, programas aprobados por CVS.
6. **Incidencias tipificadas** (además de las actuales con SKU y foto).
7. **POD**: foto (ya existe) **+ número de factura, monto total, unidades y fecha**.
8. **Créditos**: por producto y cantidad (hoy son cajas + texto libre).
9. **Sucesos** (ya existe).

## Modelo de datos

**`productos`** — catálogo GLCD / CVS:
- `id`, `nombre` (canónico), `upc` (opcional), `activo`, `alias` (texto de
  búsqueda), `creado` (ISO).
- Semilla: los productos que aparecen en los POD cargados. La app **aprende**
  de lo que se escribe; un producto no encontrado se guarda aparte hasta que el
  dueño lo confirme.
- Búsqueda tolerante: sin acentos, mayúsculas/minúsculas, sin tildes, permite
  coincidencias parciales. "Camphor" encuentra "ARY CAMPHOR OINTMT".

**`visita_productos`** — una fila por producto y visita:
- `id`, `visita_id` (CASCADE), `producto_id` (opcional), `texto_original`,
  `cantidad`, `estado` (trabajado / pedido / credito / planograma),
  `momento`.
- `producto_id` nulo = el texto no se reconoció (se muestra marcado).

**`visita_acuerdos`**:
- `id`, `visita_id` (CASCADE), `tipo` (prueba / programa / acuerdo), `texto`,
  `producto_id` (opcional), `cantidad`, `momento`.

**`visita_tareas`** (checklist):
- `id`, `visita_id` (CASCADE), `nombre`, `hecha` (0/1), `orden`.
- Tareas sugeridas que pueden venir de la ruta: check-in, POD, merch,
  imprimir check-in, caja UPS, display Arymar, orden telefónica con el Sr. Luis.

**`incidencias`** — columna nueva `categoria`:
`powerwing_ocupado`, `gerente_no_disponible`, `cambio_gerencia`,
`bloqueo_temporal`, `tienda_cancelada`, `faltante_pod`, `otro`.
Compatibilidad: las incidencias viejas quedan en `otro`.

**`pods`** — datos de la factura/POD:
- `id`, `visita_id` (CASCADE), `numero_factura`, `monto`, `unidades`,
  `fecha_factura`, `fecha_recibida`, `paginas` (cuántas se subieron),
  `momento`.
- La foto del POD sigue en `recibos_visita`.

## Validación contra catálogo (lo que pide la visión)

Al escribir o dictar productos en la visita:
- Se compara con `productos` (sin acentos, sin mayúsculas, parcial).
- Si coincide: se guarda con `producto_id`.
- Si no coincide: se guarda con `producto_id` nulo y se marca **"Producto no
  reconocido"** en la pantalla y en el reporte.
- No se debe inventar una corrección silenciosa: se sugiere, no se reemplaza
  sin confirmación. (Es la lección de "Mutton" → "TAL".)

## Reporte automático del día

Botón **"Generar reporte del día"** en el panel del administrador:
- Arma el texto para WhatsApp con el formato del Día 2:
  1. Encabezado (fecha, ruta, tiendas visitadas).
  2. POD cargados con factura, monto y unidades, y total.
  3. Detalle por tienda en orden de visita: checklist, productos (trabajado /
     pedido / crédito), acuerdos, incidencias.
  4. Créditos.
  5. Órdenes, acuerdos y programas.
  6. Incidencias operativas.
  7. **Pendientes** (ver abajo).
- Se puede copiar con un botón y descargar como `.txt`.
- Las tiendas sin POD y las canceladas aparecen explícitamente; no se omite
  nada por faltar datos.
- El texto **no inventa**: si falta un dato, escribe "pendiente de confirmar".

## Correcciones de transcripción (mecanismo)

- Al capturar un producto que no está en catálogo, se guarda el texto original.
- En el panel del admin hay una lista de **productos no reconocidos** para
  mapearlos a un producto real o a "es producto nuevo". Cada mapeo queda como
  alias para el futuro.
- No se aplica ninguna corrección automática al reporte sin ese mapeo.

## Pendientes automáticos (semilla de la bandeja)

El reporte incluye una lista de pendientes generada por reglas simples:
- Tienda visitada sin POD y no marcada como "solo venta" → "confirmar si hubo
  entrega".
- Visita sin check out → "jornada abierta".
- Incidencia `powerwing_ocupado` → "reportar al Sr. Luis".
- Incidencia `gerente_no_disponible` → "revisita".
- Crédito en `en_casa` → "llevar crédito en la próxima visita".
- POD con páginas < factura (si se conoce) → "reclamar página faltante".
- Producto no reconocido → "confirmar producto".

## Fuera de esta etapa

- OCR de facturas y POD para auditoría automática (faltantes/sobrantes). Es el
  frente más difícil por la calidad de las fotos; va aparte.
- Offline real (cola local, PWA con sincronización).
- Micrófono dentro de la app.
- Bandeja de seguimiento con estados y responsable.
- Catálogo cargado desde un archivo del dueño.

## Pruebas obligatorias

1. Crear producto y buscar sin acentos ni mayúsculas.
2. Producto no reconocido se guarda con `producto_id` nulo y aparece marcado.
3. Un alias del catálogo hace que la próxima vez sí se reconozca.
4. Mapear un no reconocido lo convierte en alias.
5. Reporte del día incluye todas las tiendas visitadas y las canceladas.
6. Tienda sin POD aparece con "sin POD".
7. Los totales del reporte cuadran con los POD cargados.
8. Pendientes se generan por regla y no duplican.
9. Generar reporte no modifica datos.
10. Todo en SQLite y en Postgres, y no se rompen las 238 pruebas.
