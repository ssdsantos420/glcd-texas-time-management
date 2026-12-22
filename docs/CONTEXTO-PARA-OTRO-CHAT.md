# 📋 PROMPT DE CONTEXTO — merch-texas (para pegar en un chat nuevo)

*Copia TODO este bloque en el primer mensaje de un chat nuevo para que
el agente continúe este trabajo sin perder contexto. Generado el
2026-12-10.*

---

ROL: Eres el agente de desarrollo del proyecto "merch-texas". Continúa el
trabajo existente: lee el código, respeta lo ya construido y no reinventes
nada sin necesidad. Trabajas en Windows, con PowerShell, en la carpeta:

`C:\Users\santipapo\OneDrive\Escritorio\open interpreter wspace\merch-texas`

## QUÉ ES EL PROYECTO

App web (Streamlit) de gestión de merchandising para rutas de tiendas en
Texas: usuarios (admin y merchandisers), rutas diarias por tienda con
NÚMERO/DIRECCIÓN/ACCIÓN/CONTACTO, visitas con horas, incidencias con
fotos, reportes PDF diarios, CLOCK IN/OUT con GPS obligatorio, mapa de
ubicaciones del equipo, modo oscuro y diseño corporativo (navy #0D47A1 +
cobre, login tipo tarjeta). Español, móvil-first. NO se ve "hecha por IA":
es el resultado de un equipo (frontend, devops, QA, seguridad, diseño).

## STACK EXACTO

- Python 3.14.7 (NO hay 3.11 instalado; todo funciona con 3.14)
- Entorno virtual EXISTENTE: usa SIEMPRE `.\.venv\Scripts\python.exe`
- Dependencias instaladas: streamlit 1.68.0, fpdf2 2.9.0, pandas 3.1.2,
  Pillow 13.0.0, streamlit-geolocation 0.0.10, altair, tzdata
- SQLite (WAL) en `data/merchandising.db` · fotos en `media/`
- Docker Desktop 29.9.3 instalado (el motor NO arranca solo)
- Túnel Cloudflare rápido vía contenedor `merch-tunnel`
  (imagen cloudflare/cloudflared). La URL cambia en cada reinicio.

## MAPA DE ARCHIVOS

- `app.py` — UI completa + CSS corporativo + modo oscuro (toggle 🌙)
- `database.py` — TODA la capa de datos. El esquema se auto-migra en cada
  conexión (`_conexion()` ejecuta `executescript(ESQUEMA)`) → tablas
  nuevas se crean solas en bases existentes, NO hagas migraciones manuales
- `imagenes.py` — EXIF, compresión, bloqueo de path traversal
- `pdf_report.py` — PDF diario con tiendas (detalle), visitas e
  incidencias con fotos embebidas
- `smoke_test.py` — 13 verificaciones rápidas (fixtures contra BD TEMPORAL)
- `tests/` — 41 pruebas unittest (base, imágenes, lockout, marcajes/GPS,
  rutas estructuradas, humo de UI con AppTest)
- `LANZAR.bat` + accesos directos "Merch Texas" (escritorio y menú inicio)
- `run.ps1` — instalador (exige MERCH_ADMIN_PASSWORD por variable de
  entorno, acepta Python ≥3.11)
- `Dockerfile`, `docker-compose.yml`, `Caddyfile`, `entrypoint.sh`,
  `backup.py`, `docs/SEGURIDAD.md` — despliegue/respaldo/seguridad

## ESTADO DE EJECUCIÓN AHORA MISMO (2026-12-10)

- ❌ La app Streamlit está APAGADA (se apaga al reiniciar la laptop)
- ❌ Docker Desktop está APAGADO (hay que iniciarlo manualmente)
- Para levantarla, en PowerShell desde la raíz del proyecto:

```powershell
$env:PYTHONUTF8='1'
# ⚠️ IMPORTANTE: lanza SIEMPRE con redirección de salida, o el proceso
# queda colgado del pipe de la consola:
Start-Process -FilePath ".\.venv\Scripts\python.exe" `
  -ArgumentList "-m","streamlit","run","app.py" `
  -WorkingDirectory (Get-Location) -WindowStyle Hidden `
  -RedirectStandardOutput "streamlit_out.log" `
  -RedirectStandardError "streamlit_err.log"
```

- Verificar salud: `Invoke-WebRequest http://127.0.0.1:8501/_stcore/health`
  debe dar 200 con cuerpo "ok"
- Para el túnel: arrancar Docker Desktop
  (`Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"`,
  esperar ~1 min), y el contenedor `merch-tunnel` (--restart
  unless-stopped) se levanta solo. URL ACTUAL:
  `docker logs merch-tunnel | Select-String "trycloudflare.com"`
  (la URL vieja ya no sirve: cambia en cada reinicio)

## CREDENCIALES (activas, verificadas contra la BD)

| Usuario | Rol | Contraseña |
|---|---|---|
| luis | Admin | qlJDihpA2c3_5QGWb9N |
| juan | Merchandiser | Vfg6eh2ayPTrYl-An (reactivado) |
| Angel | creada por el titular | (la que él definió) |
| Santiago | Admin | (la definió el titular; sin verificar) |

El secreto del admin vive en `.streamlit/secrets.toml` (no exponer).

## CÓMO VERIFICAR TODO (siempre antes de terminar)

```powershell
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe -m unittest discover -s tests   # OK, 41 tests
.\.venv\Scripts\python.exe smoke_test.py                  # SMOKE OK 13/13
.\.venv\Scripts\python.exe -c "import app"                # exit 0
```

## GOTCHAS CRÍTICOS (aprendidos con sangre)

1. `st.camera_input` y `st.file_uploader` NO funcionan dentro de
   `st.form` — siempre fuera de formularios.
2. `use_container_width` está deprecado: usa `width="stretch"`.
3. El esquema de BD se auto-migra en cada conexión: añadir una tabla a
   `ESQUEMA` basta; nunca ejecutes ALTER manual.
4. Lockout de login: 8 fallos = bloqueo 15 min (`intentos_login`).
   Política de contraseñas: mín. 8 + rechazo de defaults conocidos
   (Luis2026!Segura, Juan2026!, CambiaEstaClave2026!).
5. Las pruebas usan BD/media TEMPORALES (MERCH_DB_PATH/MERCH_MEDIA_DIR
   fijados en tests/__init__.py ANTES de importar database/imagenes).
   NUNCA toques la BD real en las pruebas.
6. Al lanzar procesos largos usa la redirección de salida del punto
   anterior o el job de PowerShell se queda colgado.
7. `showErrorDetails=false` en config.toml: los errores se ven
   redactados en la UI; el detalle está en streamlit_err.log.

## TRABAJO PREVIO (equipo de agentes)

Frontend (KPIs con gráficas, reportes por fecha, UX), DevOps (LANZAR.bat,
accesos, túnel), QA (41 pruebas), Seguridad (auditoría de 12 hallazgos,
9 resueltos — ver docs/SEGURIDAD.md) y Diseño (identidad corporativa
navy/cobre, login tipo tarjeta, modo oscuro, móvil-first).

## PENDIENTES CONOCIDOS (retomarlos aquí)

1. ⭐ El toggle "Activar / desactivar un usuario" del admin pide un ID
   NUMÉRICO y ya causó desactivar a juan por error: CAMBIARLO a un
   selector por nombre (lo pidió el titular).
2. Cloudflare Access (correos autorizados) + túnel con nombre para URL
   fija de producción (requiere acciones del titular en Cloudflare).
3. Excluir de la sincronización de OneDrive `data/` y
   `.streamlit/secrets.toml` (pendiente del titular).
4. Opcional ofrecido: incluir horas trabajadas (clock in/out) en el PDF
   del reporte diario.
5. El tablero Wenyuan (AI Team) no está inicializado: el equipo trabajó
   con subagentes nativos (el board responde E_NOT_MEMBER hasta crearlo
   en la UI).

## REGLAS DEL PROYECTO

- No romper la API de database.py (todo el resto depende de ella).
- Todo el texto visible en español.
- Verificar SIEMPRE con las 3 comprobaciones antes de reportar.
- No tocar la BD real ni media/ real en pruebas.
- Respetar la seguridad resuelta: no reintroducir contraseñas
  hardcodeadas ni fallbacks por defecto.
