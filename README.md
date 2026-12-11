# GLCD TEXAS TIME MANAGEMENT

App de control de jornada y merchandising para rutas de tiendas en Texas.

## Qué incluye
- Check in / check out con GPS obligatorio
- Rutas del día por tienda (número, dirección, acción, contacto)
- Importación de rutas pegadas desde WhatsApp
- Incidencias con foto
- Reportes PDF de un día o de un período

## Despliegue en Streamlit Community Cloud
Guía paso a paso (crear el repositorio, subir los archivos, cargar el
secreto y qué pasa cuando el servidor borra los datos):
[DEPLOY.md](DEPLOY.md).

Resumen:
1. Conectar este repositorio.
2. Main file: `app.py`
3. En *Secrets*, agregar: `MERCH_ADMIN_PASSWORD = "una-clave-larga"`
   Se usa una sola vez para crear el administrador cuando la base arranca vacía.

## Aviso sobre los datos
La base SQLite (`data/merchandising.db`) vive en el disco del servidor.
En los planes gratuitos ese disco es **temporal**: se reinicia al redesplegar.
Para producción hace falta una base externa (Postgres) o un servidor con volumen.
