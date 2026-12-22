# Bloque 7.1 — Recordar este dispositivo (sesión persistente)

Estado: **especificación cerrada.** Pedido del dueño: *"quiero que la sesión se
quede abierta en el dispositivo o que el teléfono pueda guardar la clave"*.

## Problema

La sesión de Streamlit vive en memoria del navegador. Si se cierra la pestaña,
el teléfono duerme el navegador o pasa un rato, la app pide entrar de nuevo.
Además, el gestor de contraseñas del teléfono no siempre ofrece guardar la clave
porque Streamlit no usa un formulario HTML tradicional.

## Solución

Casilla **"Recordar este dispositivo"** en el login. Si se marca, se guarda un
token en el navegador por **30 días**; al volver, la app entra directo.

## Modelo de datos

Tabla `sesiones_dispositivo`:
| Campo | Tipo |
|---|---|
| `id` | entero autoincremental (sumar a `_TABLAS_CON_ID`) |
| `usuario_id` | entero, CASCADE al borrar el usuario |
| `token_hash` | texto — SHA-256 del token, nunca el token |
| `creado` | texto ISO |
| `expira` | texto ISO (creado + 30 días) |
| `ultimo_uso` | texto ISO |
| `dispositivo` | texto opcional (User-Agent recortado) |
| `revocado` | entero 0/1 |

## Reglas

- Al marcar la casilla y entrar: crear token aleatorio (`secrets.token_urlsafe(32)`),
  guardar solo su hash, poner la cookie `glcd_sesion` (30 días, `path=/`,
  `SameSite=Lax`).
- Al cargar la app sin `session_state["usuario"]`: leer la cookie, hashear,
  buscar fila no revocada y no vencida, con usuario activo → iniciar sesión y
  actualizar `ultimo_uso`.
- Renovación deslizante: si faltan menos de 15 días para expirar, extender otros
  30 al usarla.
- **Cerrar sesión**: borrar la fila de la cookie y borrarla en el cliente.
- En "Mi cuenta": lista de dispositivos con `ultimo_uso` y botón **Revocar**.
- Si el usuario cambia su contraseña: **revocar todas** las sesiones de ese
  usuario (obligatorio).
- Si el usuario se desactiva: sus sesiones no valen (se valida `activo` al leer).
- No guardar nunca la contraseña. Si se pierde el teléfono, la sesión vence a
  los 30 días y se puede revocar antes desde el panel.

## Implementación

- Escribir la cookie requiere un componente: evaluar `extra-streamlit-components`
  (CookieManager) si instala en Python 3.14; si no, un componente propio con
  `components.html` que lea y escriba `document.cookie` (mismo origen).
  Se lee con `st.context.cookies` cuando esté disponible.
- Si la cookie no se puede escribir, degradar con aviso y no romper el login.

## Pruebas obligatorias

1. Crear token, validarlo, rechazado si expiró, rechazado si revocado.
2. Cambiar contraseña revoca todas las sesiones.
3. Usuario inactivo no pasa la validación.
4. Revocar desde "Mi cuenta" deja de valer.
5. El hash guardado no es el token.
6. No se rompen las pruebas existentes; SQLite y Postgres.

## Fuera de alcance

- Login con Google/Apple, recuperación de contraseña por correo, 2FA.
