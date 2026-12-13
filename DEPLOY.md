# Cómo publicar GLCD TEXAS TIME MANAGEMENT en Streamlit Community Cloud

Esta guía es para publicar la app gratis (sin tarjeta) y usarla desde el
teléfono, sin depender de la notebook encendida. Toma unos 15 minutos la
primera vez.

La carpeta que se publica es **esta** (`deploy_cloud`): lo que está acá
adentro es lo que va al repositorio. No subas la carpeta del proyecto
completa.

---

## Antes de empezar: lo que necesitás

- Una cuenta de **GitHub** gratis (https://github.com/signup).
- Una cuenta en **Streamlit Community Cloud**: se entra con la misma
  cuenta de GitHub en https://share.streamlit.io (no hay que registrarse
  aparte ni poner tarjeta).
- Una **contraseña larga** para el administrador `luis` (por ejemplo 16
  caracteres con mayúsculas, números y símbolos). No la compartas por
  WhatsApp; va a ir en los *Secrets* de Streamlit.

---

## Paso 1 — Crear el repositorio en GitHub

1. Entrá a https://github.com y tocá el **+** de arriba a la derecha →
   **New repository**.
2. Nombre: `merch-texas` (o el que quieras).
3. Visibilidad: **Private** (recomendado) o **Public**.
   - *Private*: nadie ve el código. Para usarlo en Streamlit hay que
     autorizar la app de Streamlit en GitHub (el propio Streamlit te
     guía en el paso 3).
   - *Public*: cualquiera puede ver el código. La contraseña **no** va
     en el código, va en los Secrets (paso 3), así que tampoco se filtra.
4. **No** marques "Add a README file" (ya tenemos uno).
5. Tocá **Create repository**.

## Paso 2 — Subir los 10 archivos

En la página del repositorio recién creado: **Add file** →
**Upload files**, arrastrá **el contenido** de la carpeta
`deploy_cloud` (no la carpeta, los archivos de adentro). Estos son los
que la app necesita para funcionar:

```
app.py
database.py
pdf_report.py
imagenes.py
importar_rutas.py
fechas.py
requirements.txt
README.md
DEPLOY.md                   <-- esta misma guía (opcional, pero conviene)
.gitignore
.streamlit/config.toml      <-- esta va DENTRO de una carpeta .streamlit
```

Después tocá **Commit changes**.

> **Ojo con `.streamlit/config.toml`**: el selector de archivos de
> Windows/OneDrive no siempre muestra la carpeta `.streamlit` (empieza con
> punto). Si no aparece, creala desde GitHub:
> **Add file → Create new file**, escribí en el nombre
> `.streamlit/config.toml` (con la barra crea la carpeta sola) y pegá el
> contenido del archivo local.

Resultado: en la raíz del repositorio tienen que verse `app.py`,
`requirements.txt` y una carpeta `.streamlit`. No tiene que haber
ninguna base de datos, ninguna carpeta `data/` ni `media/`, ni
`.streamlit/secrets.toml` (la contraseña va en el paso 3).

## Paso 3 — Conectar la app en Streamlit Community Cloud

1. Entrá a https://share.streamlit.io y tocá **Sign in with GitHub**
   (autorizá el acceso a tu cuenta).
2. Tocá **Create app** (en algunas versiones dice **New app**; arriba a
   la derecha) y elegí **Deploy a public app from GitHub**.
3. Completá:
   - **Repository**: `tu-usuario/merch-texas`
   - **Branch**: `main`
   - **Main file path**: `app.py`
   - Si el repositorio es privado, primero tocá **Authorize Streamlit**
     y elegí ese repositorio.
4. Abrí **Advanced settings…** y en el cuadro **Secrets** pegá:

   ```toml
   MERCH_ADMIN_PASSWORD = "aca-va-tu-clave-larga"
   # Opcional: para que los datos duren y se compartan con la laptop.
   DATABASE_URL = "postgresql://usuario:clave@host:5432/postgres"
   ```

   (con las comillas, tal cual). `MERCH_ADMIN_PASSWORD` se usa **una sola
   vez**: cuando la base está vacía, la app crea el usuario `luis` con esa
   contraseña. Si no ponés el secreto, la app arranca pero no hay nadie
   que pueda entrar.

   **`DATABASE_URL` es opcional**: si está, la app guarda todo en
   Supabase (Postgres) en vez de SQLite. Sin esa línea la app usa el
   disco del servidor, que es temporal (ver la advertencia más abajo).
   La URL exacta está en el archivo `.env.local` de la laptop y **no se
   sube a GitHub**: se pega sólo acá, en Secrets.
5. Tocá **Deploy**. La primera vez tarda 2–5 minutos porque instala las
   librerías (`requirements.txt`). Vas a ver los logs.

## Paso 4 — La URL y el primer ingreso

Cuando termina, la app queda en:

```
https://<nombre-que-elegiste>.streamlit.app
```

(Si no elegiste nombre, Streamlit inventa uno parecido al del
repositorio; lo podés cambiar después en **Manage app → Settings**.)

Entrá desde el teléfono y logueate con:

- **Usuario**: `luis`
- **Contraseña**: la del secreto `MERCH_ADMIN_PASSWORD`.

Desde el panel de administración ya podés crear los usuarios
merchandisers y cargar la ruta del día.

> **Tip para el teléfono**: abrí la URL en Chrome/Safari y usá
> "Agregar a pantalla de inicio" para que quede como una app.

> **GPS**: el check in/out con ubicación necesita HTTPS y permiso de
> ubicación. `https://….streamlit.app` ya es HTTPS, así que funciona.
> Cuando el teléfono pregunte "¿Permitir ubicación?", hay que aceptar;
> si se rechaza, la app pide el permiso de nuevo al tocar el botón.

---

## ⚠️ Advertencia importante: el disco del servidor es TEMPORAL

Streamlit Community Cloud es gratis y **el disco no se guarda**: la app
corre en un contenedor que se reinicia.

**Cuándo se borran los datos** (se pierde todo lo cargado):

- cuando la app se reinicia sola por inactividad (el plan gratuito la
  duerme después de un rato sin uso y se despierta al primer acceso),
- cuando hacés **Manage app → Reboot app**,
- cuando hacés un cambio en el repositorio y la app se vuelve a
  desplegar.

### Si pusiste `DATABASE_URL` (Supabase): los datos NO se pierden

Con la línea `DATABASE_URL` en los Secrets, la app guarda en Supabase y
todo esto **sobrevive** a los reinicios:

- usuarios, contraseñas, rutas del día, tiendas, visitas, marcajes,
  incidencias y los reportes que se arman con eso.
- La laptop y el teléfono ven **los mismos datos** (la laptop también
  usa Supabase cuando tiene `DATABASE_URL` en su `.env.local`).

Los **comprobantes de entrega** ya no son un problema: desde el bloque 2
se guardan **dentro de la base** (columna binaria), así que viajan con
los datos y entran en el respaldo.

Lo único que sigue viviendo en el disco temporal del servidor son **las
fotos de las incidencias** (`media/`): después de un reinicio la
incidencia sigue en la base pero la foto ya no se puede abrir (el
reporte la omite, no rompe).

### Si NO pusiste `DATABASE_URL`

La app usa SQLite dentro del servidor, que es temporal:

- El login sigue funcionando con `luis` y la misma contraseña del
  secreto (la app vuelve a crear ese administrador solo, porque la base
  está vacía).
- Los **usuarios** que había creado el administrador desaparecen: en
  Usuarios queda únicamente `luis`.
- La **ruta del día**, las **visitas**, los **marcajes** y las
  **incidencias** de días anteriores no están: los KPIs vuelven a cero.
- Los **reportes PDF** salen vacíos y las fotos no existen.

**Qué hacer mientras sea gratis**: guardar los reportes PDF que
necesites conservar (el PDF se descarga al teléfono, ahí sí queda). Para
que los datos duren, configurá `DATABASE_URL` (Supabase) como se explica
arriba.

### Cómo pasar los datos de la laptop a Supabase (una sola vez)

En la laptop, con `DATABASE_URL` cargada en `.env.local`:

```
.\.venv\Scripts\python.exe migrar_a_postgres.py --simular
.\.venv\Scripts\python.exe migrar_a_postgres.py
```

El primero sólo cuenta; el segundo copia usuarios, rutas, tiendas,
visitas, incidencias y marcajes. Lee `data/merchandising.db` **en sólo
lectura** (no lo modifica) y se puede volver a correr sin duplicar nada.

> **Ojo con el usuario `luis`**: si la nube ya arrancó alguna vez, en
> Supabase hay un `luis` creado con `MERCH_ADMIN_PASSWORD`. La migración
> conserva los ids, así que el `luis` de la laptop (id 1) **reemplaza**
> al de la nube: después de migrar, en el teléfono hay que entrar con la
> contraseña que usás en la laptop. Los demás usuarios de la laptop
> (merchandisers, otros admins) se agregan con sus mismas claves.

---

## Problemas frecuentes

| Qué ves | Qué hacer |
|---|---|
| La app tarda ~30 s en abrir | Estaba dormida; se despierta sola con el primer acceso. |
| "Oh no. Error running app" | **Manage app → Logs** y mirá la última línea roja. Casi siempre es `requirements.txt`. |
| El login dice "Usuario o contraseña incorrectos" | El secreto `MERCH_ADMIN_PASSWORD` no estaba puesto cuando arrancó la app, o cambiaste el secreto sin reiniciar la base. Reiniciala: **Manage app → Reboot app** (vuelve a sembrar `luis` con el secreto actual). |
| El botón de ubicación no hace nada | Revisá que el navegador tenga permiso de ubicación para `streamlit.app` y que sea HTTPS. |
| La base tiene un usuario `luis` con una contraseña vieja | Cambiaste el secreto pero la base no estaba vacía: el secreto solo se usa cuando no hay ningún usuario. **Reboot app**. |
| Subí `data/merchandising.db` sin querer | Borralo del repositorio: la app crea la base sola. Un `.gitignore` ya lo excluye. |
| Con `DATABASE_URL`: "connection refused", "password authentication failed" o timeout | Revisá que la URL esté completa en **Secrets** (con `?sslmode=require` si la copiaste de Supabase) y que el proyecto de Supabase no esté pausado. Después **Reboot app**. |
| Con `DATABASE_URL`: la app tarda varios segundos por pantalla | Cada consulta cruza internet (~160 ms). Es normal en el plan gratuito; con muchos usuarios conviene la URL del *pooler* de Supabase (puerto 6543). |

## Cambiar la app después

Editá el archivo en GitHub (**Code → archivo → lápiz → Commit**) y, si
no se redespliega sola, **Manage app → Reboot app**. Sin `DATABASE_URL`,
cada redespliegue borra los datos locales; con `DATABASE_URL` los datos
quedan en Supabase.

## Lo que se verificó antes de entregar esta carpeta

- `streamlit run app.py` desde esta carpeta: servidor arriba, `/_stcore/health` = `ok`, `/` responde 200.
- Arranque en frío (sin `data/` ni `media/`): la app crea las carpetas sola, siembra el admin `luis` desde `MERCH_ADMIN_PASSWORD` y el login funciona.
- No hay rutas de Windows ni uso de `%TEMP%` en el código; la base y las fotos quedan dentro de la carpeta de la app.
- No hay contraseñas en el código ni archivo `secrets.toml` en esta carpeta.
- La misma app corre con Postgres: las pruebas `tests/test_postgres.py` crean un esquema temporal en Supabase, ejercitan usuarios/rutas/visitas/incidencias/marcajes/reportes y lo borran; las pruebas de SQLite siguen pasando. `psycopg` está en `requirements.txt`.
