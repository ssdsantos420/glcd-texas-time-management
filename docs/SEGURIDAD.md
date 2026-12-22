# 🔐 Auditoría de seguridad — merch-texas (2026-12-05)

*Realizada por el agente sec-reviewer (solo lectura) y aplicada por el PMO.*

## Estado: arreglado inmediatamente

| Hallazgo | Severidad | Acción |
|---|---|---|
| `juan` activo con contraseña por defecto `Juan2026!` | CRÍTICO | ✅ Rotada: **`TeRQIic@g4JNb2Emp5f`** (guárdala; solo se muestra una vez) |
| Carpetas `merch_smoke_*` con BD y hashes de prueba | BAJO | ✅ Borradas |
| Fallback `CambiaEstaClave2026!` en entrypoint.sh | MEDIO | ✅ Ahora aborta si falta `MERCH_ADMIN_PASSWORD` |
| `serverAddress = "localhost"` en config.toml | BAJO | ✅ Eliminada (el túnel usará el Host real) |

## Pendientes (cola de integración del equipo)

| Hallazgo | Severidad | Estado |
|---|---|---|
| `Luis2026!Segura` hardcodeada en run.ps1 / .env.example | ALTO | ✅ run.ps1 exige `MERCH_ADMIN_PASSWORD` por variable; .env.example con placeholder |
| Sin rate-limit/lockout en el login público | ALTO | ✅ Lockout 15 min tras 8 fallos (BD + `estado_bloqueo` + mensaje en app) |
| secrets.toml y data/ sincronizados con OneDrive | ALTO/MEDIO | ⏳ acción del titular (excluir de OneDrive o reubicar) |
| ACL del .db incluye CodexSandboxUsers | MEDIO | ⏳ comando `icacls` pendiente del titular |
| Sin política de contraseñas en crear_usuario | BAJO | ✅ mín. 8 caracteres + rechazo de contraseñas por defecto conocidas |
| session_state guarda password_hash | BAJO | ✅ `autenticar` ya no devuelve el hash |
| `clave_admin()` con fallback (código muerto) | BAJO | ✅ eliminada |

## Verificado correcto (sin acción)

- Sin SQL injection (todas las consultas parametrizadas).
- Path traversal en fotos bloqueado (resolve + parents).
- XSRF activo, showErrorDetails=false, gatherUsageStats=false.
- Hashing pbkdf2-sha256 120k iteraciones con salt aleatorio.
- .gitignore/.dockerignore cubren data/, media/, *.db*, secrets.toml, .env, backups/, *.pdf.
- Dockerfile no-root + HEALTHCHECK; Caddy con HSTS y nosniff.

## Cuentas del sistema

| Usuario | Rol | Contraseña |
|---|---|---|
| `luis` | Admin | `qlJDihpA2c3_5QGWb9N` |
| `juan` | Merchandiser | `TeRQIic@g4JNb2Emp5f` |
| `Santiago` | Admin | personal del titular (no verificada por el auditor) |
