# Bloque 6 — Rediseño del reporte PDF

Estado: **especificación cerrada.** El dueño revisó un PDF real
(`reporte_2026-12-14_a_2026-12-14_4.pdf`, 5 páginas) y pidió que se vea mejor.
No es solo estética: hay un bug de duplicación.

## Bugs que hay que arreglar primero

1. **Cada visita se imprime dos veces.** En el PDF real, la primera tienda
   aparece en la página 1 con "SIN COMPROBANTE" y en la página 2 con
   "CONFIRMADA - 1 comprobante(s)". Causa: `generar_reporte_periodo` dibuja el
   detalle de la visita (que ya incluye su estado) y después `_bloque_recibos`
   vuelve a escribir el mismo encabezado con el estado. En un reporte que sirve
   de prueba, eso parece una doble visita.
   - Regla: **un solo bloque por visita**, con su encabezado, notas, estado y
     fotos. `_bloque_recibos` no puede repetir el encabezado si ya se dibujó.
2. **Las fotos quedan huérfanas en la página siguiente** sin la tienda arriba.
   Regla: cada foto va dentro de su visitar; si una visita no entra entera en
   lo que queda de la página, se pasa la visita completa.
3. **El título "Detalle de visitas" queda vacío** y el recorrido se dibuja en
   medio de esa sección. Orden correcto de secciones abajo.
4. **Errores de idioma:** "1 dias" → "1 día"; "Estimacion" → "Estimación";
   "Periodo" → "Período"; unificar "7 h 52 m" contra "7 h 52 min" (usar "7 h 52 min"
   en todos lados). El PDF usa la fuente base Helvetica, que **sí** admite
   acentos y ñ (Latin-1); lo que rechaza es el guion largo `—`. Se pueden
   escribir acentos, pero no `—`.

## Estructura nueva (orden de secciones)

1. **Encabezado** (una sola vez): banda de color `#0D47A1` con "GLCD TEXAS TIME
   MANAGEMENT" y debajo "Reporte de actividad del día" / "Reportería del período".
   Línea con merchandiser, período y **fecha y hora de generación**.
2. **Resumen en tarjetas**: entrada, salida, horas trabajadas, tiendas
   visitadas, millas (directas y estimadas), comprobantes confirmados.
   Cuatro o cinco tarjetas con el número grande y la etiqueta chica.
3. **Recorrido del día**: tabla con columnas `Punto | Hora | Lugar | Tramo | Acumulado`.
   Puntos: Entrada / Llegada 1..n / Salida. Tramo en millas; estimado marcado
   con asterisco.
4. **Visitas y comprobantes**: una tarjeta por visita (ver abajo).
5. **Totales**: al final, con la nota de las millas y los avisos del día.
6. **Pie de página en TODAS las páginas**: `GLCD TEXAS TIME MANAGEMENT ·
   Página X de Y · generado el AAAA-MM-DD HH:MM`.

## Tarjeta de visita (el corazón del rediseño)

- Borde izquierdo de 3 mm en color `#0D47A1`; fondo `#FAF7F2`; padding 4 mm.
- Línea 1 (negrita, 11 pt): **número de tienda + dirección**, o el nombre si no
  hay número.
- Línea 2 (8.5 pt, gris): `09:45-10:08 · 23 min · Auditoría`.
- **Notas** (si hay): 9 pt, con salto de línea automático, **no en negrita**,
  dentro de su propia caja. Si las notas son una lista de productos, se dibuja
  como lista con vinetas y líneas compactas (sin renglones en blanco entre
  ítems).
- **Estado del comprobante**: etiqueta de color — `CONFIRMADA` en verde
  `#1B7F3B`, `SIN COMPROBANTE` en gris `#6B7280`. Tamaño 9 pt, negrita.
- **Fotos**: dentro de la misma tarjeta, **dos por fila**, cada una con ancho
  máximo 80 mm, con marco fino, y debajo `Hoja 1` / `Hoja 2` en 8 pt gris.
  Nunca una foto de media página.
- **Nunca partir una tarjeta entre dos páginas.** Si el espacio restante es
  menor que la tarjeta, se inserta texto `new_page()` primero.

## Tipografía y medidas

- A4, márgenes 15 mm a los lados, 18 mm arriba y 20 mm abajo.
- Helvetica; jerarquía: título 18 pt, sección 12.5 pt (negrita, con línea de
  color debajo), cuerpo 9.5 pt, pequeño 8 pt.
- Colores de marca: primario `#0D47A1`; verde `#1B7F3B`; gris `#6B7280`;
  fondo claro `#F1EDE4`; texto `#23272E`. Nada de negro puro para el texto.
- Tabla del recorrido y totales: filas alternas con fondo `#FAF7F2`, encabezado
  en negrita.

## Reglas

- **No cambiar los datos**: el rediseño no agrega ni quita información. Los
  totales y las cifras tienen que ser los mismos que hoy.
- Las cifras de millas siguen congeladas como están (bloque 3.1): el rediseño
  no recalcula nada.
- Aplicar a los tres PDF: reporte del día, reporte del período y reporte de
  créditos.
- Pruebas: agregar al menos una que verifique que **una visita aparece una sola
  vez** en el PDF (contar apariciones del número de tienda), otra de que el
  texto con acentos se dibuja, y otra de que el pie de página tiene "Página".
- Correr las pruebas existentes (hoy 194) y las de Postgres.
- Verificar el PDF real generado abriéndolo (no solo que no lance excepción).

## Fuera de alcance

- El hilo de sucesos (bloque 5), que sigue esperando decisión del dueño.
- Cualquier cambio de base de datos. Este bloque es solo presentación.
