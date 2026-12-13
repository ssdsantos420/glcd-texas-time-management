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
from math import asin, cos, radians, sin, sqrt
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
                            "marcajes", "tiendas", "recibos_visita",
                            "llegadas"})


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
# Con más de 5 s ociosa se hace un SELECT 1 antes de reutilizarla: cuesta
# ~160 ms pero evita reusar una conexión que el servidor ya cerró.
_PING_DESDE_SEG = 5.0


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
        # Con el pooler de transacciones (puerto 6543) no se pueden usar
        # sentencias preparadas: hay que decírselo a psycopg.
        if ":6543" in url:
            opciones["prepare_threshold"] = None
        opciones.setdefault("connect_timeout", 15)
        # Reintento corto: el pooler de Supabase corta conexiones cuando hay
        # mucha concurrencia o la red parpadea. Un fallo transitorio no debe
        # mostrarse como pantalla de error.
        for intento in range(1, 4):
            try:
                self._con = psycopg.connect(url, row_factory=dict_row, **opciones)
                break
            except psycopg.OperationalError:
                if intento == 3:
                    raise
                time.sleep(0.4 * intento)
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
        # El hash del esquema entra en la clave: si una versión nueva de
        # la app agrega una tabla (bloque 2, bloque 3…), el DDL se vuelve
        # a correr una vez por proceso y la tabla se crea sola. Sin esto,
        # un proceso que ya había verificado el esquema nunca crearía las
        # tablas nuevas.
        clave = (url, _esquema_temporal(), hash(_ESQUEMA_POSTGRES))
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
CREATE TABLE IF NOT EXISTS recibos_visita (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    imagen BLOB NOT NULL,
    tipo_mime TEXT NOT NULL DEFAULT 'image/jpeg',
    orden INTEGER NOT NULL DEFAULT 1,
    momento TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llegadas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    orden INTEGER NOT NULL DEFAULT 1,
    momento TEXT NOT NULL,
    lat REAL,
    lon REAL,
    precision_m REAL,
    visita_id INTEGER REFERENCES visitas(id)
);
"""

# El mismo esquema para Postgres: sólo cambia el autoincremental y el
# binario (los tipos quedan TEXT/INTEGER/REAL igual que en SQLite, sin
# conversiones).
_ESQUEMA_POSTGRES = ESQUEMA.replace(
    "INTEGER PRIMARY KEY AUTOINCREMENT",
    "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
).replace("imagen BLOB", "imagen BYTEA")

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


def _validar_password(password: str) -> None:
    """Reglas mínimas de contraseña, comunes a crear y cambiar.

    La lista de prohibidas compara exacto, así que no alcanza: hay que
    rechazar también las claves evidentes (sólo números, una sola letra
    repetida o las de siempre), porque son las que se ponen cuando hay prisa.
    """
    pw = password or ""
    if len(pw) < 8:
        raise ValueError("La contraseña debe tener al menos 8 caracteres.")
    if pw.lower() in CONTRASENAS_PROHIBIDAS:
        raise ValueError("Esa contraseña está en la lista de contraseñas "
                         "por defecto prohibidas.")
    if pw.isdigit():
        raise ValueError("La contraseña no puede ser sólo números.")
    if len(set(pw)) == 1:
        raise ValueError("La contraseña no puede ser una sola letra repetida.")
    faciles = ("password", "contrasena", "12345678", "qwerty123",
               "administrador", "merchandiser", "glcdtexas")
    if pw.lower() in faciles:
        raise ValueError("Esa contraseña es demasiado fácil de adivinar.")


def crear_usuario(nombre: str, usuario: str, rol: str, password: str) -> int:
    _validar_password(password)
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


def cambiar_password(uid: int, password: str) -> None:
    """Cambia la contraseña de un usuario.

    Aplica las mismas reglas que al crear la cuenta: mínimo 8 caracteres y
    nada de contraseñas por defecto. Se usa tanto para "cambiar mi clave"
    como para que un admin restablezca la de otra persona.
    """
    _validar_password(password)
    with _conexion() as con:
        cur = con.execute("UPDATE usuarios SET password_hash=? WHERE id=?",
                          (_hash_pw(password), uid))
        if cur.rowcount == 0:
            raise ValueError("Ese usuario no existe.")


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


# --------------------------------------------------- comprobantes (B2)
# La foto del comprobante vive DENTRO de la base (BLOB/BYTEA): el disco
# de Streamlit Cloud se borra y así el respaldo las incluye. Los listados
# nunca traen los bytes: traer 8 fotos de 100 KB en el celular arruina la
# pantalla. Para los bytes está obtener_imagen_recibo().
def crear_recibo(visita_id: int, imagen: bytes,
                 tipo_mime: str = "image/jpeg") -> int:
    """Guarda un comprobante de la visita y devuelve su id.

    El ``orden`` se calcula solo (1, 2, 3…) para respetar el orden de las
    hojas tal como las sacó el merchandiser.
    """
    if not imagen:
        raise ValueError("El comprobante llegó vacío: no se guarda.")
    momento = ahora().isoformat()
    with _conexion() as con:
        fila = con.execute(
            "SELECT COALESCE(MAX(orden), 0) + 1 AS siguiente "
            "FROM recibos_visita WHERE visita_id=?", (visita_id,)).fetchone()
        orden = fila["siguiente"] if fila else 1
        cur = con.execute(
            "INSERT INTO recibos_visita (visita_id,imagen,tipo_mime,orden,"
            "momento) VALUES (?,?,?,?,?)",
            (visita_id, imagen, tipo_mime or "image/jpeg", orden, momento))
        return cur.lastrowid


def listar_recibos(visita_id: int) -> list[dict]:
    """Comprobantes de una visita, SIN los bytes (id, orden y momento)."""
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT id, orden, momento FROM recibos_visita "
            "WHERE visita_id=? ORDER BY orden, id", (visita_id,))]


def recibos_por_visita(visita_ids: list[int]) -> dict:
    """Igual que listar_recibos pero para muchas visitas y de una sola vez.

    Devuelve ``{visita_id: [ {id, orden, momento}, ... ]}``. Lo usa el PDF
    para no hacer una consulta por visita (en la nube cada consulta cruza
    internet).
    """
    ids = [int(v) for v in (visita_ids or [])]
    if not ids:
        return {}
    marcas = ",".join("?" for _ in ids)
    with _conexion() as con:
        filas = con.execute(
            f"SELECT visita_id, id, orden, momento FROM recibos_visita "
            f"WHERE visita_id IN ({marcas}) ORDER BY visita_id, orden, id",
            tuple(ids)).fetchall()
    agrupado: dict = {}
    for f in filas:
        agrupado.setdefault(f["visita_id"], []).append(
            {"id": f["id"], "orden": f["orden"], "momento": f["momento"]})
    return agrupado


def obtener_imagen_recibo(recibo_id: int):
    """Trae los bytes de un comprobante: {'imagen', 'tipo_mime'} o None."""
    with _conexion() as con:
        fila = con.execute(
            "SELECT imagen, tipo_mime FROM recibos_visita WHERE id=?",
            (recibo_id,)).fetchone()
    if fila is None:
        return None
    imagen = fila["imagen"]
    if isinstance(imagen, memoryview):      # SQLite puede devolver memoryview
        imagen = bytes(imagen)
    return {"imagen": imagen, "tipo_mime": fila["tipo_mime"]}


def eliminar_recibo(recibo_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM recibos_visita WHERE id=?", (recibo_id,))


def contar_recibos(visita_id: int) -> int:
    """Cuántos comprobantes tiene la visita (0 = sin comprobante)."""
    with _conexion() as con:
        fila = con.execute(
            "SELECT COUNT(*) AS n FROM recibos_visita WHERE visita_id=?",
            (visita_id,)).fetchone()
    return fila["n"] if fila else 0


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


# --------------------------------------- llegadas y millas (B3)
# El botón "Llegué a la tienda" guarda un punto confirmado por la persona
# (no hay rastreo en segundo plano: el navegador deja de enviar ubicación
# cuando se apaga la pantalla). Las millas se estiman con haversine entre
# los puntos consecutivos del día, nunca se presentan como odómetro.
FACTOR_RUTA = 1.30          # el recorrido por calle es mayor que la recta
PRECISION_CONFIABLE_M = 500.0
RADIO_TIERRA_MILLAS = 3958.8


def distancia_millas(lat1, lon1, lat2, lon2) -> float:
    """Distancia geográfica entre dos puntos, en millas (haversine)."""
    if None in (lat1, lon1, lat2, lon2):
        return 0.0
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)
    a = (sin(dphi / 2) ** 2
         + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2)
    return 2 * RADIO_TIERRA_MILLAS * asin(sqrt(min(1.0, a)))


def registrar_llegada(uid: int, orden: int = None, lat: float = None,
                      lon: float = None, precision_m: float = None) -> dict:
    """Registra la llegada a una tienda y devuelve la fila guardada.

    - ``orden`` identifica la tienda dentro del día (1, 2, 3…). Si se
      toca dos veces el botón para la misma tienda, se **actualiza** la
      llegada anterior en lugar de duplicarla.
    - Sin ``orden`` se usa el siguiente número del día.
    - Sin GPS se guarda igual, con lat/lon nulos ("sin ubicación").
    """
    fecha = hoy()
    momento = ahora().isoformat()
    with _conexion() as con:
        if orden is None:
            fila = con.execute(
                "SELECT COALESCE(MAX(orden), 0) + 1 AS siguiente "
                "FROM llegadas WHERE usuario_id=? AND fecha=?",
                (uid, fecha)).fetchone()
            orden = fila["siguiente"] if fila else 1
        orden = int(orden)
        fila = con.execute(
            "SELECT id FROM llegadas WHERE usuario_id=? AND fecha=? "
            "AND orden=?", (uid, fecha, orden)).fetchone()
        if fila:
            con.execute(
                "UPDATE llegadas SET momento=?, lat=?, lon=?, precision_m=? "
                "WHERE id=?",
                (momento, lat, lon, precision_m, fila["id"]))
            llegada_id = fila["id"]
        else:
            cur = con.execute(
                "INSERT INTO llegadas (fecha,usuario_id,orden,momento,lat,"
                "lon,precision_m) VALUES (?,?,?,?,?,?,?)",
                (fecha, uid, orden, momento, lat, lon, precision_m))
            llegada_id = cur.lastrowid
        guardada = con.execute(
            "SELECT * FROM llegadas WHERE id=?", (llegada_id,)).fetchone()
    return dict(guardada)


def listar_llegadas(uid: int = None, fecha: str = None) -> list[dict]:
    """Llegadas del día (con el nombre de la tienda, si ya tiene visita)."""
    sql = ("SELECT l.*, v.tienda AS tienda, v.hora_inicio AS hora_inicio "
           "FROM llegadas l LEFT JOIN visitas v ON v.id = l.visita_id")
    condiciones, args = [], []
    if uid is not None:
        condiciones.append("l.usuario_id=?")
        args.append(uid)
    if fecha is not None:
        condiciones.append("l.fecha=?")
        args.append(fecha)
    if condiciones:
        sql += " WHERE " + " AND ".join(condiciones)
    sql += " ORDER BY l.fecha, l.orden, l.id"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(args))]


def vincular_llegada(uid: int, fecha: str, orden: int,
                     visita_id: int) -> None:
    """Ata la llegada de esa tienda a la visita que se acaba de registrar."""
    with _conexion() as con:
        con.execute(
            "UPDATE llegadas SET visita_id=? WHERE usuario_id=? AND "
            "fecha=? AND orden=?", (visita_id, uid, fecha, orden))


def _precision_ok(precision) -> bool:
    """True si la precisión informada alcanza para confiar en el punto."""
    if precision is None:
        return True      # el clock in/out no informa precisión
    try:
        return float(precision) <= PRECISION_CONFIABLE_M
    except (TypeError, ValueError):
        return True


def millas_del_dia(uid: int, fecha: str) -> dict:
    """Millas del día sumando los tramos entre puntos consecutivos.

    Puntos, en orden: clock in → llegadas → clock out. Devuelve las millas
    directas, las estimadas de manejo (× factor de ruta), los tramos y los
    avisos (falta clock in/out, precisión mala).
    """
    with _conexion() as con:
        marcajes = [dict(f) for f in con.execute(
            "SELECT tipo, momento, lat, lon FROM marcajes "
            "WHERE usuario_id=? AND fecha=? ORDER BY momento, id",
            (uid, fecha))]
        llegadas = [dict(f) for f in con.execute(
            "SELECT l.*, v.tienda AS tienda FROM llegadas l "
            "LEFT JOIN visitas v ON v.id = l.visita_id "
            "WHERE l.usuario_id=? AND l.fecha=? ORDER BY l.orden, l.id",
            (uid, fecha))]
    entradas = [m for m in marcajes if m["tipo"] == "in"]
    salidas = [m for m in marcajes if m["tipo"] == "out"]
    puntos: list[dict] = []
    avisos: list[str] = []

    if entradas:
        e = entradas[0]
        puntos.append({"tipo": "clock in", "momento": e["momento"],
                       "lat": e["lat"], "lon": e["lon"],
                       "precision_m": None,
                       "etiqueta": "Entrada " + _hhmm(e["momento"])})
    else:
        avisos.append("Falta el clock in: se cuenta desde la primera "
                      "llegada.")
    for llegada in llegadas:
        tienda = llegada.get("tienda") or ""
        etiqueta = "Llegada " + str(llegada["orden"]) + " " + \
                   _hhmm(llegada["momento"])
        if tienda:
            etiqueta += " · " + tienda
        if llegada["lat"] is None:
            etiqueta += " (sin ubicación)"
        puntos.append({"tipo": "llegada", "momento": llegada["momento"],
                       "lat": llegada["lat"], "lon": llegada["lon"],
                       "precision_m": llegada["precision_m"],
                       "llegada_id": llegada["id"],
                       "visita_id": llegada["visita_id"],
                       "tienda": tienda, "etiqueta": etiqueta})
    if salidas:
        s = salidas[-1]
        puntos.append({"tipo": "clock out", "momento": s["momento"],
                       "lat": s["lat"], "lon": s["lon"],
                       "precision_m": None,
                       "etiqueta": "Salida " + _hhmm(s["momento"])})
    elif llegadas:
        avisos.append("Falta el clock out: se cuenta hasta la última "
                      "llegada.")

    tramos: list[dict] = []
    acumulado = 0.0
    for i, (a, b) in enumerate(zip(puntos, puntos[1:]), start=1):
        millas = distancia_millas(a["lat"], a["lon"], b["lat"], b["lon"])
        acumulado += millas
        confiable = _precision_ok(a["precision_m"]) and \
            _precision_ok(b["precision_m"])
        if not confiable:
            avisos.append(f"Tramo {i} con precisión peor a "
                          f"{int(PRECISION_CONFIABLE_M)} m: poco confiable.")
        tramos.append({"numero": i, "desde": a["etiqueta"],
                       "hasta": b["etiqueta"], "millas": millas,
                       "acumulado": acumulado, "confiable": confiable})

    sin_visita = [l for l in llegadas if not l["visita_id"]]
    if sin_visita:
        avisos.append(f"{len(sin_visita)} llegada(s) sin reporte "
                      "registrado.")
    return {
        "fecha": fecha,
        "millas_directas": acumulado,
        "factor_ruta": FACTOR_RUTA,
        "millas_estimadas": acumulado * FACTOR_RUTA,
        "puntos": puntos,
        "tramos": tramos,
        "avisos": avisos,
        "llegadas": llegadas,
        "sin_visita": sin_visita,
    }


def _hhmm(momento: str) -> str:
    """'2026-12-13T08:41:02-06:00' -> '08:41'."""
    if not momento:
        return "--:--"
    return momento[11:16] if len(momento) >= 16 else momento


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
