"""migrar_a_postgres.py — copia la base SQLite local a Postgres (Supabase).

Lee `data/merchandising.db` en MODO SÓLO LECTURA (nunca lo modifica) y
copia usuarios, rutas, tiendas, visitas, incidencias y marcajes a la base
que indique `DATABASE_URL` (variable de entorno o `.env.local`).

Decisiones:
- **Se conservan los ids** de SQLite y se copia con "upsert por id", así
  las referencias (ruta_id, visita_id, usuario_id) siguen siendo válidas
  y el script se puede correr dos veces sin duplicar nada.
- Al terminar se ajustan las secuencias de identidad de Postgres al
  máximo id copiado, para que la app siga insertando sin choques.
- Si aparece un choque con OTRA clave única (por ejemplo un usuario con
  el mismo login pero distinto id), esa fila se omite y se informa.

Uso (desde la carpeta del proyecto):

    .\\.venv\\Scripts\\python.exe migrar_a_postgres.py --simular
    .\\.venv\\Scripts\\python.exe migrar_a_postgres.py
    .\\.venv\\Scripts\\python.exe migrar_a_postgres.py --solo-nuevos

Opciones:
    --sqlite RUTA   base de origen (por defecto data/merchandising.db)
    --simular       sólo cuenta, no escribe nada en Postgres
    --solo-nuevos   no actualiza filas que ya existan en Postgres
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

import database as db

# Orden de copia: primero los padres (respetar las claves foráneas).
TABLAS = ("usuarios", "rutas", "tiendas", "visitas", "incidencias",
          "marcajes", "recibos_visita", "llegadas", "creditos",
          "fotos_credito", "ajustes_millas", "sucesos_visita",
          "fotos_suceso", "productos", "visita_productos",
          "visita_acuerdos", "visita_tareas", "pods")
TABLAS_CON_ID = TABLAS


def _abrir_sqlite(ruta: Path) -> sqlite3.Connection:
    """Abre la base local SÓLO para leer (mode=ro)."""
    if not ruta.exists():
        raise SystemExit(f"No existe la base de origen: {ruta}")
    uri = "file:" + ruta.as_posix() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    return con


def _columnas(con: sqlite3.Connection, tabla: str) -> list[str]:
    return [f["name"] for f in con.execute(f"PRAGMA table_info({tabla})")]


def _tablas_sqlite(con: sqlite3.Connection) -> set:
    """Tablas que existen en la base local (las viejas pueden no tenerlas)."""
    return {f["name"] for f in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _contar_sqlite(con: sqlite3.Connection, tabla: str) -> int:
    if tabla not in _tablas_sqlite(con):
        return 0
    return con.execute(f"SELECT COUNT(*) AS n FROM {tabla}").fetchone()["n"]


def _contar_postgres(tabla: str) -> int:
    with db._conexion() as con:
        return con.execute(f"SELECT COUNT(*) AS n FROM {tabla}").fetchone()["n"]


def _insertar(con, tabla: str, columnas: list[str], fila, solo_nuevos: bool):
    """Inserta o actualiza la fila por id. Devuelve 'ok' o 'omitida'."""
    marcas = ",".join("?" for _ in columnas)
    lista = ",".join(columnas)
    sql = f"INSERT INTO {tabla} ({lista}) VALUES ({marcas})"
    if solo_nuevos:
        sql += " ON CONFLICT (id) DO NOTHING"
    else:
        # En el UPDATE no se toca el id.
        cambios = ", ".join(f"{c}=excluded.{c}" for c in columnas
                            if c != "id")
        sql += " ON CONFLICT (id) DO UPDATE SET " + cambios
    valores = tuple(fila[c] for c in columnas)
    con.execute("SAVEPOINT fila")
    try:
        cur = con.execute(sql, valores)
    except db.ErrorIntegridad:
        con.execute("ROLLBACK TO SAVEPOINT fila")
        con.execute("RELEASE SAVEPOINT fila")
        return "omitida"
    con.execute("RELEASE SAVEPOINT fila")
    if solo_nuevos and cur.lastrowid is None:
        return "omitida"      # ya existía: DO NOTHING no devolvió id
    return "ok"


def _ajustar_secuencias(con) -> None:
    """Deja las secuencias de identidad por encima del último id copiado."""
    for tabla in TABLAS_CON_ID:
        con.execute(
            "SELECT setval(pg_get_serial_sequence(?, 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {tabla}), 0) + 1, false)",
            (tabla,))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="migrar_a_postgres.py",
        description="Copia la base SQLite local a Postgres (sólo lectura "
                    "en el origen).")
    ap.add_argument("--sqlite", default=str(db.BASE_DIR / "data" /
                                            "merchandising.db"))
    ap.add_argument("--simular", action="store_true",
                    help="sólo cuenta, no escribe")
    ap.add_argument("--solo-nuevos", action="store_true",
                    help="no pisa filas que ya existan en Postgres")
    args = ap.parse_args(argv)

    if not db.hay_postgres():
        print("[error] No hay DATABASE_URL configurado (entorno o "
              ".env.local). Sin Postgres no hay a dónde migrar.")
        return 2

    origen = Path(args.sqlite)
    print(f"Origen (solo lectura): {origen}")
    print("Destino: Postgres (DATABASE_URL)")
    sqlite_con = _abrir_sqlite(origen)
    if args.simular:
        print("Modo SIMULACIÓN: no se escribe nada.\n")

    resumen = []
    try:
        # Antes: cuánto hay en cada lado.
        for tabla in TABLAS:
            resumen.append({
                "tabla": tabla,
                "sqlite": _contar_sqlite(sqlite_con, tabla),
                "postgres": _contar_postgres(tabla),
                "sincronizadas": 0,
                "omitidas": 0,
            })

        if not args.simular:
            tablas_origen = _tablas_sqlite(sqlite_con)
            for tabla in TABLAS:
                if tabla not in tablas_origen:
                    # La base local vieja no tiene esta tabla: no hay nada
                    # que copiar (en Postgres se crea sola al conectar).
                    continue
                columnas = _columnas(sqlite_con, tabla)
                filas = sqlite_con.execute(
                    f"SELECT * FROM {tabla} ORDER BY id").fetchall()
                datos = next(r for r in resumen if r["tabla"] == tabla)
                with db._conexion() as con:
                    for fila in filas:
                        estado = _insertar(con, tabla, columnas, fila,
                                           args.solo_nuevos)
                        if estado == "ok":
                            datos["sincronizadas"] += 1
                        else:
                            datos["omitidas"] += 1
            with db._conexion() as con:
                _ajustar_secuencias(con)
        else:
            for tabla in TABLAS:
                datos = next(r for r in resumen if r["tabla"] == tabla)
                datos["sincronizadas"] = 0
    finally:
        sqlite_con.close()

    print(f"\n{'tabla':<14}{'sqlite':>9}{'postgres':>11}{'copiadas':>15}"
          f"{'omitidas':>10}")
    print("-" * 59)
    for d in resumen:
        print(f"{d['tabla']:<14}{d['sqlite']:>9}{d['postgres']:>11}"
              f"{d['sincronizadas']:>15}{d['omitidas']:>10}")

    if args.simular:
        print("\nSimulación terminada (no se escribió nada).")
        return 0

    # Después: conteo real en Postgres.
    print("\nDespués de copiar (conteo real en Postgres):")
    fallos = False
    for d in resumen:
        despues = _contar_postgres(d["tabla"])
        aviso = "" if despues >= d["sqlite"] else "  <-- faltan filas"
        if despues < d["sqlite"]:
            fallos = True
        print(f"  {d['tabla']:<14}{despues:>8}{aviso}")
    if any(d["omitidas"] for d in resumen):
        if args.solo_nuevos:
            print("\n[aviso] Con --solo-nuevos no se tocaron las filas que "
                  "ya existían en Postgres.")
        else:
            print("\n[aviso] Hubo filas omitidas por choque con otra clave "
                  "única (mismo login u otra restricción). Revisalas a mano.")
    db.cerrar_ociosas()
    print("\nMigración terminada." if not fallos
          else "\n[aviso] Alguna tabla quedó con menos filas que el origen.")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
