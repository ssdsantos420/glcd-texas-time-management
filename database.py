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
import re
import secrets as _secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent
APP_TZ = os.environ.get("APP_TZ", "America/Chicago")
DB_PATH = Path(os.environ.get("MERCH_DB_PATH",
                              BASE_DIR / "data" / "merchandising.db"))
MEDIA_DIR = Path(os.environ.get("MERCH_MEDIA_DIR",
                                BASE_DIR / "media"))
# Credenciales locales (no versionado): DATABASE_URL=postgres://…
ENV_FILE = Path(os.environ.get("MERCH_ENV_FILE", BASE_DIR / ".env.local"))


def _tz() -> ZoneInfo:
    return ZoneInfo(APP_TZ)


def ahora() -> datetime:
    return datetime.now(_tz())


def hoy() -> str:
    return ahora().strftime("%Y-%m-%d")


# ================================================== conexión (2 motores)
# La app funciona con Postgres (si hay DATABASE_URL) o con SQLite (por
# defecto, como siempre). El resto del archivo está escrito para sqlite3:
# las clases de abajo traducen, así la lógica de negocio no se toca.

class ErrorIntegridad(Exception):
    """Error de integridad de datos (duplicado, clave foránea rota…).

    Es la excepción común del proyecto: SQLite y Postgres la levantan
    igual, así `crear_usuario` y la app no dependen del motor.
    """


def _parsear_archivo_env(ruta: Path) -> dict:
    """Lee un .env local (CLAVE=valor). Nunca imprime ni loguea valores."""
    datos = {}
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError:
        return datos
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        datos[clave.strip()] = valor.strip().strip('"').strip("'")
    return datos


def _desde_secrets(nombre: str):
    """Lee un secreto de Streamlit (Community Cloud), si hay runtime."""
    try:
        import streamlit as st
        return st.secrets.get(nombre)
    except Exception:
        return None


def _url_postgres():
    """URL de Postgres si está configurada; None si hay que usar SQLite.

    Orden: variable de entorno DATABASE_URL, archivo .env.local (no
    versionado) y secretos de Streamlit. ``MERCH_FORZAR_SQLITE=1`` fuerza
    SQLite: lo usan smoke_test.py y la suite para no tocar por accidente
    la base compartida.
    """
    if os.environ.get("MERCH_FORZAR_SQLITE", "").strip().lower() in (
            "1", "true", "si", "sí", "yes"):
        return None
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if url:
        return url
    url = (_parsear_archivo_env(ENV_FILE).get("DATABASE_URL") or "").strip()
    if url:
        return url
    url = (_desde_secrets("DATABASE_URL") or "").strip()
    return url or None


def hay_postgres() -> bool:
    """True si esta instancia está usando Postgres."""
    return _url_postgres() is not None


def _esquema_temporal():
    """Esquema Postgres alternativo (lo usa la suite, no la app)."""
    return (os.environ.get("MERCH_PG_SCHEMA") or "").strip() or None


class _ConexionSQLite(sqlite3.Connection):
    """sqlite3.Connection que unifica los errores de integridad."""

    def execute(self, sql, parametros=()):
        try:
            return super().execute(sql, parametros)
        except sqlite3.IntegrityError as exc:
            raise ErrorIntegridad(str(exc)) from exc

    def executescript(self, sql):
        try:
            return super().executescript(sql)
        except sqlite3.IntegrityError as exc:
            raise ErrorIntegridad(str(exc)) from exc


_RE_INSERT = re.compile(r"^\s*INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)",
                        re.IGNORECASE)
_RE_RETURNING = re.compile(r"\bRETURNING\b", re.IGNORECASE)
# Tablas cuyo id es la clave que necesita lastrowid (intentos_login no).
_TABLAS_CON_ID = frozenset({"usuarios", "rutas", "visitas", "incidencias",
                            "marcajes", "tiendas"})


def _sentencias(guion: str):
    """Parte un guion SQL en sentencias sueltas, sin comentarios."""
    for trozo in guion.split(";"):
        limpio = "\n".join(
            linea for linea in trozo.splitlines()
            if not linea.strip().startswith("--")).strip()
        if limpio:
            yield limpio


def _a_postgres(sql: str) -> str:
    """Traduce el SQL del proyecto: '?' -> '%s' y RETURNING id al INSERT."""
    traducido = sql.replace("%", "%%").replace("?", "%s")
    if _RE_RETURNING.search(traducido):
        return traducido
    encontrado = _RE_INSERT.match(traducido)
    if encontrado and encontrado.group(1).lower() in _TABLAS_CON_ID:
        return traducido.rstrip().rstrip(";") + " RETURNING id"
    return traducido


class _ResultadoPostgres:
    """Cursor mínimo con lo que usa el proyecto: fetch y lastrowid."""

    def __init__(self, cursor, fila_id=None):
        self._cursor = cursor
        self._fila_id = fila_id

    @property
    def lastrowid(self):
        """Como en sqlite3: el id del INSERT recién ejecutado."""
        if self._fila_id is None:
            return None
        return self._fila_id["id"]

    @property
    def rowcount(self):
        return getattr(self._cursor, "rowcount", -1)

    @property
    def description(self):
        return getattr(self._cursor, "description", None)

    def fetchone(self):
        if self._fila_id is not None:
            return self._fila_id
        if self._cursor is None:      # INSERT ... DO NOTHING sin fila
            return None
        return self._cursor.fetchone()

    def fetchall(self):
        if self._fila_id is not None:
            return [self._fila_id]
        if self._cursor is None:
            return []
        return self._cursor.fetchall()

    def __iter__(self):
        return iter(self.fetchall())


# --- reutilización de conexiones --------------------------------------
# Contra la base remota, abrir una conexión cuesta ~1,4 s (TLS + login) y
# cada consulta ~160 ms de ida y vuelta. La app hace decenas de consultas
# por pantalla: sin reutilizar, cada vista tardaría decenas de segundos.
# Se guarda UNA conexión ociosa por hilo (Streamlit corre cada sesión en
# un hilo) y se descarta si quedó vieja, rota o cambió el esquema.
_OCIOSAS: dict = {}
_CANDADO = threading.Lock()
MAX_OCIOSAS = 4
_MAX_OCIOSA_SEG = 60.0
_PING_DESDE_SEG = 15.0


def _tomar_ociosa(clave):
    """Conexión guardada de este hilo, si todavía sirve; si no, None."""
    with _CANDADO:
        entrada = _OCIOSAS.pop(threading.get_ident(), None)
    if entrada is None:
        return None
    clave_vieja, con, desde = entrada
    if clave_vieja != clave or con.closed or con.broken:
        con.close()
        return None
    espera = time.monotonic() - desde
    if espera > _MAX_OCIOSA_SEG:
        con.close()
        return None
    if espera > _PING_DESDE_SEG:
        # Pudo cerrarla el servidor por inactividad: se comprueba barato.
        try:
            con.rollback()
            with con.cursor() as cur:
                cur.execute("SELECT 1")
            con.rollback()
        except Exception:
            con.close()
            return None
    return con


def _devolver_ociosa(clave, con) -> None:
    """Guarda la conexión para la próxima consulta del mismo hilo."""
    with _CANDADO:
        if len(_OCIOSAS) >= MAX_OCIOSAS:
            con.close()
            return
        anterior = _OCIOSAS.pop(threading.get_ident(), None)
        if anterior is not None and anterior[1] is not con:
            anterior[1].close()
        _OCIOSAS[threading.get_ident()] = (clave, con, time.monotonic())


def cerrar_ociosas() -> None:
    """Cierra las conexiones guardadas (pruebas y cierre ordenado)."""
    with _CANDADO:
        for _, con, _ in list(_OCIOSAS.values()):
            try:
                con.close()
            except Exception:
                pass
        _OCIOSAS.clear()


class _ConexionPostgres:
    """Envoltorio que hace que psycopg se comporte como sqlite3.

    Traduce los "?" a "%s", agrega "RETURNING id" a los INSERT que lo
    necesitan (para ``lastrowid``), parte ``executescript`` en sentencias
    y hace commit al salir del ``with`` / rollback si algo falló.
    """

    def __init__(self, url: str, clave: tuple):
        import psycopg
        from psycopg.rows import dict_row

        self._psycopg = psycopg
        self._integridad = psycopg.errors.IntegrityError
        self._clave = clave
        self._prestada = False
        reusada = _tomar_ociosa(clave)
        if reusada is not None:
            self._con = reusada
            return
        opciones = {}
        esquema = _esquema_temporal()
        if esquema:
            opciones["options"] = "-c search_path=" + esquema
        self._con = psycopg.connect(url, row_factory=dict_row, **opciones)
        if esquema:
            # Red de seguridad: si el search_path no quedó aplicado, las
            # tablas se crearían en el esquema real. Mejor fallar.
            with self._con.cursor() as cur:
                cur.execute("SELECT current_schema() AS s")
                fila = cur.fetchone()
            if not fila or fila["s"] != esquema:
                self._con.close()
                raise RuntimeError(
                    "No se pudo aplicar el search_path temporal "
                    f"'{esquema}' (¿falta CREATE SCHEMA?)")

    # -- contrato de contexto de sqlite3 -------------------------------
    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, traza):
        if self._con.closed:
            return False
        try:
            if tipo is None:
                self._con.commit()
            else:
                self._con.rollback()
        except Exception as exc:
            self._descartar()
            raise self._traducir(exc) from exc
        _devolver_ociosa(self._clave, self._con)
        self._prestada = True
        return False

    def __del__(self):
        if getattr(self, "_prestada", False):
            return       # la conexión sigue viva en la reserva de ociosas
        try:
            self._con.close()
        except Exception:
            pass

    # -- API mínima ----------------------------------------------------
    def _traducir(self, exc):
        if isinstance(exc, self._integridad):
            return ErrorIntegridad(str(exc))
        return exc

    def _descartar(self) -> None:
        """Cierra y olvida la conexión (rota o con error de red)."""
        self._prestada = False
        try:
            self._con.close()
        except Exception:
            pass

    def commit(self) -> None:
        self._con.commit()

    def rollback(self) -> None:
        self._con.rollback()

    def close(self) -> None:
        self._prestada = False
        self._con.close()

    def execute(self, sql: str, parametros=()):
        sentencia = _a_postgres(sql)
        pide_id = bool(_RE_RETURNING.search(sentencia)) and \
            not _RE_RETURNING.search(sql)
        params = tuple(parametros) if parametros else None
        cursor = self._con.cursor()
        try:
            cursor.execute(sentencia, params)
            if pide_id:
                fila = cursor.fetchone()
                cursor.close()
                return _ResultadoPostgres(None, fila)
        except Exception as exc:
            cursor.close()
            if isinstance(exc, (self._psycopg.OperationalError,
                                self._psycopg.InterfaceError)):
                self._descartar()
            raise self._traducir(exc) from exc
        return _ResultadoPostgres(cursor)

    def executescript(self, guion: str):
        """Ejecuta sentencia por sentencia (psycopg no acepta varias)."""
        for sentencia in _sentencias(guion):
            self.execute(sentencia)


# Esquemas ya creados en este proceso: evita 6 DDL por cada consulta.
_ESQUEMA_VERIFICADO: set = set()


def _conexion():
    """Devuelve la conexión activa: Postgres si hay URL, si no SQLite.

    Mismo contrato de siempre: ``with _conexion() as con`` hace commit al
    salir bien y rollback si algo falla.
    """
    url = _url_postgres()
    if url:
        clave = (url, _esquema_temporal())
        con = _ConexionPostgres(url, clave)
        if clave not in _ESQUEMA_VERIFICADO:
            try:
                con.executescript(_ESQUEMA_POSTGRES)
                con.commit()   # el DDL queda guardado aunque el que llamó
            except Exception:  # no llegue a hacer commit
                con.close()
                raise
            _ESQUEMA_VERIFICADO.add(clave)
        return con
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, factory=_ConexionSQLite)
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

# El mismo esquema para Postgres: sólo cambia el autoincremental (los
# tipos quedan TEXT/INTEGER/REAL igual que en SQLite, sin conversiones).
_ESQUEMA_POSTGRES = ESQUEMA.replace(
    "INTEGER PRIMARY KEY AUTOINCREMENT",
    "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")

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
        con.executescript(_ESQUEMA_POSTGRES if _url_postgres() else ESQUEMA)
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
        except ErrorIntegridad:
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
