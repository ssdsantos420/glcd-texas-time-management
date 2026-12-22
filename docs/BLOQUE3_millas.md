# Bloque 3 — Llegadas a tienda y millas por día

Estado: **especificación cerrada, lista para implementar** (después del bloque 2).
Idea del dueño, textual: *"cuando se llegue a la siguiente tienda, antes de
empezar a llenar el reporte, haya un botón que diga que ya estoy en la tienda y
calcule automáticamente entre la primera visita y la siguiente"*.

## Por qué este diseño y no un rastreador continuo

Un navegador deja de enviar ubicación cuando la pantalla se apaga o se cierra la
pestaña. Un ping automático cada 2 minutos daría un rastro incompleto y la
sensación de que la app "no graba". El botón de llegada, en cambio:

- Es una acción deliberada: el punto lo confirma la persona.
- No consume batería ni depende de tener la pantalla encendida.
- Deja un registro legible para el pago: "llegué a esta tienda a esta hora".
- Es más fácil de defender ante un reclamo que una línea dibujada por pings.

## Modelo de datos

Tabla nueva `llegadas`:

| Columna | Tipo | Nota |
|---|---|---|
| `id` | entero autoincremental | sumar a `_TABLAS_CON_ID` |
| `fecha` | texto ISO | día de la jornada (`AAAA-MM-DD`) |
| `usuario_id` | entero | quién llegó |
| `orden` | entero | 1, 2, 3… dentro del día |
| `momento` | texto ISO | hora de la llegada |
| `lat`, `lon` | real | coordenadas del momento |
| `precision_m` | real | precisión informada por el navegador (puede faltar) |
| `visita_id` | entero, opcional | se completa cuando se registra la visita |

Reglas:
- Una llegada por tienda y por día; si se presiona dos veces, se actualiza la
  última en lugar de duplicar.
- `orden` se calcula como el siguiente del día para ese usuario.
- La tabla es independiente de `visitas`: una llegada puede existir sin reporte
  completo (el caso "la tienda estaba cerrada" debe poder registrarse).

## Cómo se calculan las millas

Los puntos del día, en orden:

1. **Punto inicial:** el clock in (ya guarda lat/lon en `marcajes`).
2. **Cada llegada** registrada con el botón, en orden.
3. **Punto final:** el clock out.

Se suman las distancias entre puntos consecutivos con la fórmula de haversine,
convertidas a **millas** (× 0.621371; el dueño trabaja en EE. UU., no en km).

Se informan dos números, siempre juntos y rotulados:
- **Millas directas:** suma de tramo recto entre puntos consecutivos.
- **Millas estimadas de manejo:** millas directas × factor de ruta (por defecto
  1.30), porque el recorrido real por calle siempre es mayor que la línea recta.

Reglas de honestidad:
- Si falta el clock in o el clock out, se calcula con lo que haya y se avisa.
- Los tramos con precisión peor que 500 m se marcan como "poco confiables".
- Nunca presentar el número como odómetro del vehículo: es una estimación
  geográfica. Así lo dice el reporte.

## Flujo en la pantalla del merchandiser

En la vista de la ruta del día, **antes** del bloque de registro de la visita:

- Si hay una tienda siguiente pendiente, botón grande: **"Llegué a la tienda"**.
- Al tocarlo: toma coordenadas, guarda la llegada, calcula el tramo desde el
  punto anterior y muestra: *"Tramo: 12.4 mi · Acumulado hoy: 38.1 mi"*.
- Ese número queda visible en la tarjeta de la tienda para que lo vea al llenar
  el reporte.
- Si el navegador no da ubicación, mostrar el error con claridad y permitir
  registrar la llegada sin coordenadas (queda marcada "sin ubicación").

## Reportes

En el PDF diario y en el de período:
- Bloque **"Recorrido del día"**: hora de cada llegada, tienda, tramo en millas,
  acumulado y total del día.
- Si hay llegadas sin visita registrada, se listan aparte como "llegadas sin
  reporte" (no se pierden ni se esconden).

## Pruebas obligatorias

1. Haversine: ida y vuelta da 0; un tramo conocido da la distancia esperada
   dentro de 1%. Houston–Dallas ≈ 225 mi directas.
2. Las millas se acumulan en el orden correcto del día.
3. Una llegada duplicada actualiza la anterior, no crea otra.
4. Día sin llegadas: millas 0 y el reporte no rompe.
5. Día sin clock out: calcula hasta la última llegada y lo avisa.
6. Precisión mala: el tramo se marca poco confiable.
7. Las pruebas corren contra SQLite y contra Postgres.
8. No se rompen las 116 pruebas existentes.

## Fuera de alcance

- Mapa con la línea del recorrido (queda después; requiere `pydeck` y es sólo
  visualización de estos mismos datos).
- Cálculo del pago (bloque siguiente, consume estas millas y las visitas
  confirmadas del bloque 2).
- Rastreo en segundo plano: descartado a propósito.
