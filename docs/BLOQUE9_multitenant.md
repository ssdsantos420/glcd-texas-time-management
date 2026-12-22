# Bloque 9 — Vendedores independientes (multi-usuario aislado)

Estado: **modelo cerrado con el dueño; implementación pendiente** (después del
bloque 7 completo y 7.1).

## Decisiones del dueño
- El vendedor independiente usa la MISMA ficha que el merchandiser (visitas,
  horarios, fotos de comprobantes, incidencias, pedidos).
- **Cada vendedor ve solo lo suyo**: sus locales, sus visitas, sus pedidos,
  sus fotos. Nada del dueño ni de otros vendedores.
- **Los administradores aprueban las ventas finales** (el Sr. Luis, y el
  dueño como admin). Un pedido de un vendedor no vale hasta aprobación.
- Catálogo: empiezan con el de GLCD; catálogos propios quedan para después.

## Roles
- `admin` (dueño + Sr. Luis): ve todo, aprueba y rechaza pedidos, crea
  vendedores.
- `merchandiser`: como hoy, rutas GLCD propias.
- `vendedor` (nuevo): ficha igual que merchandiser, datos aislados, pedidos
  sujetos a aprobación.

## Modelo de datos
- `usuarios.rol` admite `vendedor`.
- `locales` (del bloque 8) gana:
  - `responsable_id` → el vendedor/merchandiser dueño del local (nulo = del
    dueño/GLCD).
  - `canal` → `cvs` / `independiente`.
- `ordenes.estado` pasa a: `borrador → enviada → aprobada | rechazada →
  entregada`. Solo `admin` puede pasar a aprobada/rechazada. Guardar quién
  aprobó y cuándo (`aprobada_por`, `aprobada_en`).

## Aislamiento (regla de oro)
- Toda consulta de un `vendedor` se filtra por `responsable_id = su id`:
  locales, visitas, llegadas, fotos, pedidos, gastos.
- Un `merchandiser` sigue viendo solo sus rutas/marcajes (como hoy).
- Un `admin` ve todo.
- El aislamiento se aplica en la capa de datos (no solo en la interfaz):
  las funciones nuevas de consulta reciben el `usuario` de la sesión y
  filtran antes de devolver.
- Un vendedor no puede ver el reporte de otro ni del dueño.

## Qué NO entra todavía
- Catálogos por vendedor, precios distintos, comisiones, cobranza.

## Pruebas obligatorias
1. Un vendedor con dos locales solo ve los suyos en listados y reportes.
2. Un vendedor no puede consultar visitas/pedidos de otro.
3. Un pedido enviado no se puede aprobar por un vendedor; un admin sí.
4. Rechazar un pedido guarda quién y cuándo.
5. Un admin ve los locales de todos.
6. No se rompen las pruebas existentes; SQLite y Postgres.
