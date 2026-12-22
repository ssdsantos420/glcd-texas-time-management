# Bloque 8 — Planograma, órdenes y su envío por WhatsApp

Estado: **especificación de etapa 1.** Entra después del bloque 7 (expediente).
Decisión del dueño: *"quiero que la app genere la orden para WhatsApp y que
también la añada al reporte"*. No hay envío automático desde la app: se exporta
texto y, si se quiere, un enlace que abre WhatsApp con el mensaje cargado.

## Qué resuelve

Hoy el pedido se cierra por teléfono con el Sr. Luis y queda solo en el chat.
Este bloque permite:

1. Cargar el **planograma** (productos autorizados y su espacio).
2. **Auditar** la tienda contra el planograma durante la visita.
3. **Armar la orden** desde la app (a mano o sugerida por los faltantes).
4. **Exportarla para WhatsApp** y verla **dentro del reporte del día**.

## Modelo de datos

**`planogramas`**
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `nombre` | texto (p. ej. "CVS Texas 2026") |
| `vigente_desde` | texto ISO |
| `activo` | entero 0/1 |
| `notas` | texto opcional |

**`planograma_productos`**
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `planograma_id` | entero |
| `producto_id` | entero |
| `orden` | entero |
| `facings` | entero opcional (cuántos espacios le toca) |
| `ubicacion` | texto opcional (estante, powerwing, has)


**`locales`** — ficha maestra de tienda (hoy no existe; las tiendas viven
dentro de cada ruta):
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `numero` | texto (p. ej. "8385") |
| `nombre` | texto |
| `ciudad` | texto |
| `direccion` | texto opcional |
| `planograma_id` | entero opcional — **si es nulo, aplica el planograma activo global** |
| `activo` | entero 0/1 |

Se crea sola la primera vez que se visita esa tienda (desde el número que ya
trae la ruta). La de la ruta queda enlazada por número.

**`auditoria_planograma`** — por visita y producto del planograma:
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `visita_id` | entero CASCADE |
| `producto_id` | entero |
| `estado` | `presente` / `ausente` / `hueco` |
| `huecos` | entero opcional |
| `nota` | texto opcional |
| `momento` | texto ISO |

**`ordenes`**
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `fecha` | texto ISO |
| `local_id` | entero (o el id de tienda de la ruta si no se resolvió) |
| `visita_id` | entero opcional |
| `usuario_id` | entero |
| `estado` | `borrador` / `enviada` / `confirmada` / `entregada` / `cancelada` |
| `notas` | texto opcional |
| `creada` | texto ISO |
| `enviada_en` | texto ISO opcional |

**`orden_lineas`**
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental |
| `orden_id` | entero CASCADE |
| `producto_id` | entero |
| `cantidad` | entero |
| `nota` | texto opcional |

Todas a `_TABLAS_CON_ID`, a `_ESQUEMA_POSTGRES` y a la auto-migración.

## Carga del planograma

- En el panel del admin: **Planogramas**. Crear uno con nombre y vigencia.
- Agregar productos desde el catálogo del bloque 7 (buscador sin acentos).
- Por producto: `facings` opcional y `ubicacion` opcional.
- Asignar un planograma a una tienda o dejar el global activo.
- Alternativa: carga masiva pegando una lista (un producto por línea) con
  cantidad de facings opcional (`NOMBRE, 4`).
- No hay OCR del planograma en esta etapa.

## Auditoría en la visita

- Sección **Planograma** dentro de la visita: lista los productos del
  planograma aplicable.
- Por producto: **Presente** / **Ausente** / **Hueco** (con número de huecos).
- Un botón **"Marcar todo presente"** y otro **"Marcar todo ausente"** para no
  hacer una auditoría de 50 clics.
- Guarda `auditoria_planograma`; se puede repetir la auditoría en cada visita.

## Armar la orden

- Botón **"Nueva orden"** en la visita (o en la ficha de la tienda si la tiene):
  - Propone líneas a partir de:
    - productos **ausentes** del planograma → cantidad sugerida 1 (o una
      `cantidad_sugerida` que se configure en el planograma);
    - productos con **huecos** → una unidad por hueco;
    - productos marcados como **pedido** en la visita (bloque 7).
  - El usuario agrega, quita o cambia cantidades.
  - Guarda la orden en `borrador`.
- Estado editable: borrador → enviada → confirmada → entregada → cancelada.
- Validaciones: al menos una línea, cantidades > 0, producto del catálogo.

## Texto para WhatsApp

Formato (sin emojis, línea por producto, cantidades al inicio):

```
ORDEN #7422 - Element, San Marcos
Fecha: 16/12/2026
Pedido por: Santiago

- 6 x Te Tadin (cada sabor)
- 3 x Sleep Shots
- 10 x Vitamin C Shots

Total: N unidades
Notas: ...
```

- Botón **Copiar** (clipboard) y **Abrir WhatsApp** con `wa.me/<numero>?text=`
  precargado. El número se configura en los ajustes del admin (formato
  internacional, sin "+"). Si no está configurado, el botón no aparece.
- También descargar `.txt`.
- Al copiar o abrir WhatsApp, el usuario marca la orden como **enviada**
  (la app no lo puede detectar).

## En el reporte

- El reporte del día (`generar_reporte_dia`, `generar_reporte_periodo` y el
  texto de WhatsApp del bloque 7) agrega una sección **ÓRDENES** con una línea
  por orden: tienda, fecha, productos y cantidades, total, estado.
- Si una orden está en `borrador`, se marca **"pendiente de enviar"**.
- El PDF de la orden (opcional): hoja con el mismo texto.

## Pruebas obligatorias

1. Planograma global aplica a una tienda sin planograma propio; el propio
   manda.
2. Buscar producto sin acentos y por parcial.
3. Auditoría: presente/ausente/hueco se guarda y se lee.
4. "Marcar todo presente" no duplica filas al repetir.
5. Orden sugerida trae ausentes y huecos con la cantidad correcta.
6. Orden sin líneas se rechaza; cantidad 0 se rechaza.
7. El texto de WhatsApp contiene cada línea y el total.
8. La orden aparece en el reporte del día con su estado.
9. El enlace `wa.me` se arma con el número configurado.
10. SQLite y Postgres; no se rompen las pruebas existentes.

## Fuera de alcance

- Envío automático de WhatsApp (API oficial), OCR del planograma, precios,
  control de inventario, aprobación de órdenes por GLCD.

## Acceso para vendedores independientes (agregado por el dueño)

Objetivo: *"darle acceso aparte a vendedores independientes y poder generar
pedidos desde la app para otros locales que no sean CVS"*.

- **Rol nuevo** `vendedor` (además de Admin y Merchandiser). Ve **solo lo
  suyo**: sus locales, sus órdenes y su reporte. No ve rutas CVS, millas,
  créditos ni datos de otros.
- `locales` suma dos columnas: `tipo` (`cvs` / `independiente`) y
  `vendedor_id` (usuario dueño, solo para independientes; nulo en CVS).
- Un vendedor solo puede crear o ver órdenes de sus locales. Admin ve y edita
  todo; puede reasignar un local a otro vendedor.
- El planograma aplica solo a CVS. Para locales independientes, la orden se
  arma libre desde el catálogo (sin auditoría de planograma obligatoria).
- El reporte del vendedor independiente se genera igual (sus locales y sus
  órdenes), sin secciones de millas ni recorrido.
- Pruebas: un vendedor no puede listar locales ni órdenes de otro; admin sí.

