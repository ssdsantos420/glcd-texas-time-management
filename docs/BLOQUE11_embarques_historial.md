# Bloque 11 — Embarques GLCD (lectura) + comentarios + historial de tienda

Estado: **especificación cerrada con el dueño; en implementación.**

## Decisiones del dueño
- Ver **pedidos y facturas** de su sistema de seguimiento dentro de NUESTRA app.
- Crear **comentarios sobre esos pedidos** (como incidencias) en nuestra app.
- **Nada se le responde a la página de GLCD**: integración de solo lectura.
- **Historial por tienda**: todo lo que pasó en cada tienda visitada, acumulado.

## Fuente de datos
- Página pública: `https://docs-glcd.glcdcorporation.workers.dev/tx/track-<CODIGO>/`
  (URL completa en `.env.local` y Secretos de Streamlit como
  `MERCH_GLCD_TRACK_URL`; el repo es público y NO debe llevar el código).
- Los datos vienen dentro del HTML en `const D={...}`: `D.rows` (265 órdenes)
  con: id/tienda, city, state, zip, street, banner, grupo, prio, est
  (Entregada/En camino/Por enviar/Excepción UPS), nCajas, cajasConf, ent,
  fUlt, fEnvio, fEntrega, upsSt, inv (factura), adicional, lat, lon, exc y
  cajas (lista con trackings de UPS).
- No hay API JSON ni autenticación: GET simple con User-Agent. Si la red
  falla, la app muestra un aviso y sigue funcionando.

## Tablas nuevas

**`embarques`** (espejo de D.rows, upsert por orden_id):
`orden_id` (TEXT UNIQUE), `tienda`, `city`, `state`, `zip`, `street`,
`banner`, `grupo`, `prio`, `est`, `n_cajas`, `cajas_conf`, `ent`, `f_ultimo`,
`f_envio`, `f_entrega`, `ups_st`, `inv`, `adicional`, `exc` (JSON), `cajas`
(JSON), `activo` (0/1), `consultado` (ISO).

**`comentarios_embarque`**:
`id`, `orden_id`, `usuario_id`, `tipo` (`comentario`|`incidencia`), `texto`,
`resuelta` (0/1), `momento`.

Reglas:
- Re-sincronizar NUNCA borra filas: hace upsert y marca `activo=0` las que
  desaparecieron del origen, para no perder comentarios.
- "Última actualización" = MAX(consultado).

## Importador (`glcd_track.py`)
- `extraer_filas(html)` → parsea `const D=` (tolerante a cola JS) y devuelve
  las filas.
- `sincronizar_embarques(url=None, timeout=15)` → GET + parse + guardado;
  devuelve resumen {ordenes, agregados, actualizados}. Agregar `requests` a
  `requirements.txt`.
- Botón del admin **"Actualizar desde GLCD"** con fecha de última consulta.

## Vistas
- **Admin** (pestaña Reportes o propia): filtros por estatus y ciudad,
  expander por orden con factura, cajas + links a UPS, comentarios y form
  para comentar.
- **Merch**: "Pedidos de la tienda": escribe el número de tienda y ve las
  órdenes de esa tienda, con sus comentarios; puede agregar comentarios.
- Cualquiera comenta; el admin marca incidencias como resueltas. Nada sale.

## Historial de tienda
- Vista "Historial de tienda": dado el número de tienda, muestra todas las
  visitas (fecha, hora, estado) con productos (visita_productos), acuerdos,
  tareas, incidencias, créditos, novedades y comentarios de embarques de esa
  tienda, en orden descendente.
- Admin: buscador por número. Merch: desde su visita.
- Depende de completar la ficha de visita del bloque 7 (los datos ya se
  guardan en las tablas de visita_*).

## Medidor de incidencias de embarques (pedido del dueño)

La mercancía llega mal a las tiendas y hay que medirlo. Panel del admin con:

- **Tarjetas**: total de órdenes, entregadas, en camino, por enviar, con
  excepción UPS, con incidencias abiertas (comentarios tipo `incidencia`
  sin resolver).
- **Tabla de tiendas afectadas**: por tienda, cuántas órdenes con excepción
  UPS o con incidencia abierta, ordenada de peor a mejor.
- **Semáforo por orden**: excepción UPS = rojo, incidencia abierta = ámbar,
  resto = normal.
- Fuentes: `embarques.est` ("Excepción UPS"), `embarques.exc`, y
  `comentarios_embarque` tipo `incidencia` con `resuelta=0`. No inventa
  métricas: cuenta lo que está.

## Pruebas obligatorias
1. `extraer_filas` con HTML de ejemplo (con cola JS) → filas correctas.
2. `guardar_embarques` hace upsert y marca activo=0 lo que desapareció, sin
   borrar comentarios.
3. Comentarios: crear, listar, resolver; sobreviven a re-sincronizar.
4. Historial: visitas de una tienda con todos sus datos asociados.
5. Sincronizar con URL inválida devuelve error sin romper la app.
6. SQLite y Postgres; no se rompen las pruebas existentes.
