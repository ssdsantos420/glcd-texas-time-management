"""database.py — SQLite (WAL) del sistema de merchandising.

Contrato cubierto por smoke_test.py:
  init_db, autenticar, crear_usuario, set_activo, asignar_ruta (upsert),
  obtener_ruta_del_dia, registrar_visita, obtener_visita, minutos_visita,
  crear_incidencia (SKU normalizado), resolver_incidencia,
  listar_incidencias, kpis_admin, hoy(), ahora(), DB_PATH, BASE_DIR.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import secrets as _secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent
APP_TZ = os.environ.get("APP_TZ", "America/Chicago")
DB_PATH = Path(os.environ.get("MERCH_DB_PATH",
                              BASE_DIR / "data" / "merchandising.db"))
MEDIA_DIR = Path(os.environ.get("MERCH_MEDIA_DIR",
                                BASE_DIR / "media"))


def _tz() -> ZoneInfo:
    return ZoneInfo(APP_TZ)


def ahora() -> datetime:
    return datetime.now(_tz())


def hoy() -> str:
    return ahora().strftime("%Y-%m-%d")


def _conexion() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    # Esquema garantizado en cada conexión: las bases ya existentes
    # reciben las tablas nuevas sin pasos manuales de migración.
    con.executescript(ESQUEMA)
    return con


ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    usuario TEXT UNIQUE NOT NULL,
    rol TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS rutas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    fecha TEXT NOT NULL,
    tiendas TEXT NOT NULL,
    creada_por INTEGER REFERENCES usuarios(id),
    UNIQUE(usuario_id, fecha)
);
CREATE TABLE IF NOT EXISTS visitas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ruta_id INTEGER NOT NULL REFERENCES rutas(id),
    tienda TEXT NOT NULL,
    hora_inicio TEXT NOT NULL,
    hora_fin TEXT NOT NULL,
    tipo TEXT NOT NULL,
    notas TEXT,
    lat REAL,
    lon REAL
);
CREATE TABLE IF NOT EXISTS incidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id),
    tipo TEXT NOT NULL,
    sku TEXT NOT NULL,
    cantidad INTEGER NOT NULL DEFAULT 1,
    descripcion TEXT,
    foto TEXT,
    resuelta INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS intentos_login (
    usuario TEXT PRIMARY KEY,
    fallos INTEGER NOT NULL DEFAULT 0,
    bloqueado_hasta TEXT
);
CREATE TABLE IF NOT EXISTS marcajes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    tipo TEXT NOT NULL,
    fecha TEXT NOT NULL,
    momento TEXT NOT NULL,
    lat REAL,
    lon REAL
);
CREATE TABLE IF NOT EXISTS tiendas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ruta_id INTEGER NOT NULL REFERENCES rutas(id),
    orden INTEGER NOT NULL DEFAULT 0,
    numero TEXT,
    direccion TEXT,
    accion TEXT,
    contacto TEXT
);
"""

# Contraseñas por defecto conocidas: prohibidas en cuentas nuevas.
CONTRASENAS_PROHIBIDAS = ("luis2026!segura", "juan2026!",
                          "cambiaestaclave2026!")
MAX_INTENTOS_FALLIDOS = 8
MINUTOS_BLOQUEO = 15


# ------------------------------------------------------------ auth
def _hash_pw(pw: str, sal: bytes = None) -> str:
    sal = sal or _secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), sal, 120_000)
    return sal.hex() + "$" + dk.hex()


def _verificar_pw(pw: str, almacenado: str) -> bool:
    try:
        sal_hex, dk_hex = almacenado.split("$", 1)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"),
                                 bytes.fromhex(sal_hex), 120_000)
        return dk.hex() == dk_hex
    except Exception:
        return False


def init_db(admin_password: str) -> None:
    with _conexion() as con:
        con.executescript(ESQUEMA)
        existe = con.execute(
            "SELECT id FROM usuarios WHERE usuario='luis'").fetchone()
        if existe is None:
            con.execute(
                "INSERT INTO usuarios (nombre,usuario,rol,password_hash,"
                "activo) VALUES (?,?,?,?,1)",
                ("Luis Admin", "luis", "Admin", _hash_pw(admin_password)))


def autenticar(usuario: str, password: str):
    """Login con limitación de intentos (lockout 15 min tras 8 fallos)."""
    ahora_ts = ahora()
    with _conexion() as con:
        fila = con.execute(
            "SELECT * FROM usuarios WHERE usuario=?", (usuario,)).fetchone()
        intento = con.execute(
            "SELECT * FROM intentos_login WHERE usuario=?",
            (usuario,)).fetchone()
        if intento and intento["bloqueado_hasta"]:
            try:
                hasta = datetime.fromisoformat(intento["bloqueado_hasta"])
                if hasta > ahora_ts:
                    return None  # bloqueado temporalmente
            except ValueError:
                pass
        if fila is None or not fila["activo"]:
            return None
        if not _verificar_pw(password, fila["password_hash"]):
            fallos = (intento["fallos"] if intento else 0) + 1
            if fallos >= MAX_INTENTOS_FALLIDOS:
                hasta = (ahora_ts + timedelta(minutes=MINUTOS_BLOQUEO)
                         ).isoformat()
                con.execute(
                    "INSERT INTO intentos_login (usuario,fallos,"
                    "bloqueado_hasta) VALUES (?,0,?) "
                    "ON CONFLICT(usuario) DO UPDATE SET fallos=0, "
                    "bloqueado_hasta=excluded.bloqueado_hasta",
                    (usuario, hasta))
            else:
                con.execute(
                    "INSERT INTO intentos_login (usuario,fallos,"
                    "bloqueado_hasta) VALUES (?,?,NULL) "
                    "ON CONFLICT(usuario) DO UPDATE SET fallos=excluded.fallos,"
                    " bloqueado_hasta=NULL", (usuario, fallos))
            return None
        con.execute("DELETE FROM intentos_login WHERE usuario=?", (usuario,))
    datos = dict(fila)
    datos.pop("password_hash", None)  # nunca sale el hash a la sesión
    return datos


def estado_bloqueo(usuario: str):
    """Segundos restantes de bloqueo, o None si no está bloqueado."""
    with _conexion() as con:
        intento = con.execute(
            "SELECT bloqueado_hasta FROM intentos_login WHERE usuario=?",
            (usuario,)).fetchone()
    if not intento or not intento["bloqueado_hasta"]:
        return None
    try:
        hasta = datetime.fromisoformat(intento["bloqueado_hasta"])
    except ValueError:
        return None
    if hasta <= ahora():
        return None
    return int((hasta - ahora()).total_seconds())


def crear_usuario(nombre: str, usuario: str, rol: str, password: str) -> int:
    if len(password or "") < 8:
        raise ValueError("La contraseña debe tener al menos 8 caracteres.")
    if (password or "").lower() in CONTRASENAS_PROHIBIDAS:
        raise ValueError("Esa contraseña está en la lista de contraseñas "
                         "por defecto prohibidas.")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO usuarios (nombre,usuario,rol,password_hash,activo) "
            "VALUES (?,?,?,?,1)",
            (nombre, usuario, rol, _hash_pw(password)))
        return cur.lastrowid


def set_activo(uid: int, activo: bool) -> None:
    with _conexion() as con:
        con.execute("UPDATE usuarios SET activo=? WHERE id=?",
                    (1 if activo else 0, uid))


def listar_usuarios() -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT id,nombre,usuario,rol,activo FROM usuarios")]


# ------------------------------------------------------------ rutas
def _dedupe_tiendas(texto: str) -> list[str]:
    tiendas: list[str] = []
    for t in (texto or "").replace(",", "\n").splitlines():
        t = t.strip()
        if t and t not in tiendas:
            tiendas.append(t)
    return tiendas


def asignar_ruta(uid: int, fecha: str, tiendas_texto: str,
                 admin_id: int = None) -> int:
    """Upsert: una ruta por usuario y día (mismo id, tiendas actualizadas)."""
    tiendas = _dedupe_tiendas(tiendas_texto)
    texto = "\n".join(tiendas)
    with _conexion() as con:
        return _upsert_ruta(con, uid, fecha, texto, admin_id)


def _upsert_ruta(con, uid: int, fecha: str, texto: str,
                 admin_id: int = None) -> int:
    fila = con.execute(
        "SELECT id FROM rutas WHERE usuario_id=? AND fecha=?",
        (uid, fecha)).fetchone()
    if fila:
        con.execute("UPDATE rutas SET tiendas=?, creada_por=? "
                    "WHERE id=?", (texto, admin_id, fila["id"]))
        return fila["id"]
    cur = con.execute(
        "INSERT INTO rutas (usuario_id,fecha,tiendas,creada_por) "
        "VALUES (?,?,?,?)", (uid, fecha, texto, admin_id))
    return cur.lastrowid


def asignar_ruta_estructurada(uid: int, fecha: str,
                              tiendas: list[dict],
                              admin_id: int = None) -> int:
    """Ruta con detalle por tienda: numero, direccion, accion, contacto.

    Guarda los nombres (dirección/número) en rutas.tiendas por
    compatibilidad, y el detalle completo en la tabla tiendas.
    """
    nombres = []
    for t in tiendas:
        nombre = (t.get("direccion") or "").strip() or \
                 (t.get("numero") or "").strip()
        if nombre:
            nombres.append(nombre)
    with _conexion() as con:
        rid = _upsert_ruta(con, uid, fecha, "\n".join(nombres), admin_id)
        con.execute("DELETE FROM tiendas WHERE ruta_id=?", (rid,))
        for orden, t in enumerate(tiendas):
            if not ((t.get("direccion") or "").strip()
                    or (t.get("numero") or "").strip()):
                continue
            con.execute(
                "INSERT INTO tiendas (ruta_id,orden,numero,direccion,"
                "accion,contacto) VALUES (?,?,?,?,?,?)",
                (rid, orden, str(t.get("numero") or "").strip(),
                 str(t.get("direccion") or "").strip(),
                 str(t.get("accion") or "").strip(),
                 str(t.get("contacto") or "").strip()))
        return rid


def obtener_ruta_del_dia(uid: int, fecha: str):
    with _conexion() as con:
        fila = con.execute(
            "SELECT * FROM rutas WHERE usuario_id=? AND fecha=?",
            (uid, fecha)).fetchone()
        detalle = [dict(f) for f in con.execute(
            "SELECT numero,direccion,accion,contacto FROM tiendas "
            "WHERE ruta_id=? ORDER BY orden", (fila["id"],))] if fila else []
    if fila is None:
        return None
    d = dict(fila)
    d["tiendas"] = [t for t in (d["tiendas"] or "").splitlines() if t]
    d["tiendas_detalle"] = detalle
    return d


# ----------------------------------------------------------- visitas
def registrar_visita(ruta_id: int, tienda: str, hora_inicio: str,
                     hora_fin: str, tipo: str, notas: str = None,
                     lat: float = None, lon: float = None) -> int:
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO visitas (ruta_id,tienda,hora_inicio,hora_fin,"
            "tipo,notas,lat,lon) VALUES (?,?,?,?,?,?,?,?)",
            (ruta_id, tienda, hora_inicio, hora_fin, tipo, notas, lat, lon))
        return cur.lastrowid


def obtener_visita(vid: int) -> dict:
    with _conexion() as con:
        fila = con.execute("SELECT * FROM visitas WHERE id=?",
                           (vid,)).fetchone()
    return dict(fila) if fila else None


def listar_visitas(ruta_id: int) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT * FROM visitas WHERE ruta_id=? ORDER BY id", (ruta_id,))]


def _minutos(hhmm: str) -> int:
    try:
        h, m = hhmm.strip().split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def minutos_visita(visita: dict) -> int:
    """Minutos entre hora_inicio y hora_fin (soporta pasar medianoche)."""
    ini, fin = _minutos(visita["hora_inicio"]), _minutos(visita["hora_fin"])
    if fin < ini:
        fin += 24 * 60
    return max(0, fin - ini)


# ------------------------------------------------------- incidencias
def crear_incidencia(visita_id: int, tipo: str, sku: str, cantidad: int,
                     descripcion: str = None, foto_rel: str = None) -> int:
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO incidencias (visita_id,tipo,sku,cantidad,"
            "descripcion,foto,resuelta) VALUES (?,?,?,?,?,?,0)",
            (visita_id, tipo, (sku or "").strip().upper(), cantidad,
             descripcion, foto_rel))
        return cur.lastrowid


def resolver_incidencia(iid: int, resuelta: bool) -> None:
    with _conexion() as con:
        con.execute("UPDATE incidencias SET resuelta=? WHERE id=?",
                    (1 if resuelta else 0, iid))


def actualizar_foto_incidencia(iid: int, foto_rel: str) -> None:
    with _conexion() as con:
        con.execute("UPDATE incidencias SET foto=? WHERE id=?",
                    (foto_rel, iid))


def listar_incidencias(fecha: str = None) -> list[dict]:
    sql = ("SELECT i.*, v.tienda, v.ruta_id, r.fecha, r.usuario_id "
           "FROM incidencias i JOIN visitas v ON v.id=i.visita_id "
           "JOIN rutas r ON r.id=v.ruta_id")
    args = ()
    if fecha:
        sql += " WHERE r.fecha=?"
        args = (fecha,)
    sql += " ORDER BY i.id DESC"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, args)]


def listar_incidencias_de_visita(vid: int) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT * FROM incidencias WHERE visita_id=? ORDER BY id",
            (vid,))]


# ------------------------------------------------------------ KPIs
def kpis_admin(fecha: str) -> dict:
    with _conexion() as con:
        visitas = con.execute(
            "SELECT COUNT(*) AS n FROM visitas v JOIN rutas r "
            "ON r.id=v.ruta_id WHERE r.fecha=?", (fecha,)).fetchone()["n"]
        incidencias = con.execute(
            "SELECT COUNT(*) AS n FROM incidencias i "
            "JOIN visitas v ON v.id=i.visita_id "
            "JOIN rutas r ON r.id=v.ruta_id WHERE r.fecha=?",
            (fecha,)).fetchone()["n"]
        pendientes = con.execute(
            "SELECT COUNT(*) AS n FROM incidencias i "
            "JOIN visitas v ON v.id=i.visita_id "
            "JOIN rutas r ON r.id=v.ruta_id "
            "WHERE r.fecha=? AND i.resuelta=0", (fecha,)).fetchone()["n"]
    return {"visitas": visitas, "incidencias": incidencias,
            "pendientes": pendientes}


# ---------------------------------------------------------- marcajes
def registrar_marcaje(uid: int, tipo: str, lat: float = None,
                      lon: float = None) -> int:
    """Clock in/out. tipo debe ser 'in' o 'out'."""
    if tipo not in ("in", "out"):
        raise ValueError("tipo debe ser 'in' o 'out'")
    ahora_ts = ahora()
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon) "
            "VALUES (?,?,?,?,?,?)",
            (uid, tipo, ahora_ts.strftime("%Y-%m-%d"),
             ahora_ts.isoformat(), lat, lon))
        return cur.lastrowid


def ultimo_marcaje(uid: int, fecha: str) -> dict:
    with _conexion() as con:
        fila = con.execute(
            "SELECT * FROM marcajes WHERE usuario_id=? AND fecha=? "
            "ORDER BY id DESC LIMIT 1", (uid, fecha)).fetchone()
    return dict(fila) if fila else None


def estado_actual(uid: int) -> str:
    """'in' si el último marcaje de hoy fue entrada, 'out' en otro caso."""
    ultimo = ultimo_marcaje(uid, hoy())
    return ultimo["tipo"] if ultimo else "out"


def listar_marcajes(fecha: str) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT m.*, u.nombre, u.usuario FROM marcajes m "
            "JOIN usuarios u ON u.id=m.usuario_id "
            "WHERE m.fecha=? ORDER BY m.id", (fecha,))]


def horas_trabajadas(uid: int, fecha: str) -> float:
    """Minutos trabajados sumando pares in→out (sin par: hasta el final)."""
    with _conexion() as con:
        filas = [dict(f) for f in con.execute(
            "SELECT tipo, momento FROM marcajes "
            "WHERE usuario_id=? AND fecha=? ORDER BY id", (uid, fecha))]
    total = 0.0
    inicio = None
    for m in filas:
        if m["tipo"] == "in" and inicio is None:
            inicio = datetime.fromisoformat(m["momento"])
        elif m["tipo"] == "out" and inicio is not None:
            total += (datetime.fromisoformat(m["momento"]) - inicio
                      ).total_seconds() / 60.0
            inicio = None
    if inicio is not None:
        total += (ahora() - inicio).total_seconds() / 60.0
    return total


# ------------------------------------------------------------- CLI
def _cli(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="database.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--admin-password", required=True)
    p = sub.add_parser("adduser")
    p.add_argument("--nombre", required=True)
    p.add_argument("--usuario", required=True)
    p.add_argument("--rol", required=True)
    p.add_argument("--password", required=True)
    p = sub.add_parser("chpw")
    p.add_argument("--usuario", required=True)
    p.add_argument("--password", required=True)
    sub.add_parser("users")
    args = ap.parse_args(argv)

    if args.cmd == "init":
        init_db(args.admin_password)
        print(f"[OK] BD inicializada en {DB_PATH}")
    elif args.cmd == "adduser":
        try:
            uid = crear_usuario(args.nombre, args.usuario, args.rol,
                                args.password)
            print(f"[OK] Usuario creado (id={uid}): {args.usuario}")
        except sqlite3.IntegrityError:
            print(f"[aviso] El usuario '{args.usuario}' ya existe")
    elif args.cmd == "chpw":
        with _conexion() as con:
            con.execute("UPDATE usuarios SET password_hash=? "
                        "WHERE usuario=?", (_hash_pw(args.password),
                                            args.usuario))
        print(f"[OK] Contraseña actualizada: {args.usuario}")
    elif args.cmd == "users":
        for u in listar_usuarios():
            print(f"  {u['id']:>3}  {u['usuario']:<15} {u['nombre']:<20} "
                  f"{u['rol']:<15} {'activo' if u['activo'] else 'inactivo'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
