# GLCD TEXAS TIME MANAGEMENT — guía para trabajar el código

Hola. Si estás leyendo esto sos un asistente (o persona) que va a tocar este
proyecto. Esta guía te dice qué es, cómo se estructura, cómo se prueba y qué
reglas no se pueden romper.

## Qué es la app

Sistema de merchandising y auditoría para GLCD Distro en tiendas CVS de
Texas. Un merchandiser (ruta diaria) registra: clock in/out con GPS, llegadas
y millas, visitas con comprobantes (fotos POD), créditos, sucesos, gastos del
día y notas rápidas. El administrador ve todo, genera PDFs de reporte (día y
período) y texto para WhatsApp. Los datos viven en Supabase (Postgres) con
fallback a SQLite local.

Stack: **Streamlit 1.68, Python 3.14, SQLite/Postgres, pypdfium2 (solo para
leer PDFs en pruebas), Pillow, fpdf2.** Sin frameworks JS: la voz usa un
componente propio (`componentes/microfono`) con la API de reconocimiento del
navegador.

## Estructura

| Archivo | Qué es |
|---|---|
| `app.py` | Toda la interfaz (login, vistas admin/merch, formularios). Archivo grande a propósito: Streamlit mono-archivo. |
| `database.py` | Capa de datos. Un solo esquema SQLite traducido a Postgres en caliente (`_a_postgres`). |
| `pdf_report.py` | PDFs: marca, tarjetas, tablas, pie "Página X de Y". |
| `nl_ligero.py` | Intérprete liviano de texto natural (sin IA externa) para precargar formularios. |
| `imagenes.py` | Compresión y guardado de fotos (recibos, créditos, gastos). |
| `fechas.py` | Zona horaria y utilidades de fecha. |
| `componentes/microfono/` | Componente de dictado por voz (SpeechRecognition del navegador). |
| `catalogo_glcd.csv` | Catálogo semilla (204 productos GLCD con SKU y categoría). |
| `extraer_catalogo.py` | Extrae el catálogo desde el PDF oficial (pypdfium2, por coordenadas). |
| `smoke_test.py` | Prueba rápida de humo. |
| `static/` | Ícono y manifest de la PWA. |
| `.streamlit/` | Tema y configuración. |

**Este repo NO incluye secretos.** La base real se conecta con `DATABASE_URL`
(Postgres de Supabase) que vive en `.env.local` (solo en la máquina local) y
en los Secretos de Streamlit Cloud. Nunca lo comitees.

## Cómo se ejecuta y se prueba

```bash
# correr la app (desde la carpeta raíz del proyecto local, con el venv)
.venv/Scripts/python -m streamlit run app.py

# verificar que importa sin errores
.venv/Scripts/python -c "import app"

# humo
.venv/Scripts/python smoke_test.py

# suite completa (obligatorio antes de cerrar cualquier cambio)
.venv/Scripts/python -m unittest discover -s tests
```

La suite fuerza SQLite temporal (ver `tests/__init__.py`). Todo lo nuevo debe
traer sus pruebas.

## Reglas y convenciones (no negociables)

1. **Nada se guarda sin confirmación humana.** El intérprete y las
   sugerencias solo precargan campos; el usuario confirma.
2. **Nunca se corrige en silencio.** Un producto no reconocido se marca como
   tal; no se mapea a otro por parecido sin avisar.
3. **UI en español**, pensada para celular (botones anchos, poco texto).
4. **Dos motores de base**: todo SQL nuevo va al `ESQUEMA` y lo traduce
   `_a_postgres`. Tablas con id autoincremental se registran en
   `_TABLAS_CON_ID`; columnas nuevas en `_COLUMNAS_NUEVAS` (auto-migración).
   Nunca escribas SQL específico de Postgres a mano salvo en las funciones
   marcadas para eso.
5. **Búsquedas tolerantes**: normalizar sin acentos ni mayúsculas
   (`normalizar_texto`), soporte de alias por producto, y ambigüedad = no
   elegir al azar.
6. **Fotos dentro de la base** (tablas `*_fotos`), comprimidas con
   `imagenes.comprimir_recibo`. No se guardan archivos sueltos.
7. **No romper** la vista de rescate (`_vista_con_rescate`), el cartel de
   estado de la base en el login, `capturar_foto`, `bloque_mi_cuenta` ni la
   protección de visitas duplicadas.
8. **Sin credenciales en código, logs ni commits.** El repo es público.

## Flujo de trabajo (dos carpetas)

- **Runtime local** (fuera de este repo): carpeta del proyecto del usuario,
  con `.env.local`, venv y los logs. Ahí se corren la app y las pruebas.
- **Este repo**: espejo de los archivos de runtime que van a producción.
  Streamlit Cloud despliega de `main`; la laptop del dueño también sirve la
  app por Tailscale.

Cuando edites acá: copiá el archivo de vuelta a la carpeta runtime, corré la
suite ahí, y recién después se commitea y pushea. El responsable de
producción revisa el diff antes de desplegar.

## Backlog y especificaciones

Cada pieza grande tiene su spec en `docs/`:

- `BLOQUE7_expediente.md` — expediente de tienda + reporte automático del día
  (HECHO: ficha de visita en merch y admin, mapeo de no reconocidos y botón
  "Generar reporte del día" con copia y descarga `.txt`).
- `BLOQUE7.1_sesion.md` — "Recordar este dispositivo" (sesión 30 días).
- `BLOQUE8_planograma_ordenes.md` — planograma, auditoría y órdenes con texto
  para WhatsApp.
- `BLOQUE9_multitenant.md` — vendedores independientes aislados, aprobación
  de pedidos por admin.
- `BLOQUE10_gastos_reportes.md` — gastos y reportes de días sin ruta (HECHO).
- Pendiente sin spec: respaldos (ZIP de datos + imágenes + manifiesto sha256).

Estado verificado: 290 pruebas OK, catálogo 204 productos, gastos con voz e
intérprete, notas rápidas con bandeja de pendientes.
