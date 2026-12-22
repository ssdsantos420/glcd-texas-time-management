# Bloque 3.1 — Distancias reales para el pago

Estado: **especificación cerrada, entra después del bloque 4 (créditos).**
Motivo del dueño, textual: *"basándonos en ese reporte es que me ganaré el pago;
el sentido de todo esto de principio es garantizarnos un buen sueldo"*.

## El problema

El bloque 3 mide la distancia **en línea recta** entre puntos consecutivos y la
multiplica por 1.30 para estimar el manejo. Medido contra la distancia real por
calle (OSRM), eso falla de forma desigual:

| Tramo | Línea recta | Por calle | Factor real |
|---|---|---|---|
| Houston → Dallas | 224.8 mi | 238.5 mi | 1.06 |
| Tramo urbano corto | 3.20 mi | 4.31 mi | 1.35 |

Con un factor fijo de 1.30:
- En **carretera** se sobreestima (y eso es indefendible frente a GLCD).
- En **ciudad** se queda corto (y eso es dinero del dueño que no se cobra).

Un número que sirve como prueba de pago tiene que ser medible y estable, no una
aproximación con factor inventado.

## Decisión de diseño

**Medir por calle, tramo por tramo, con OSRM, y congelar el resultado en la base.**

OSRM público (`router.project-osrm.org`) devuelve la distancia real de manejo:
- Sin clave ni registro.
- Probado: respuesta en menos de 1 segundo por tramo.
- Devuelve distancia y duración del viaje.

## Modelo de datos (ampliación)

Columnas nuevas en `llegadas`:

| Columna | Tipo | Nota |
|---|---|---|
| `millas_ruta` | real, opcional | distancia real por calle del tramo |
| `minutos_ruta` | real, opcional | duración que informa el servicio |
| `calculado_en` | texto ISO, opcional | cuándo se pidió el cálculo |
| `metodo` | texto | `calle`, `recto_x1.3`, `sin_calcular` |

Tabla nueva `ajustes_millas` (corrección declarada por el dueño), una fila por
usuario y día:

| Columna | Tipo | Nota |
|---|---|---|
| `id` | entero autoincremental | sumar a `_TABLAS_CON_ID` |
| `fecha` | texto ISO | |
| `usuario_id` | entero | |
| `millas_odometro` | real | lo que marcó el vehículo |
| `nota` | texto, opcional | por qué se corrige |
| `momento` | texto ISO | cuándo se cargó |

## Reglas de cálculo

1. **Al registrar una llegada**, calcular la distancia real desde el punto
   anterior (clock in o llegada previa) con OSRM y **guardarla** en la fila.
2. **Nunca recalcular** un tramo ya calculado. El número queda fijo: es prueba.
   Si se vuelve a pedir el cálculo explícitamente, se actualiza `calculado_en`.
3. **Si OSRM no responde**: se usa línea recta × 1.30, se marca
   `metodo = recto_x1.3` y el reporte lo dice con todas las letras.
4. **El odómetro manda.** Si hay fila en `ajustes_millas` para ese día, el
   reporte usa ese valor como cifra oficial y muestra el calculado al lado.
5. **Sin clock out**: se calcula hasta la última llegada y se avisa, como hoy.

## Qué debe mostrar el reporte

Tres cifras, en este orden y con etiqueta clara:

1. **Millas declaradas (odómetro)** — solo si existen. Es la cifra oficial.
2. **Millas calculadas por calle** — suma de tramos con `metodo = calle`.
3. **Tramos estimados** — cuántos tramos quedaron sin medición real, y cuántas
   millas aportan.

Y una nota al pie, siempre: *"Las millas calculadas provienen de la ruta de
calle entre los puntos registrados. No reemplazan al odómetro del vehículo."*

## Pantalla

En la vista del merchandiser, dentro del bloque de millas del día:
- Botón **"Calcular distancia del día"** para los tramos que quedaron sin medir
  (por ejemplo, si OSRM estaba caído).
- Campo **"Millas del odómetro (opcional)"** + nota, con botón guardar. Visible
  para el merchandiser y también editable por el administrador.

## Pruebas obligatorias

1. Un tramo conocido (Houston–Dallas) da entre 230 y 245 millas por calle.
2. Si el servicio falla (simulado), el tramo se guarda con `recto_x1.3` y el
   reporte lo informa; no lanza excepción.
3. Un tramo ya calculado **no se recalcula** al reabrir el reporte.
4. Un ajuste de odómetro reemplaza la cifra oficial en el PDF.
5. Sin ajuste, la cifra oficial es la calculada.
6. Los totales por estado del día siguen cuadrando con la suma de tramos.
7. Todo corre en SQLite y en Postgres.
8. No se rompen las pruebas existentes.

## Riesgos que hay que asumir explícitamente

- **OSRM público no tiene garantía de servicio.** Puede estar caído o limitar
  el uso. Por eso se congela el número y hay respaldo con línea recta.
- Si el servicio cambia de comportamiento, los tramos **ya calculados no
  cambian** (eso es deliberado: el pago no se mueve bajo los pies).
- El cálculo depende de que los puntos estén bien tomados: si el GPS del
  teléfono falla al llegar a una tienda, ese tramo mide mal. El reporte marca
  los tramos con precisión peor a 500 metros.
