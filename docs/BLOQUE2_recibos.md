# Bloque 2 — Comprobante de recepción fotografiado en cada visita

Estado: **especificación cerrada, lista para implementar.**
Decisión del dueño: la base de datos tiene que guardar las fotos. Las fotos
viven dentro de la base, no en el disco ni en un servicio externo.

## Qué resuelve

El check in hoy guarda hora y coordenadas. Eso no prueba que la tienda haya
recibido la mercancía. Este bloque agrega el **comprobante de entrega** (el papel
que firma o imprime la tienda al dar entrada a la mercancía) y lo pega
automáticamente en los reportes.

Consecuencia para el pago: una visita cuenta como **confirmada** solo si tiene al
menos un comprobante. Se paga por visita confirmada, no por visita marcada.

## Alcance

Entra:
- Foto del comprobante desde la cámara del teléfono al hacer check in.
- Varias fotos por visita.
- Compresión automática antes de guardar.
- **Guardado dentro de la base de datos.**
- El PDF diario las incluye solo, con tienda, hora y etiqueta de estado.

No entra (bloques siguientes):
- Lectura automática del texto del comprobante (OCR).
- Pagos.
- Unificar las fotos de incidencias que hoy viven en `media/`.

## Modelo de datos

Tabla nueva `recibos_visita`:

| Columna | Tipo | Nota |
|---|---|---|
| `id` | entero autoincremental | sumar a `_TABLAS_CON_ID` |
| `visita_id` | entero | referencia a la visita |
| `imagen` | binario | `BYTEA` en Postgres, `BLOB` en SQLite |
| `tipo_mime` | texto | normalmente `image/jpeg` |
| `orden` | entero | 1, 2, 3… para respetar el orden de las hojas |
| `momento` | texto ISO | cuándo se subió |

Reglas:
- 0..n comprobantes por visita.
- Borrar una visita borra sus comprobantes.
- Ninguna función existente puede romperse si la tabla está vacía: las visitas
  viejas quedan "sin comprobante" y así deben mostrarse.
- **No** se devuelve la imagen en los listados: sólo `id`, `orden` y `momento`.
  Una función aparte (`obtener_imagen_recibo(id)`) trae los bytes cuando hace
  falta. Traer 8 fotos de 100 KB en un listado arruina la pantalla en el celular.

## Por qué dentro de la base

- El disco de Streamlit Cloud se borra en cada redespliegue.
- Supabase Storage agrega otra credencial y otro servicio que puede fallar.
- Con recibos de ~100 KB, los 500 MB gratuitos alcanzan para años.
- El respaldo de la base incluye las fotos: una sola cosa que respaldar.

## Compresión

- Ancho máximo 1000 px, JPEG calidad 75. Objetivo 60–120 KB por hoja.
- Legible para leer el comprobante en pantalla y para imprimir en el PDF.
- Sin compresión, un mes de reportes supera los 50 MB.
- Si llega un HEIC de iPhone, convertir a JPEG.

## Captura en la interfaz

- Reutilizar el helper `capturar_foto(etiqueta, clave)` de `app.py`, que por
  defecto abre la cámara nativa y la cierra sola.
- **No** usar `st.camera_input` como camino principal: deja el lente encendido
  mientras el widget está visible.
- Permitir varios comprobantes antes de guardar.
- El check in **no se bloquea** sin comprobante (a veces la tienda no da papel),
  pero la visita queda marcada como **sin comprobante**.
- Mostrar miniatura y permitir agregar otra o quitar.

## Reportes

En `generar_reporte_dia` y `generar_reporte_periodo`:
- Debajo de cada visita, la foto a ancho de media página.
- Título: nombre y número de tienda, hora del check in.
- Etiqueta **CONFIRMADA** (verde) o **SIN COMPROBANTE** (gris).
- Resumen final: visitas totales, confirmadas, sin comprobante.
- Si un comprobante no se puede leer, el PDF no falla: imprime
  "comprobante no disponible".

## Pruebas obligatorias

1. Comprimir una imagen grande devuelve un JPEG de ancho ≤ 1000 px.
2. Guardar y recuperar un comprobante desde la base devuelve los mismos bytes.
3. Una visita con dos comprobantes los devuelve en orden.
4. Una visita sin comprobantes no rompe el reporte.
5. El PDF de un día con comprobantes se genera y pesa más que sin ellos.
6. El PDF con un comprobante ilegible se genera igual.
7. Las 116 pruebas actuales siguen pasando.
8. Las pruebas nuevas corren también contra Postgres (esquema temporal).

## Riesgos conocidos

- Las fotos **de incidencias** siguen en `media/` y en Cloud se siguen borrando.
  Queda anotado como deuda; este bloque no las toca para no mezclar dos cambios.
- Una base con muchas fotos tarda más en respaldarse: el respaldo debe poder
  excluir imágenes si hiciera falta.
