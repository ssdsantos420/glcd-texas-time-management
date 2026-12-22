# Bloque 5 — Hilo de sucesos por visita y flujo de ubicaciones

Estado: **propuesta de diseño para revisar. No hay cambios de código todavía.**
Revisión hecha el 15-dic-2026 contra el código actual (sin tocar `app.py`,
`database.py`, `pdf_report.py` ni `tests/`).
Referencias de línea: las de esta revisión; los nombres de función son la
referencia estable.

## Resumen

| Pedido del dueño | Estado hoy | Veredicto |
|---|---|---|
| 1. Comentarios/hilo de sucesos abajo de la visita | **No existe** | Construir: tablas `sucesos_visita` y `fotos_suceso`, API, UI y PDF |
| 2. Primera y última ubicación con clock in y clock out | **Implementado en lo esencial** | No reconstruir; cerrar huecos de frescura/precisión del punto |
| 3. Ubicación de la tienda con "Llegué a la tienda" | **Parcial** | Conectar la llegada con la visita; que la visita herede la ubicación de la llegada |

Los tres pedidos se relacionan: el botón "Llegué" ya es el punto de la tienda
para el pago (millas), pero la visita guarda otra ubicación. El cambio de
mayor efecto y menor esfuerzo es hacer que la llegada sea **la única fuente**
de la ubicación de la tienda y que el formulario de visita quede anclado a
esa llegada (sección 3).

---

## 1. Revisión del estado actual

### 1.1 Hilo de sucesos por visita — no existe

Lo que hay:

- La visita tiene un solo campo de texto, `visitas.notas`
  (`database.py`, tabla `visitas`, líneas 457-467). Se escribe una vez al
  crear la visita con `registrar_visita()` (líneas 838-846) y **no hay
  ninguna función que permita modificarlo después**. `listar_visitas()`
  (856-859) devuelve las visitas tal cual.
- En la pantalla del merchandiser, "Registrar visita" tiene un `text_area`
  "Notas" dentro del `st.form("visita")` (`app.py:1502-1550`). Una vez
  guardada, la visita solo se muestra en "Visitas de hoy": tabla resumen y
  expanders de comprobantes (`app.py:1552-1599`). No hay forma de agregar un
  comentario después.
- Los reportes imprimen `notas` una sola vez debajo de la visita
  (`pdf_report.py`: `generar_reporte_dia`, líneas 425-434; `generar_reporte_periodo`,
  líneas 339-349).
- No existe ninguna tabla, función ni pantalla de comentarios o seguimiento
  por visita. Las únicas coincidencias de "hilo" en el código son comentarios
  de CSS y `historial_kpis()` (KPIs), que no tienen que ver con esto.
- Lo que más se parece, pero **no es** un hilo:
  - `incidencias` (tabla en `database.py:468-477`): registro por SKU, con
    foto en disco; se crea y se "resuelve/reabre", pero no es un comentario
    libre de la visita.
  - `recibos_visita` (`database.py:505-512`): fotos del comprobante.
  - `creditos`/`fotos_credito` (`database.py:537-558`): créditos de tienda.

**Veredicto: no existe.** Hoy, si después de guardar la visita hay que dejar
constancia de un arreglo o de un seguimiento, no hay dónde hacerlo sin
inventar una incidencia (que es otra cosa). El hilo debe construirse; el
patrón de fotos dentro de la base ya está probado en `recibos_visita` y
`fotos_credito`.

### 1.2 Primera y última ubicación con clock in / clock out — implementado en lo esencial

Lo que **sí** está resuelto:

- La tabla `marcajes` guarda `tipo` (`in`/`out`), `fecha`, `momento`, `lat`
  y `lon` (`database.py:483-495`).
- `registrar_marcaje()` (1281-1306) inserta la lat/lon recibida para entrada
  y salida. En el clock out, además, busca el último punto previo
  (`_ultimo_punto_previo()`, 1309-1324) y **congela** el tramo final en la
  fila del clock out (`_guardar_tramo()`, 1508-1514).
- La interfaz exige GPS para ambos botones: `_coordenadas()` (`app.py:433-455`)
  lee `streamlit_geolocation`; si no hay coordenadas, los botones de clock in
  y clock out muestran error y no registran (`app.py:1366-1383`).
- El cálculo de millas usa explícitamente el **primer clock in** y el
  **último clock out** como puntos inicial y final:
  `_puntos_del_dia()` (`database.py:1609-1672`, entrada en 1625-1635, salida
  en 1658-1668). `millas_del_dia()` (1732-1812) arma la cadena
  Entrada → llegadas → Salida.
- Las pruebas ya cubren el caso: `tests/test_millas.py` tiene
  `test_solo_clock_in_y_out_es_un_tramo` (203-208),
  `test_sin_clock_out_calcula_hasta_la_ultima_llegada` (179-186),
  `test_sin_clock_in_avisa_y_cuenta_desde_las_llegadas` (188-193), etc.

Entonces el pedido "que la primera y última ubicación se capture con clock in/out"
**ya está cumplido en el camino normal**. No hay que volver a construir la
captura, el guardado ni el uso de esos puntos en las millas.

Huecos reales (no bloquean el pedido, pero afectan el objetivo de pago
"defendible"):

1. **Ubicación "pegajosa" y sin hora de captura.** La app cachea la última
   ubicación en `st.session_state["gps"]` (`app.py:433-455`). El componente
   `streamlit_geolocation` (0.0.10; `__init__.py` declara el componente con
   `key="loc"` y su frontend envía lat/lon/accuracy, **sin marca de tiempo**)
   devuelve el último valor guardado. Si el merchandiser no toca otra vez el
   botón de ubicación antes del clock out, la app reutiliza el punto cacheado:
   el "último" punto puede ser el mismo del clock in (o de la última llegada).
   El error actual solo verifica que *haya* coordenadas, no que sean *de ahora*.
   Para el pago, "última ubicación" tiene que ser la del momento del clock out.
2. **Los puntos de clock in/out no guardan precisión.** `marcajes` no tiene
   `precision_m`; `_puntos_del_dia()` pasa `precision_m: None` para entrada y
   salida (1630 y 1663), y `_precision_ok(None)` devuelve `True`
   (`database.py:1599-1606`). Una llegada con GPS impreciso se marca "poco
   confiable", pero un clock in/out igual de impreciso nunca. La precisión sí
   se guarda en `llegadas.precision_m`.
3. **La base admite marcajes sin coordenadas** (`lat`/`lon` son `REAL` sin
   `NOT NULL`); la obligación vive solo en la UI. Registros viejos o
   inserciones directas pueden tener `NULL`.
4. **Visibilidad:** el PDF de jornada muestra solo horas
   (`_bloque_jornada()`, `pdf_report.py:28-58`), no coordenadas ni precisión.
   El mapa del administrador ("Ubicaciones y asistencia de hoy",
   `app.py:1330-1345`) muestra solo `marcajes`; no incluye llegadas.
5. **Botones sin estado:** "Clock in" y "Clock out" están siempre visibles
   (`app.py:1367-1383`), y la base acepta un clock out sin clock in o dos
   clock in seguidos. `horas_trabajadas()` y `_puntos_del_dia()` toleran los
   casos raros, pero la pantalla no guía la secuencia.

**Veredicto: implementado en lo esencial.** El pedido 2 no se propone de
nuevo; en la sección 3.4 se listan dos endurecimientos pequeños
(frescura y precisión) que se pueden hacer o dejar como deuda explícita.

### 1.3 Ubicación de la tienda capturada con "Llegué a la tienda" — parcial

Lo que **sí** existe:

- Tabla `llegadas` (`database.py:513-527`): `fecha`, `usuario_id`, `orden`,
  `momento`, `lat`, `lon`, `precision_m`, `visita_id`, y las columnas del
  tramo congelado (`millas_ruta`, `minutos_ruta`, `calculado_en`, `metodo`).
- Botón "Llegué a la tienda" (`app.py:1421-1461`): toma `_coordenadas()`,
  registra la llegada con `registrar_llegada()` (`database.py:1517-1569`) y
  guarda el punto con su precisión. Si no hay GPS, registra igual con lat/lon
  nulos ("sin ubicación").
- Al registrar la llegada se mide el tramo desde el punto anterior y se
  congela en la fila (1517-1569), incluido el respaldo OSRM →
  línea recta x1.30 (`_calcular_tramo()`, 1464-1484).
- Al guardar la visita, la app vincula la llegada de esa tienda con
  `vincular_llegada(uid, fecha, orden, visita_id)` (`app.py:1530-1536`;
  `database.py:1590-1596`). El vínculo es `llegadas.visita_id`.
- `_puntos_del_dia()` usa las llegadas como puntos intermedios y
  `millas_del_dia()` las incluye en la cadena.

Lo que **falta** para el pedido 3:

1. **La visita no hereda la ubicación de la llegada.** El formulario
   "Registrar visita" sigue tomando `coords = _coordenadas()` en el momento
   de guardar y las pasa a `registrar_visita(..., lat, lon)`
   (`app.py:1525-1529`). Es decir, `visitas.lat/lon` sale del GPS de sesión,
   no de la llegada. `vincular_llegada()` solo actualiza
   `llegadas.visita_id`; no copia nada a la visita.
2. **El botón "Llegué" no identifica la tienda de forma explícita.**
   - Calcula `faltantes` por nombre y asume que la llegada es de la primera
     tienda no visitada (`app.py:1424-1430`); el `orden` que guarda es la
     posición de esa tienda en la ruta (`nombres_ruta.index(...) + 1`).
   - El formulario de visita permite elegir cualquier tienda del desplegable
     (`app.py:1504`), y el vínculo se busca por la posición de la tienda
     elegida (`app.py:1530-1534`). Si se visitan tiendas fuera de orden, o si
     la llegada fue de una tienda distinta de la que se elige después, el
     vínculo no se encuentra y la visita queda sin llegada.
   - El botón se muestra aunque no queden tiendas pendientes; en ese caso
     usa `orden = len(llegadas) + 1` (`app.py:1439`) y crea una llegada sin
     tienda que igual suma millas (aparece como "llegada sin reporte").
3. **La vinculación es best-effort:** el `try/except` de
   `app.py:1531-1536` se come cualquier error y la visita ya quedó guardada
   sin vínculo ni ubicación heredada.
4. **Las coordenadas de la visita no se ven en ningún lado:** ni en la UI ni
   en el PDF. `visitas.lat/lon` hoy es un dato que se escribe pero no se
   consume. `listar_llegadas()` sí muestra la tienda vinculada
   (`database.py:1572-1588`), pero el mapa de admin no.
5. **El mapa de admin no muestra llegadas ni visitas**, solo marcajes
   (`app.py:1336-1345`), aunque el texto de la pestaña dice que el GPS
   registra "clock in/out y visitas".

**Veredicto: parcial.** El pedido del dueño ("que la captura de ubicación de
las tiendas se realice con el botón de llegué a la tienda") no necesita otro
botón: necesita que la llegada sea la fuente de la ubicación de la tienda y
que el formulario de visita se apoye en ella. Eso es la sección 3.

---

## 2. Diseño del hilo de sucesos por visita

### 2.1 Modelo de datos

Dos tablas nuevas, con el mismo patrón que `recibos_visita` y
`fotos_credito`. Nombres propuestos: `sucesos_visita` (el hilo) y
`fotos_suceso` (las fotos de cada suceso).

```sql
CREATE TABLE IF NOT EXISTS sucesos_visita (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    momento TEXT NOT NULL,
    texto TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fotos_suceso (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    suceso_id INTEGER NOT NULL REFERENCES sucesos_visita(id) ON DELETE CASCADE,
    imagen BLOB NOT NULL,
    tipo_mime TEXT NOT NULL DEFAULT 'image/jpeg',
    orden INTEGER NOT NULL DEFAULT 1,
    momento TEXT NOT NULL
);
```

Reglas:

- **Relación con la visita:** `sucesos_visita.visita_id` →
  `visitas.id`, con `ON DELETE CASCADE`. El hilo pertenece a una visita
  concreta, no a la tienda: dos visitas a la misma tienda en días distintos
  tienen hilos distintos. La idea B de la sección 4 mitiga que el hilo
  anterior no se vea al volver a la tienda.
- **Relación con el usuario:** `usuario_id` es el autor del suceso. En los
  listados se une con `usuarios` para mostrar `nombre` y `rol`; no se
  duplica el nombre en la tabla (los usuarios no se borran, solo se
  desactivan: `set_activo()`, `database.py:729-733`).
- **`momento`:** lo genera el servidor con `ahora().isoformat()`, igual que
  el resto de las tablas. No se acepta una fecha/hora del cliente. El suceso
  puede ser de un día posterior al de la visita: manda el momento en que se
  escribe, no la fecha de la visita.
- **`texto`:** obligatorio, sin espacios sobrantes. El mínimo es un carácter
  visible; no se guardan sucesos vacíos ni solo-foto (ver 2.5).
- **Fotos:** 0..n por suceso, dentro de la base, en `fotos_suceso.imagen`
  (`BLOB` en SQLite, `BYTEA` en Postgres). Se comprimen antes de guardar con
  `imagenes.comprimir_recibo()` (`imagenes.py:52-70`: ancho máximo 1000 px,
  calidad 75), el mismo criterio que los comprobantes. `orden` se numera
  1, 2, 3… por suceso. Ningún listado devuelve los bytes.
- **Borrado:** borrar una visita borra sus sucesos y las fotos de esos
  sucesos en cascada. Borrar un suceso (no hay UI para eso) borraría sus
  fotos. SQLite tiene `PRAGMA foreign_keys=ON` en `_conexion()`
  (`database.py:432`); Postgres tiene las FK declaradas.
- **No se modifica `visitas`.** `visitas.notas` sigue siendo la nota
  original de la visita (se muestra arriba del hilo, sin editarse). No se
  migran las notas a `sucesos_visita`: son dos cosas distintas y duplicarlas
  confundiría el reporte. El hilo arranca vacío en las visitas nuevas y en
  las viejas.

Migración: al ser **tablas nuevas**, `CREATE TABLE IF NOT EXISTS` las crea
solas en ambos motores en la próxima conexión; no hacen falta columnas
nuevas ni `ALTER TABLE`. Hay que sumar `"sucesos_visita"` y
`"fotos_suceso"` a `_TABLAS_CON_ID` (`database.py:137-140`) y mantener la
definición con `imagen BLOB` e `INTEGER PRIMARY KEY AUTOINCREMENT` para que
`_ESQUEMA_POSTGRES` (`database.py:564-567`) las traduzca a `BYTEA` e
identidad. El detalle está en 5.1.

### 2.2 API de base de datos propuesta

Funciones nuevas en `database.py` (sin tocar las existentes):

```python
def crear_suceso(uid: int, visita_id: int, texto: str,
                 fotos: list[bytes] | None = None) -> int: ...

def listar_sucesos(visita_id: int) -> list[dict]: ...

def sucesos_por_visita(visita_ids: list[int]) -> dict: ...

def obtener_imagen_suceso(foto_id: int) -> dict | None: ...
```

- **`crear_suceso(uid, visita_id, texto, fotos=None)`**
  - Valida que el usuario exista, esté activo y tenga permiso: es **Admin**
    o es el **dueño de la ruta de esa visita**
    (`visitas.ruta_id` → `rutas.usuario_id`). Si no, `ValueError` con
    mensaje claro ("No podés comentar una visita que no es tuya.").
  - `texto = (texto or "").strip()`; si queda vacío, `ValueError` ("El suceso
    necesita texto."). No se crea la fila.
  - Valida la visita (existe; si no, `ValueError`) y las fotos (lista
    opcional; cada `bytes` no vacío). Comprime la app antes de llamar; la
    API guarda los bytes que recibe.
  - Inserta el suceso y sus fotos en **una sola conexión/transacción**:
    `sucesos_visita` y luego `fotos_suceso` con `orden` 1..n. Si algo falla,
    no queda un suceso a medias.
  - Devuelve el `id` del suceso. `momento` es `ahora().isoformat()`; el
    `usuario_id` es `uid`.
  - Al ser `INSERT` en `sucesos_visita`, la tabla debe estar en
    `_TABLAS_CON_ID` para que Postgres devuelva el id (`cur.lastrowid` en
    `_ConexionPostgres`).
- **`listar_sucesos(visita_id)`**
  - Devuelve los sucesos ordenados por `momento, id`, con
    `autor` (`usuarios.nombre`), `rol`, y la metadata de fotos
    `fotos: [{"id", "orden", "momento"}]`. **Nunca** los bytes.
  - Un ejemplo de forma de retorno:
    ```python
    [{"id": 7, "visita_id": 12, "usuario_id": 3, "autor": "Angel",
      "rol": "Merchandiser", "momento": "2026-12-15T17:42:10-06:00",
      "texto": "La tienda pidió cambiar el endcap para el viernes.",
      "fotos": [{"id": 21, "orden": 1, "momento": "2026-12-15T17:42:10-06:00"}]}]
    ```
  - Visita sin sucesos → `[]` (no es error).
- **`sucesos_por_visita(visita_ids)`**
  - Igual que `listar_sucesos` pero para muchas visitas de una vez
    (`{visita_id: [...]}`), para que el PDF no haga una consulta por visita
    (mismo motivo que `recibos_por_visita()`, `database.py:957-977`).
  - Lista vacía → `{}`.
- **`obtener_imagen_suceso(foto_id)`**
  - Devuelve `{"imagen": bytes, "tipo_mime": str}` o `None`, con el mismo
    tratamiento de `memoryview` que `obtener_imagen_recibo()`
    (`database.py:980-992`). Es la única función que trae bytes.
- **No se exponen `actualizar_suceso` ni `eliminar_suceso`.** El hilo es
  solo-agregar (2.3). Borrar una visita sigue borrando todo por cascada.

### 2.3 Uso: pantalla, permisos, días posteriores, correcciones

| Quién | Desde dónde | Qué puede hacer |
|---|---|---|
| Merchandiser (dueño de la visita) | `vista_merch`, dentro de "Visitas de hoy" (y en una sección de visitas anteriores) | Ver el hilo de sus visitas y agregar sucesos con texto y fotos |
| Admin (Santiago, luis) | `vista_admin` → pestaña "Reportes" → "Un día" (fecha) | Ver el hilo de cualquier visita y agregar sucesos |
| Cualquier otro | — | Nada: no ve visitas ajenas y la API rechaza escrituras |

**Pantalla del merchandiser (hoy):**

- En cada expander de visita de "Visitas de hoy" (`app.py:1563-1599`), debajo
  de los comprobantes, agregar un bloque **"Sucesos"**:
  - Título con la cantidad: "Sucesos (2)".
  - Primero las notas originales de la visita (solo lectura), luego el hilo
    en orden cronológico: hora y fecha del suceso, autor, texto y miniaturas
    de sus fotos. Se traen los bytes solo de las fotos que se van a mostrar
    en ese hilo.
  - Un formulario de alta: `st.text_area("Agregar suceso")`, foto opcional
    (se puede repetir "Agregar otra foto" antes de guardar, como los
    comprobantes pendientes de `app.py:1470-1500`) y botón
    **"Agregar suceso"**. Por la restricción de Streamlit, los uploaders no
    pueden ir dentro de `st.form` (ya está documentado en la app para
    incidencias y comprobantes): el bloque va sin `st.form`, o con el texto
    en un form y la foto fuera. Se reutiliza `capturar_foto()` (`app.py:621-644`).
  - Si no hay sucesos: "Sin sucesos todavía." (no un error).
  - Mensaje de ayuda: "Los sucesos no se editan ni se borran. Si hay un
    error, agrega uno nuevo explicando la corrección."
- La etiqueta del expander puede incluir el contador:
  `"{tienda} · {hora} · {N} comprobante(s) · Sucesos ({M})"`.

**Días posteriores:**

- **Sí se puede comentar un día posterior.** Es justamente el caso de uso
  ("se tenga que hacer un arreglo"): el suceso lleva su propio `momento` y
  queda colgado de la visita original.
- Para que el merchandiser lo pueda hacer sin depender del admin, agregar en
  su pantalla una sección/expander **"Sucesos de visitas anteriores"**:
  - Un selector de rango (por ejemplo, últimos 30 días) y un desplegable de
    sus visitas de ese rango. Se puede reutilizar `resumen_periodo()`
    (ya importado en `app.py:15-17` y usado por `bloque_periodo`,
    `app.py:550-600`), que devuelve las visitas agrupadas por fecha.
  - Al elegir una visita se muestra el mismo bloque de hilo + alta.
  - El límite de 30 días es solo de interfaz; la API no lo restringe y el
    admin puede comentar cualquier fecha desde Reportes.
- El admin tiene el selector de fecha de "Reportes" (`app.py:1315-1326`),
  así que puede ver y comentar visitas de días anteriores sin una pantalla
  nueva. En el modo "Por período" del PDF también salen los hilos.

**Permisos (regla):**

- El autor siempre es el usuario de la sesión; la UI no permite elegir autor.
- Un merchandiser solo agrega en visitas de sus propias rutas.
- Un Admin agrega en cualquier visita.
- La regla se valida en `crear_suceso()` (no solo en la UI), para que no se
  pueda saltar desde un llamado directo. Los listados siguen el criterio del
  resto del proyecto (la UI solo muestra las visitas que corresponden).

**Correcciones:**

- **Solo agregar.** No hay edición ni borrado de sucesos desde la app. Un
  error se corrige agregando un suceso nuevo que lo diga ("Corrección: lo
  anterior fue…"). Esto mantiene el hilo como prueba: nadie puede reescribir
  lo que ya declaró. Es coherente con la regla del dueño de que todo lo
  registrado quede congelado.
- `visitas.notas` tampoco se edita; es la nota original y se muestra arriba.

### 2.4 Reporte PDF

**Sí, el reporte debe mostrarlo.** Se agrega un bloque por visita, en
`pdf_report.py`:

- Función nueva `_bloque_sucesos(pdf, sucesos)` (o similar), con el mismo
  criterio defensivo que `_bloque_recibos()` (`pdf_report.py:154-192`):
  nunca hacer fallar el PDF por un dato o una foto.
- Se inserta en el detalle de cada visita:
  - `generar_reporte_dia()`: dentro del `for v in visitas` (`pdf_report.py:425-434`),
    después de `Notas` y antes de `_bloque_recibos`.
  - `generar_reporte_periodo()`: dentro del `for v in fila["visitas"]`
    (`pdf_report.py:339-349`), en el mismo lugar.
- Formato propuesto:
  - Si la visita no tiene sucesos: **no se imprime nada** (ni "Sin sucesos").
    Así los reportes de visitas viejas no cambian y no se llena el PDF.
  - Si tiene: título `Sucesos (N)` en negrita; por cada suceso:
    `[AAAA-MM-DD HH:MM] Autor (rol si es Admin): texto` con `multi_cell`
    (el texto puede ser largo); debajo, sus fotos a ancho reducido
    (por ejemplo 45 mm, como las fotos de incidencias, `pdf_report.py:452-456`),
    numeradas. Si una foto no se puede leer: "foto no disponible" y sigue.
  - La fecha completa en cada suceso (no solo HH:MM) porque el hilo puede
    abarcar varios días.
- **Se incluyen todos los sucesos del hilo de las visitas del período**,
  aunque el suceso se haya escrito después de terminar el período. Cada uno
  muestra su propia fecha, así que se entiende cuándo se agregó. Consecuencia
  a asumir: un PDF de un período pasado puede crecer si más adelante se
  agregan sucesos a esas visitas; el PDF que ya se descargó es la foto fija.
  (Si el dueño prefiriera un reporte inmutable, habría que "cerrar" los
  reportes; no se propone en este bloque.)
- Rendimiento: `db.sucesos_por_visita([...])` se llama una vez por conjunto
  de visitas (reporte del día y reporte del período), y las fotos se piden
  solo al dibujarlas. El costo es proporcional a la cantidad de sucesos con
  foto, como ya pasa con los comprobantes.

### 2.5 Casos borde

| Caso | Decisión |
|---|---|
| Visita sin sucesos | `listar_sucesos()` devuelve `[]`; la UI muestra "Sin sucesos todavía."; el PDF omite el bloque; no hay error. |
| Comentario sin texto | **Se rechaza**: `texto` vacío o solo espacios → `ValueError`, no se crea fila. El botón de la UI avisa "Escribe el suceso antes de guardarlo." |
| Comentario solo con foto | **No se permite** en este diseño: el texto es obligatorio. Si más adelante se quiere permitir, se agrega una regla "texto o al menos una foto" y un texto de reemplazo en la UI/PDF; el modelo de tablas ya lo soporta. |
| Visita de otro día | Se puede comentar (con permiso) desde la sección de visitas anteriores del merchandiser o desde Reportes del admin. El suceso guarda su propio `momento`; el PDF lo muestra con fecha. |
| Varios sucesos en el mismo instante | Orden estable por `momento, id`. |
| Visita de otro merchandiser | `crear_suceso()` lo rechaza (salvo que el usuario sea Admin). |
| Visita inexistente / id inválido | `crear_suceso()`/`listar_sucesos()` devuelven error o lista vacía según corresponda; no crean huérfanos. |
| Foto vacía o corrupta | Vacía: `ValueError` al crear (no se guarda). Corrupta en el PDF: "foto no disponible", el PDF se genera igual. |
| HEIC de iPhone | Igual que con los comprobantes: `comprimir_recibo()` necesita `pillow-heif`; si no está, la app avisa y no guarda la foto. Es una limitación existente. |
| Texto con emojis o caracteres fuera de Latin-1 | El PDF usa Helvetica (Latin-1). Hoy `notas` ya tiene el mismo riesgo. En `_bloque_sucesos` conviene filtrar/reemplazar lo no representable para que el PDF no falle. |
| Visita borrada | Cascada: se borran sus sucesos y las fotos. No hay UI de borrado de visitas; es una garantía de integridad. |
| Suceso de un usuario desactivado | El autor se sigue mostrando por el JOIN a `usuarios`; no se borra historial. |

---

## 3. Diseño del flujo de ubicaciones

### 3.1 Orden de la jornada y qué guarda cada paso

Orden propuesto, de arriba hacia abajo en la pantalla del merchandiser:

```
Clock in  →  Llegué a la tienda  →  Nota de la visita  →  [Sucesos]  →  ...  →  Clock out
 (GPS)        (GPS: tienda)         (sin GPS)            (opcional)         (GPS)
```

| Paso | Botón / acción | Qué guarda | Papel en las millas |
|---|---|---|---|
| 1 | **Clock in** | `marcajes`: `tipo='in'`, `usuario_id`, `fecha`, `momento`, `lat`, `lon` (y `precision_m` si se aprueba 3.4) | Primer punto del día. Inicio del tramo hacia la primera llegada. |
| 2 | **Llegué a la tienda** (tienda pendiente) | `llegadas`: `fecha`, `usuario_id`, `orden`, `momento`, `lat`, `lon`, `precision_m`; congela `millas_ruta`, `minutos_ruta`, `calculado_en`, `metodo` | Punto de la tienda. Cierra el tramo desde el punto anterior y abre el siguiente. |
| 3 | **Registrar visita** (nota) | `visitas`: tienda, `hora_inicio`, `hora_fin`, `tipo`, `notas`; `lat`/`lon` **copiadas de la llegada**; en la misma operación `llegadas.visita_id = nueva visita` | **No es un punto de millas.** No suma distancia; solo hereda la ubicación de la tienda. |
| 4 | **Sucesos** (opcional) | `sucesos_visita` + `fotos_suceso` | No aplica. |
| 5 | **Clock out** | `marcajes`: `tipo='out'`, `lat`, `lon`; congela el tramo final | Último punto del día. Cierra el tramo desde el último punto (última llegada o clock in). |

Reglas de la pantalla (recomendadas; la base sigue siendo tolerante para no
romper los casos excepcionales que ya contempla el bloque 3):

- **Clock in / Clock out según estado:** con `estado_actual()` (`database.py:1335-1338`)
  mostrar habilitado el botón que corresponde ("in" → Clock out; "out" →
  Clock in) y no los dos a la vez. Evita dos entradas seguidas o una salida
  sin entrada. No se propone agregar validaciones nuevas a
  `registrar_marcaje()`.
- **"Llegué" solo con una tienda pendiente:** si no hay tiendas sin visitar,
  no mostrar el botón (hoy, con `faltantes` vacío, crea una llegada con
  `orden = len(llegadas) + 1`, `app.py:1439`, que suma millas sin tienda).
  Si el dueño quiere permitir paradas no planificadas, que sea una acción
  explícita y separada, no el mismo botón.
- **"Llegué" con clock in activo:** mostrar el botón solo si el último
  marcaje de hoy es `in`. Si está "fuera", mostrar el aviso "Primero registra
  tu clock in" y el botón de clock in. Así la primera ubicación del día es
  siempre el clock in (pedido 2). La API sigue permitiendo una llegada sin
  clock in para no romper el bloque 3, pero la UI no la ofrece.
- **No registrar llegadas después del clock out:** si el último marcaje es
  `out`, ocultar "Llegué". `_puntos_del_dia()` arma la cadena con la última
  salida siempre al final (1658-1668); una llegada posterior quedaría
  ordenada antes de esa salida y falsearía el recorrido.
- **El formulario de visita no pide GPS.** Se elimina el `coords` del alta
  (`app.py:1525-1529`). La ubicación de la tienda sale de la llegada; si no
  hay llegada, queda `NULL` y se avisa. No se usa el GPS de sesión como
  relleno.
- **Anclaje tienda ↔ llegada:** mientras haya una llegada pendiente (sin
  `visita_id`), el formulario de visita usa **esa tienda** y no ofrece otras;
  al guardar se vincula. Si no hay llegada pendiente, el formulario queda
  como está para poder cargar una visita sin llegada (se avisa que no tendrá
  ubicación de tienda). En la práctica, la secuencia normal es
  llegada → visita; el desplegable de tienda se fija solo.
  - Para soportar el caso "entro a la tienda pero primero registro la visita",
    el aviso del formulario debe decir: "Sin llegada: la ubicación de la
    tienda quedará vacía. Toca 'Llegué a la tienda' antes de guardar."

**Qué pasa si falta un paso** (el comportamiento del motor ya existe; solo
se documenta y se agrega aviso en pantalla):

| Falta | Qué hace el sistema | Aviso que ya existe / se agrega |
|---|---|---|
| Clock in | La cadena de millas arranca en la primera llegada y se calcula desde ahí | `_puntos_del_dia()` agrega "Falta el clock in: se cuenta desde la primera llegada." (1636-1638). En la UI, el botón "Llegué" no se muestra sin clock in activo (regla de arriba). |
| Llegué (y se guarda la visita) | La visita se guarda con `lat/lon` `NULL`; no hay punto de tienda en la cadena de millas | Aviso en el formulario + "sin ubicación" cuando corresponda. No se bloquea la visita. |
| Visita | La llegada queda con `visita_id` `NULL`; se muestra como "llegada sin reporte" y suma millas | `millas_del_dia()` agrega "N llegada(s) sin reporte registrado." (1786-1789) y el PDF las lista aparte (121-131). |
| Clock out | Se calcula hasta la última llegada y se avisa; la jornada queda abierta | "Falta el clock out: se cuenta hasta la última llegada." (1669-1671) y el PDF imprime "(jornada abierta: falta el clock out)" (`pdf_report.py:54-57`). |
| Nada (día vacío) | Millas 0; reporte sin tramos | `millas_del_dia()` devuelve tramos vacíos; el PDF no rompe (prueba existente `test_dia_sin_datos_da_cero_y_no_rompe`). |

### 3.2 Cómo se calculan las millas con estos puntos

El cálculo actual **ya es el correcto para este flujo** y no se cambia:

1. `_puntos_del_dia()` (`database.py:1609-1672`) arma la cadena:
   **primer clock in → llegadas del día (ordenadas por `orden`, `id`) → último
   clock out**.
2. Cada tramo se mide una sola vez al registrar el punto de destino:
   - en `registrar_llegada()` el tramo se congela en la fila de la llegada
     (1517-1569);
   - en `registrar_marcaje()` el clock out congela el tramo final en la fila
     del marcaje (1299-1305);
   - se usa OSRM por calle y, si falla, línea recta × 1.30 (`_calcular_tramo()`,
     1464-1484). `recalcular_tramos_del_dia()` solo toca los tramos sin
     medición real (1715-1729).
3. `millas_del_dia()` (1732-1812) suma los tramos congelados y calcula las
   cifras del día; el odómetro declarado (`ajustes_millas`) manda si existe.

La visita **no entra** en esta cadena. Al copiar `visitas.lat/lon` desde la
llegada no se agrega un punto nuevo ni se duplican millas: es solo el registro
de "dónde está la tienda" que hasta hoy estaba escrito desde el GPS de
sesión. El tramo que termina en la llegada ya está medido y congelado; la
visita se guarda después y no puede mover ese número.

### 3.3 "La visita ya tiene lat/lon: ¿se pueden tomar de la llegada?"

**Sí, y es lo que se propone.** La llegada es mejor fuente que el formulario
porque:

- es un punto **deliberado y específico de la tienda**, tomado cuando se
  llega, con `precision_m`;
- es el mismo punto que ya se usa para congelar el tramo de millas, así que
  la ubicación de la tienda y el tramo de pago salen del mismo dato;
- el GPS del formulario es "donde esté el teléfono al guardar", que puede
  ser otro momento y otro lugar, y además se comparte con el clock in/out.

Forma concreta:

- Se conserva `visitas.lat`/`visitas.lon` (no se agregan columnas nuevas).
- Al guardar la visita con una llegada, en **la misma transacción**:
  1. insertar la visita;
  2. copiar `llegada.lat`, `llegada.lon` a la visita;
  3. hacer `llegadas.visita_id = visita_id`.
- API recomendada: agregar un parámetro opcional a la función existente,
  sin romper llamadas viejas:
  ```python
  def registrar_visita(ruta_id, tienda, hora_inicio, hora_fin, tipo,
                       notas=None, lat=None, lon=None, llegada_id=None) -> int
  ```
  Si `llegada_id` viene informado, la función valida que la llegada sea del
  usuario dueño de la ruta y de la fecha correcta, y **toma la lat/lon de la
  llegada** (ignorando `lat`/`lon` pasados), vincula y devuelve el id. Si no
  viene, se comporta igual que hoy (para pruebas y para visitas sin llegada).
  La UI deja de pasar `lat/lon` y pasa `llegada_id` (o `None`).
  `vincular_llegada()` se mantiene por compatibilidad (y puede usarse para
  reparar vínculos), pero el camino nuevo es atómico y no depende de un
  `try/except` que se come el error (`app.py:1531-1536`).
- **Precisión:** `visitas` no tiene `precision_m`; no hace falta agregarla.
  Quien necesite la precisión de la tienda la obtiene de la llegada vinculada
  (`llegadas.visita_id = visitas.id`). Copiar solo lat/lon evita duplicar un
  dato que puede quedar desactualizado.
- **Congelado:** la visita copia la ubicación al guardarse y no se actualiza
  después. Si la llegada se vuelve a tocar (ver riesgo en la sección 6), la
  visita ya guardada conserva la ubicación con la que se registró. Lo
  recomendable es que, una vez vinculada la llegada, la UI no permita
  reescribirla.
- **Visitas viejas** sin llegada siguen con `lat/lon` `NULL` (o con el GPS
  que tengan); no se rellenan retroactivamente. Las llegadas ya vinculadas
  por `vincular_llegada()` tampoco se tocan.
- **Dato que hoy no se ve:** al quedar la ubicación en la llegada (y en la
  visita), se puede mostrar en la tabla de llegadas/visitas o en el mapa del
  admin. No es requisito de este bloque, pero hoy `visitas.lat/lon` no se
  muestra en ningún lado y la pestaña "Ubicaciones" del admin solo pinta
  `marcajes` (`app.py:1336-1345`).

### 3.4 Endurecer el pedido 2 (recomendado, se puede separar)

Dos cambios pequeños que cierran los huecos de 1.2. No son necesarios para
que el flujo funcione, pero sí para que el pago se sostenga con el dato:

1. **Exigir una captura nueva por acción.** El problema es que la ubicación
   cacheada no tiene hora. Opciones técnicas, de menor a mayor esfuerzo:
   - **A (recomendada):** declarar un componente local con el mismo build de
     `streamlit_geolocation`, pero con una `key` distinta por acción
     (`geo_clock_in`, `geo_clock_out`, `geo_llegada`). Cada clave arranca sin
     valor hasta que se toca su botón; al consumir la captura se cambia la
     clave, de modo que la siguiente acción exige un toque nuevo. Requiere
     declarar el componente en la app (no modifica la librería instalada) y
     probarlo en el celular.
   - **B (más simple, menos estricta):** guardar `gps_momento` y mostrar
     "GPS capturado a las HH:MM"; no consumir la ubicación si tiene más de
     N minutos. Ojo: el componente puede devolver los mismos valores tras un
     toque, así que sin una clave nueva no se puede distinguir "toqué de
     nuevo" de "sigue el valor viejo".
   - **C (mínimo):** dejar el comportamiento actual y advertir en pantalla
     "Toca 📍 antes de cada clock in/out"; documentar que la frescura no se
     puede garantizar con el wrapper actual. Es la opción si no se quiere
     tocar la UI de ubicación en este bloque.
   - Recomiendo A si entra en el alcance; si no, al menos B y C, y dejarlo
     anotado como deuda.
2. **Guardar `precision_m` en `marcajes`.** Agregar la columna a la tabla
   (y a `marcajes` en `ESQUEMA`), sumarla a `_COLUMNAS_NUEVAS`
   (`database.py:572-581`) para que las bases existentes la reciban solas,
   aceptar `precision_m=None` en `registrar_marcaje()` (parámetro opcional,
   compatible), y hacer que `_puntos_del_dia()` use la columna para entrada y
   salida en lugar de `None` (1630 y 1663). La UI pasa
   `st.session_state.get("gps_precision")`. Con esto, un clock in/out con
   precisión mala se marca "poco confiable" en el PDF, igual que una llegada.
   Nota: `_COLUMNAS_NUEVAS` es para columnas de tablas existentes; las tablas
   nuevas de sucesos no la necesitan. Postgres traduce el `ALTER` igual que
   SQLite.

---

## 4. Ideas alternativas / mejoras adicionales (flujo continuo)

### A. Que "Llegué" precargue y bloquee el formulario de visita — **recomendada**

- Al tocar "Llegué a la tienda", el formulario "Registrar visita" se abre con:
  - la tienda de esa llegada ya seleccionada (y sin poder elegir otra
    mientras esa llegada esté pendiente);
  - `hora_inicio` precargada con la hora de la llegada (HH:MM, editable), y
    `hora_fin` vacía o con la hora actual cuando se guarde;
  - sin pedir GPS.
- El merchandiser solo escribe la nota, adjunta el comprobante y guarda.
- **Valor:** menos toques, una sola fuente de ubicación, y desaparece el
  riesgo de asociar la llegada de una tienda con la visita de otra. Es la
  forma más barata de que el flujo se sienta "continuo".
- **Esfuerzo:** 1-2 h. No requiere esquema nuevo. Es casi parte natural del
  diseño de la sección 3; se lista aparte porque cambia el orden de
  interacción respecto de hoy.
- **Riesgo:** si la tienda se visita fuera del orden previsto, la llegada
  "de la siguiente tienda" no coincide. Ahí entra el riesgo R4 de la
  sección 6: el botón debe decir explícitamente a qué tienda corresponde, y
  hay que decidir si se permite elegir una tienda pendiente distinta.

### B. "Pendientes de esta tienda" al llegar

- Al registrar la llegada (o al elegir la tienda), mostrar un recuadro con
  los últimos 2-3 sucesos de visitas anteriores **de la misma tienda y del
  mismo merchandiser** (y, si se quiere, incidencias sin resolver de esa
  tienda). Ejemplo: "Visita del 10-dic · Angel: 'La tienda pidió cambiar el
  endcap para el viernes'".
- **Valor:** cierra el ciclo del hilo. Hoy el hilo queda colgado de una
  visita vieja y, al volver a la tienda, no se ve; esta idea hace que el
  "arreglo" pendiente aparezca justo cuando se llega.
- **Esfuerzo:** 2-3 h. Necesita una consulta nueva
  (`sucesos_previos_de_tienda(uid, tienda, limite=3, excluir_visita_id=...)`)
  y un bloque en la UI; no requiere tablas nuevas.
- **Por qué no es la primera:** depende de que el hilo exista (sección 2) y
  añade lectura de datos históricos; se puede hacer después sin retrabajo.

### C. Semáforo de la tienda / chequeo antes de salir

- Después de la llegada, mostrar una línea de estado de esa tienda:
  "Llegada 09:12 · Comprobante ✓/✗ · Visita ✓/✗ · Sucesos 2". Al tocar
  "Clock out", si quedan tiendas de la ruta sin visita o visitas sin
  comprobante, mostrar el resumen y pedir confirmación (sin bloquear).
- **Valor:** evita viajes a la tienda con la visita a medias; un comprobante
  olvidado es una visita que no se paga (regla del bloque 2). Es información
  que el sistema ya tiene (visitas, recibos, llegadas), solo presentada
  junta.
- **Esfuerzo:** 2-3 h. Consultas ya existentes; cambio de UI y un
  `st.dialog`/confirmación o un simple expander.
- **Riesgo:** no debe convertirse en un bloqueo que impida cerrar el día por
  una tienda que de verdad no se visitó; el mensaje tiene que ser un aviso
  con la opción de continuar.

**Recomendación:** implementar **A** junto con la sección 3, porque ataca
directamente el "flujo más continuo" y elimina una fuente de errores de
datos sin tocar el esquema. **B** es la que más valor le da al hilo de la
sección 2 en el día a día, y puede entrar después. **C** es un buen cierre
si sobra tiempo; no es indispensable.

---

## 5. Impacto

### 5.1 Esquema y migración

- **Tablas nuevas** `sucesos_visita` y `fotos_suceso` en `ESQUEMA`
  (`database.py:440-559`), con `CREATE TABLE IF NOT EXISTS`. La
  auto-migración se encarga:
  - SQLite: `_conexion()` ejecuta `ESQUEMA` y `_asegurar_columnas()` en cada
    conexión (402-437).
  - Postgres: `_ESQUEMA_POSTGRES` se deriva de `ESQUEMA` cambiando
    `INTEGER PRIMARY KEY AUTOINCREMENT` por identidad y `imagen BLOB` por
    `imagen BYTEA` (564-567). El hash del esquema entra en la clave de
    verificación (415-426), así que un proceso que ya estaba corriendo vuelve
    a ejecutar el DDL y crea las tablas nuevas. **No hay que correr SQL a
    mano en Supabase.**
- **`_TABLAS_CON_ID`** (`database.py:137-140`): agregar `"sucesos_visita"` y
  `"fotos_suceso"`. Si falta `sucesos_visita`, en Postgres `_a_postgres()`
  (153-161) no agrega `RETURNING id` y `crear_suceso()` no podría devolver el
  id (`_ConexionPostgres.lastrowid`, 164-177). `fotos_suceso` se agrega por
  consistencia y para futuros INSERT que necesiten id.
- **`_COLUMNAS_NUEVAS`** (`database.py:572-581`): no hace falta para las
  tablas nuevas. **Sí** hace falta si se aprueba `marcajes.precision_m`
  (sección 3.4): hay que agregarla a la definición de `marcajes` en
  `ESQUEMA` (para bases nuevas) y a `_COLUMNAS_NUEVAS` (para bases
  existentes). Si se olvida, Supabase (que ya tiene `marcajes`) no recibe la
  columna y `registrar_marcaje()` fallaría al usarla.
- **No se agregan columnas a `visitas` ni a `llegadas`.** La relación ya
  existe (`llegadas.visita_id`) y las coordenadas ya están en ambas tablas.
  Cuanto menos se toque una tabla con datos históricos, mejor.
- **Dos copias del código:** la app publicada se arma desde
  `deploy_cloud/` (`deploy_cloud/DEPLOY.md:7-8` y 39-58). Al momento de esta
  revisión `deploy_cloud/app.py`, `database.py`, `pdf_report.py` e
  `imagenes.py` son idénticos a los de la raíz (hash verificado). Después de
  implementar hay que **copiar los archivos a `deploy_cloud/`**; si no, la
  nube no muestra el hilo ni el flujo nuevo, aunque las tablas se creen
  solas en Supabase cuando alguien use la versión nueva.
- **`migrar_a_postgres.py`** tiene su propia lista `TABLAS` (líneas 37-38)
  con solo seis tablas; no incluye `recibos_visita`, `llegadas`, `creditos`
  ni las nuevas. No es un mecanismo de sincronización automática. Si el
  dueño lo usa para pasar datos locales a Supabase, los sucesos y sus fotos
  **no se copiarían** salvo que se agreguen (después de `visitas`/`usuarios`
  y `sucesos_visita`, respectivamente). Dejarlo anotado; no es parte del
  flujo normal de la app.
- **Postgres vs SQLite:** las tablas y consultas propuestas usan el mismo SQL
  que el resto (marcadores `?`, `INSERT` a tablas de `_TABLAS_CON_ID`,
  `ON DELETE CASCADE` soportado en ambos). Los tests nuevos deben correr en
  los dos motores (ver 5.2).

### 5.2 Pruebas necesarias

Base actual: 194 métodos `test_*` (conteo de `tests/`); la suite se corre con
`.\.venv\Scripts\python.exe -m unittest discover -s tests`. Deben seguir
pasando los 194 y agregarse pruebas en SQLite y Postgres.

**Hilo de sucesos (archivo nuevo `tests/test_sucesos.py`, con patrón de
`test_recibos.py`):**

1. Crear un suceso con texto y `listar_sucesos()` lo devuelve con autor,
   rol, momento y texto.
2. Texto vacío o solo espacios → `ValueError` y no se crea fila.
3. Suceso con dos fotos: se guardan, se leen en orden 1, 2 y
   `obtener_imagen_suceso()` devuelve los mismos bytes.
4. Los listados (`listar_sucesos`, `sucesos_por_visita`) no traen bytes de
   imagen.
5. Varios sucesos se ordenan por `momento, id`; `sucesos_por_visita([])`
   devuelve `{}` y agrupa solo las visitas pedidas.
6. Un merchandiser no puede crear un suceso en una visita ajena; un Admin sí;
   el dueño sí (si se implementa la validación en `crear_suceso`).
7. Comentario en un día posterior: se crea sobre una visita de otra fecha,
   con su propio `momento`, y aparece en el hilo de esa visita.
8. Borrar la visita (SQL directo, como en
   `test_recibos.test_borrar_la_visita_borra_sus_comprobantes`) borra
   sucesos y fotos.
9. PDF del día con sucesos: se genera y pesa más / incluye el contenido; sin
   sucesos se genera igual (el bloque no aparece). PDF del período con
   sucesos: se genera.
10. Suceso con foto ilegible: el PDF se genera y no explota (mismo criterio
    que `test_comprobante_ilegible_no_rompe_el_pdf`).

**Flujo de ubicaciones (agregados a `tests/test_millas.py` y
`tests/test_marcajes.py`):**

1. `registrar_visita(..., llegada_id=...)` copia `lat/lon` de la llegada a la
   visita y deja `llegadas.visita_id` apuntando a la visita; todo en una
   operación.
2. Si la llegada no tiene GPS, la visita queda con `lat/lon` nulos (no usa
   otro GPS).
3. La visita **no** agrega un punto a la cadena de millas: la cantidad de
   tramos y el total del día no cambian antes/después de registrar la visita
   vinculada.
4. Llegada vinculada a una visita + `vincular_llegada()` mantiene el
   comportamiento actual (test existente 108-117 de `test_millas.py`).
5. Si se aprueba 3.4: `registrar_marcaje()` acepta y guarda `precision_m`; un
   tramo con entrada/salida de precisión mala se marca "poco confiable";
   registros viejos con `NULL` siguen funcionando.
6. Estado de botones/avisos de la UI si se cubre con AppTest o con una
   prueba de humo (la actual `tests/test_ui_smoke.py` solo verifica que la
   app arranca sin excepción; conviene ampliarla para que el nuevo bloque no
   rompa el render sin rutas/visitas).

**Postgres (`tests/test_postgres.py`):**

- Ampliar la aserción de tablas (líneas 113-118) con `sucesos_visita` y
  `fotos_suceso`.
- Crear suceso + fotos, listar sin bytes, recuperar bytes, permiso y cascada
  en el esquema temporal.
- Copia de ubicación llegada → visita con `registrar_visita(..., llegada_id=...)`.
- Si se aprueba `marcajes.precision_m`, verificar el `ALTER` automático en
  una tabla existente del esquema temporal.

**Pruebas existentes a vigilar:**

- `test_millas.test_vincular_llegada_a_visita`: sigue pasando; si
  `vincular_llegada()` empieza a copiar coordenadas, la visita ya tiene las
  mismas coordenadas en esa prueba.
- `test_recibos` (borrado en cascada), `test_ui_smoke` (arranque de la app) y
  `test_creditos` no deberían verse afectados.
- Cualquier cambio en `_puntos_del_dia()` para usar `precision_m` de
  `marcajes` debe mantener las pruebas actuales, que insertan marcajes sin
  esa columna.

### 5.3 PDF

- Archivo: `pdf_report.py`. Agregar `_bloque_sucesos()` y las llamadas en
  `generar_reporte_dia()` (después de notas y antes de `_bloque_recibos`) y
  en `generar_reporte_periodo()` (mismo lugar dentro del bucle de visitas).
- Consultas: `db.sucesos_por_visita([v["id"] for v in visitas])` una vez por
  conjunto; las fotos se piden con `db.obtener_imagen_suceso()` solo al
  dibujarlas.
- No cambia el resumen de comprobantes (`_resumen_recibos(), 195-206`), ni
  la tabla de período, ni el bloque de recorrido.
- Riesgo de tamaño: las fotos de sucesos suman páginas. Se usan comprimidas
  igual que los comprobantes y a ancho reducido. Si el dueño prefiere un PDF
  más liviano, se puede mostrar solo texto en el reporte por período y fotos
  en el diario; no se propone de entrada.
- No se toca el bloque de jornada ni el de recibos.

### 5.4 Archivos que tocaría la implementación

| Archivo | Cambio |
|---|---|
| `database.py` | Tablas nuevas en `ESQUEMA`; `_TABLAS_CON_ID`; `crear_suceso`, `listar_sucesos`, `sucesos_por_visita`, `obtener_imagen_suceso`; `registrar_visita()` con `llegada_id` opcional; (si se aprueba) `marcajes.precision_m` en `ESQUEMA` y `_COLUMNAS_NUEVAS`, y `registrar_marcaje()`/`_puntos_del_dia()` con precisión |
| `app.py` | Hilo en el expander de cada visita; sección de visitas anteriores del merchandiser; hilo + alta en Reportes del admin; quitar GPS del alta de visita; usar `llegada_id`; formulario anclado a la llegada; (si se aprueba) estados de botones y frescura del GPS |
| `pdf_report.py` | `_bloque_sucesos()` y llamadas en día y período |
| `tests/test_sucesos.py` | Pruebas nuevas (unidad, PDF, permisos, cascada) |
| `tests/test_millas.py`, `tests/test_marcajes.py`, `tests/test_postgres.py` | Casos nuevos del flujo y Postgres |
| `deploy_cloud/app.py`, `deploy_cloud/database.py`, `deploy_cloud/pdf_report.py` | Copia de los archivos publicados |
| `docs/` | Este documento; actualizar `BLOQUE5_mejoras.md` si cambia una decisión |
| `migrar_a_postgres.py` | Opcional: agregar tablas nuevas a `TABLAS` si se usa para migrar datos locales |

### 5.5 Esfuerzo aproximado

| Tarea | Horas (orden de magnitud) |
|---|---|
| Esquema + API de sucesos (con permisos y fotos) | 3-4 h |
| UI merchandiser: hilo en visitas de hoy + visitas anteriores | 4-5 h |
| UI admin: hilo y alta en Reportes | 2 h |
| PDF día y período + pruebas de PDF | 2 h |
| Flujo llegada → visita (heredar ubicación, anclar tienda, quitar GPS del form) | 3-4 h |
| Endurecer pedido 2 (frescura del GPS y `precision_m`) — opcional | 3-4 h |
| Pruebas nuevas SQLite + Postgres | 4-5 h |
| Sincronizar `deploy_cloud` y verificación manual en el celular | 1 h |
| **Total del núcleo (sin las ideas de la sección 4)** | **≈ 22-27 h (2,5 a 3 jornadas)** |

Las ideas A/B/C de la sección 4 no están incluidas: A 1-2 h, B 2-3 h,
C 2-3 h. El endurecimiento del pedido 2 también se puede separar del núcleo;
sin él, el total baja a unas 2 jornadas.

### 5.6 Orden sugerido

1. **Pedido 3 + idea A** (llegada → visita): es el cambio más chico con más
   efecto en el flujo diario y deja de haber dos ubicaciones para la tienda.
2. **Pedido 1** (hilo): tablas, API, UI y PDF.
3. **Pedido 2, endurecimiento** (frescura y precisión): especial para el pago.
4. **Ideas B y C**, si el dueño las quiere.

---

## 6. Riesgos y objeciones

| # | Riesgo / objeción | Por qué importa | Mitigación / decisión propuesta |
|---|---|---|---|
| R1 | **El hilo solo-agregar no permite corregir errores.** | Un comentario equivocado queda para siempre en el PDF. | Es deliberado: es prueba. Se corrige agregando otro suceso. Hay que comunicarlo en la UI. Si el dueño necesita editar, sería un cambio de política (y habría que auditar quién editó). |
| R2 | **Los comentarios no son prueba de entrega.** | El dueño podría pensar que un suceso reemplaza un comprobante. | El pago sigue dependiendo de la visita confirmada por comprobante (bloque 2). El hilo es explicativo y de seguimiento; no cambia `_resumen_recibos()` ni la regla de confirmación. Dejarlo claro en la presentación. |
| R3 | **GPS "pegajoso" en el pedido 2.** | El clock out puede guardar el punto del clock in si no se volvió a tocar el botón de ubicación; las millas del último tramo y la "última ubicación" quedan mal. | Sección 3.4: captura nueva por acción (opción A) o al menos aviso y registro de hora; probar en el celular. No se puede resolver solo con la base. |
| R4 | **Orden de ruta vs orden cronológico.** El botón "Llegué" identifica la tienda por su posición en la ruta (`app.py:1426-1427`, `1439`, `1530-1534`) y `_puntos_del_dia()` ordena las llegadas por `l.orden` (`database.py:1615-1619`), no por `momento`. `_punto_anterior()` también usa `orden < orden` (1496-1499). | Si se visitan tiendas fuera de orden, la llegada se asigna a la tienda equivocada, el vínculo con la visita no aparece y/o el orden de los tramos de millas no es el real. Afecta directamente el pago. | Decisión necesaria antes de "flujo continuo": (a) operar estrictamente en orden de ruta y hacer que el botón muestre la tienda y bloquee el formulario a esa tienda (lo propuesto); o (b) cambio separado y probado para ordenar puntos por `momento` y elegir la tienda de la llegada; no mezclarlo con este bloque sin acuerdo. |
| R5 | **Doble toque en "Llegué".** `registrar_llegada()` actualiza `momento`, `lat`, `lon` y `precision_m` de la llegada existente, pero si ya estaba medida **no recalcula** `millas_ruta` (1542-1566). | El punto guardado puede no corresponder al tramo congelado: el dato deja de ser defendible. Si la visita ya copió la ubicación, quedan dos ubicaciones distintas para la misma tienda. | Para este bloque: no ofrecer "Llegué" de nuevo para una tienda ya vinculada; si se aprueba, extender la regla a toda llegada ya medida (un segundo toque solo devuelve la existente). No cambiar el cálculo congelado. Hay que decidir y probar; el test actual `test_llegada_duplicada_actualiza_la_anterior` cubre el doble toque antes de medir. |
| R6 | **Un reporte de un período pasado puede cambiar** si se agregan sucesos después. | El dueño cobra con base en el reporte; un PDF viejo descargado no cambia, pero regenerarlo sí. | Aceptar: el hilo es seguimiento y cada suceso lleva su fecha. El PDF descargado es la instantánea. Si el dueño necesita inmutabilidad, habría que "cerrar" reportes (fuera de alcance). |
| R7 | **Tamaño de la base y del PDF** por fotos en sucesos. | Fotos sin comprimir engordan la base y los PDF. | Reutilizar `comprimir_recibo()` (1000 px, q75); nunca devolver bytes en listados; mostrar miniaturas; en el PDF, ancho reducido. El modelo admite varias fotos por suceso; si se quiere, limitar en la UI (p. ej. 3). |
| R8 | **Texto libre con caracteres que el PDF no soporta.** | Un emoji puede hacer fallar `multi_cell` con Helvetica. | Filtrar/reemplazar lo no Latin-1 en `_bloque_sucesos()`; el texto en pantalla se muestra tal cual. Es el mismo riesgo que ya tiene `notas`. |
| R9 | **Permisos solo del lado de la API/UI.** El archivo SQLite local no está cifrado ni tiene control de acceso propio. | Cualquiera con el archivo puede leer los sucesos. | Es el modelo actual del proyecto (SQLite local y Supabase). No cambia con este bloque. La validación de autor en `crear_suceso()` evita escrituras de otros usuarios desde la app; el acceso al archivo queda fuera de alcance. |
| R10 | **Dos despliegues (raíz y `deploy_cloud`) y script de migración incompleto.** | Se puede implementar en la raíz y no en la nube, o creer que `migrar_a_postgres.py` copia todo. | Ver 5.1: copiar app/database/pdf_report/imagenes a `deploy_cloud/`; la lista `TABLAS` del script no incluye las tablas nuevas. Verificar en Supabase que las tablas aparecen solas tras el primer uso. |
| R11 | **Alcance creciente.** Hay tres pedidos + ideas A/B/C + endurecimiento. | Se demora lo que el dueño pidió. | Priorizar 3+A, luego 1, luego endurecimiento 2; B y C aparte. El hilo (pedido 1) es lo único que exige tablas y UI nueva grande; el resto es acotado. |

**Objeciones esperadas y respuesta corta:**

- *¿Por qué no usar `visitas.notas` para todo?* Porque es un solo texto, sin
  autor, sin fecha y sin historial; no permite "hilo" ni comentarios
  posteriores. Se conserva como nota original.
- *¿Por qué una tabla de fotos separada y no una columna?* Porque un suceso
  puede tener 0..n fotos, y así se respeta el orden y no se traen bytes en
  los listados; es el patrón que ya usan comprobantes y créditos.
- *¿Por qué no se guarda la ubicación de la tienda solo en `llegadas` y se
  elimina `visitas.lat/lon`?* Se puede a futuro, pero eliminar columnas con
  datos históricos es riesgoso; se mantienen y se copian desde la llegada.
  La llegada sigue siendo la fuente primaria.
- *¿Por qué no bloquear la visita sin llegada?* Porque una tienda cerrada, un
  olvido o una excepción no deben hacer perder la nota; se avisa y queda
  registrado "sin ubicación". La excepción se ve en el reporte.

### Decisiones que conviene confirmar con el dueño antes de implementar

1. El hilo es **solo-agregar** (sin editar/borrar), incluso para Admin.
2. Un suceso **siempre lleva texto**; no se permiten sucesos solo-foto.
3. Los sucesos agregados después **sí** aparecen en reportes de períodos
   anteriores (con su fecha).
4. El flujo normal exige **clock in → llegué → visita → clock out**; la UI
   oculta "Llegué" sin clock in o con el día cerrado. ¿Se quiere que el
   sistema lo *bloquee* también en la API, o solo en la pantalla?
5. ¿Se aprueba el endurecimiento del pedido 2 (captura nueva de GPS por
   acción y `precision_m` en `marcajes`)?
6. ¿Se implementa la idea A (llegada que precarga la visita) en este mismo
   bloque? Se recomienda que sí; es lo que hace el flujo "continuo".
