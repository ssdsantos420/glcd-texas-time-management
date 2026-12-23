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
import json
import os
import re
import secrets as _secrets
import sqlite3
import threading
import time
import unicodedata
import urllib.request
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
                            "llegadas", "creditos", "fotos_credito",
                            "ajustes_millas", "sucesos_visita",
                            "fotos_suceso", "productos", "visita_productos",
                            "visita_acuerdos", "visita_tareas", "pods",
                            "gastos", "gastos_fotos", "eventos_dia",
                            "notas_rapidas", "sesiones_dispositivo",
                            "novedades", "solicitudes_hora",
                            "embarques", "comentarios_embarque"})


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
        clave = (url, _esquema_temporal(),
                 hash((_ESQUEMA_POSTGRES, _COLUMNAS_NUEVAS)))
        con = _ConexionPostgres(url, clave)
        if clave not in _ESQUEMA_VERIFICADO:
            try:
                con.executescript(_ESQUEMA_POSTGRES)
                _asegurar_columnas(con, postgres=True)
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
    _asegurar_columnas(con, postgres=False)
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
    lon REAL,
    solo_venta INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS incidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id),
    tipo TEXT NOT NULL,
    sku TEXT NOT NULL,
    cantidad INTEGER NOT NULL DEFAULT 1,
    descripcion TEXT,
    foto TEXT,
    resuelta INTEGER NOT NULL DEFAULT 0,
    categoria TEXT NOT NULL DEFAULT 'otro'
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
    lon REAL,
    precision_m REAL,
    millas_ruta REAL,
    minutos_ruta REAL,
    calculado_en TEXT,
    metodo TEXT
);
CREATE TABLE IF NOT EXISTS sucesos_visita (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    momento TEXT NOT NULL,
    texto TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fotos_suceso (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    suceso_id INTEGER NOT NULL REFERENCES sucesos_visita(id) ON DELETE CASCADE,
    imagen BLOB,
    tipo_mime TEXT,
    orden INTEGER NOT NULL DEFAULT 1,
    momento TEXT NOT NULL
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
    visita_id INTEGER REFERENCES visitas(id),
    millas_ruta REAL,
    minutos_ruta REAL,
    calculado_en TEXT,
    metodo TEXT
);
CREATE TABLE IF NOT EXISTS ajustes_millas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    millas_odometro REAL NOT NULL,
    nota TEXT,
    momento TEXT NOT NULL,
    UNIQUE(usuario_id, fecha)
);
CREATE TABLE IF NOT EXISTS creditos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    tienda TEXT NOT NULL,
    numero_recibo TEXT,
    motivo TEXT NOT NULL DEFAULT 'vencido',
    cajas INTEGER NOT NULL,
    descripcion TEXT,
    monto REAL,
    estado TEXT NOT NULL DEFAULT 'en_casa',
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    momento TEXT NOT NULL,
    notas TEXT
);
CREATE TABLE IF NOT EXISTS fotos_credito (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    credito_id INTEGER NOT NULL REFERENCES creditos(id) ON DELETE CASCADE,
    imagen BLOB NOT NULL,
    tipo_mime TEXT NOT NULL DEFAULT 'image/jpeg',
    orden INTEGER NOT NULL DEFAULT 1,
    momento TEXT NOT NULL
);
-- Bloque 7: expediente de la tienda (catálogo, productos, acuerdos,
-- checklist y datos del POD). Las fotos del POD siguen en recibos_visita.
CREATE TABLE IF NOT EXISTS productos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    upc TEXT,
    sku TEXT,
    categoria TEXT,
    activo INTEGER NOT NULL DEFAULT 1,
    alias TEXT,
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visita_productos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    producto_id INTEGER REFERENCES productos(id),
    texto_original TEXT NOT NULL,
    cantidad REAL NOT NULL DEFAULT 1,
    estado TEXT NOT NULL DEFAULT 'trabajado',
    momento TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visita_acuerdos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL DEFAULT 'acuerdo',
    texto TEXT NOT NULL,
    producto_id INTEGER REFERENCES productos(id),
    cantidad REAL,
    momento TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visita_tareas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    nombre TEXT NOT NULL,
    hecha INTEGER NOT NULL DEFAULT 0,
    orden INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visita_id INTEGER NOT NULL UNIQUE REFERENCES visitas(id) ON DELETE CASCADE,
    numero_factura TEXT,
    monto REAL,
    unidades INTEGER,
    fecha_factura TEXT,
    fecha_recibida TEXT,
    paginas INTEGER,
    paginas_factura INTEGER,
    momento TEXT NOT NULL
);
-- Bloque 10: gastos por día y eventos de días sin ruta.
CREATE TABLE IF NOT EXISTS gastos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    usuario_id INTEGER NOT NULL,
    concepto TEXT NOT NULL,
    descripcion TEXT,
    monto REAL,
    nota TEXT,
    momento TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gastos_fotos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gasto_id INTEGER NOT NULL REFERENCES gastos(id) ON DELETE CASCADE,
    imagen BLOB NOT NULL,
    tipo_mime TEXT NOT NULL,
    orden INTEGER NOT NULL DEFAULT 0,
    momento TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS eventos_dia (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    usuario_id INTEGER NOT NULL,
    titulo TEXT NOT NULL,
    texto TEXT,
    momento TEXT NOT NULL
);
-- Bloque 11: notas rápidas para capturar ahora y clasificar después
-- (el dueño procrastina: la captura no puede exigir nada).
CREATE TABLE IF NOT EXISTS notas_rapidas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL,
    texto TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente',
    creado TEXT NOT NULL,
    procesado TEXT
);
-- Bloque 7.1: sesiones persistentes ("recordar este dispositivo").
CREATE TABLE IF NOT EXISTS sesiones_dispositivo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    dispositivo TEXT,
    creado TEXT NOT NULL,
    expira TEXT NOT NULL,
    ultimo_uso TEXT,
    revocado INTEGER NOT NULL DEFAULT 0
);
-- Novedades del día: cambio de parada y notas merch <-> admin.
CREATE TABLE IF NOT EXISTS novedades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    usuario_id INTEGER NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'nota',
    tienda TEXT,
    texto TEXT NOT NULL,
    resuelta INTEGER NOT NULL DEFAULT 0,
    momento TEXT NOT NULL
);
-- Correcciones de hora (clock out olvidado o mal cargado): el merch
-- solicita y el admin aprueba o rechaza.
CREATE TABLE IF NOT EXISTS solicitudes_hora (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL,
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL,
    hora_nueva TEXT NOT NULL,
    hora_original TEXT,
    motivo TEXT,
    estado TEXT NOT NULL DEFAULT 'pendiente',
    admin_id INTEGER,
    creado TEXT NOT NULL,
    decidido TEXT
);
-- Bloque 11: espejo de los embarques de GLCD (solo lectura) y comentarios
-- propios sobre esos pedidos.
CREATE TABLE IF NOT EXISTS embarques (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    orden_id TEXT NOT NULL UNIQUE,
    tienda TEXT,
    city TEXT,
    state TEXT,
    zip TEXT,
    street TEXT,
    banner TEXT,
    grupo TEXT,
    prio TEXT,
    est TEXT,
    n_cajas INTEGER,
    cajas_conf INTEGER,
    ent INTEGER,
    f_ultimo TEXT,
    f_envio TEXT,
    f_entrega TEXT,
    ups_st TEXT,
    inv TEXT,
    adicional TEXT,
    exc TEXT,
    cajas TEXT,
    activo INTEGER NOT NULL DEFAULT 1,
    consultado TEXT
);
CREATE TABLE IF NOT EXISTS comentarios_embarque (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    orden_id TEXT NOT NULL,
    usuario_id INTEGER NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'comentario',
    texto TEXT NOT NULL,
    resuelta INTEGER NOT NULL DEFAULT 0,
    momento TEXT NOT NULL
);
"""

# El mismo esquema para Postgres: sólo cambia el autoincremental y el
# binario (los tipos quedan TEXT/INTEGER/REAL igual que en SQLite, sin
# conversiones).
_ESQUEMA_POSTGRES = ESQUEMA.replace(
    "INTEGER PRIMARY KEY AUTOINCREMENT",
    "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
).replace("imagen BLOB", "imagen BYTEA")

# Columnas agregadas después de que la tabla ya existía (bloque 3.1).
# SQLite no tiene "ADD COLUMN IF NOT EXISTS": se revisa y se agrega si
# falta, así una base vieja se actualiza sola al conectarse.
_COLUMNAS_NUEVAS = (
    ("llegadas", "millas_ruta", "REAL"),
    ("llegadas", "minutos_ruta", "REAL"),
    ("llegadas", "calculado_en", "TEXT"),
    ("llegadas", "metodo", "TEXT"),
    ("marcajes", "millas_ruta", "REAL"),
    ("marcajes", "minutos_ruta", "REAL"),
    ("marcajes", "calculado_en", "TEXT"),
    ("marcajes", "metodo", "TEXT"),
    ("marcajes", "precision_m", "REAL"),
    # Bloque 7:
    ("incidencias", "categoria", "TEXT NOT NULL DEFAULT 'otro'"),
    ("visitas", "solo_venta", "INTEGER NOT NULL DEFAULT 0"),
    ("productos", "sku", "TEXT"),
    ("productos", "categoria", "TEXT"),
)


def _columnas_existentes(con, tabla: str, postgres: bool) -> set:
    if postgres:
        filas = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name=? AND table_schema=current_schema()",
            (tabla,)).fetchall()
        return {f["column_name"] for f in filas}
    filas = con.execute(f"PRAGMA table_info({tabla})").fetchall()
    return {f["name"] for f in filas}


def _asegurar_columnas(con, postgres: bool) -> None:
    """Auto-migración: agrega las columnas nuevas si la tabla es vieja."""
    for tabla, columna, tipo in _COLUMNAS_NUEVAS:
        if columna not in _columnas_existentes(con, tabla, postgres):
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")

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
    # Nueva contraseña: las sesiones viejas dejan de valer (bloque 7.1).
    revocar_sesiones_usuario(uid)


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
def buscar_visita_igual(ruta_id: int, tienda: str, hora_inicio: str,
                        hora_fin: str, tipo: str):
    """Id de una visita ya registrada con los mismos datos, o None (B5).

    Un doble toque de "Guardar visita" o reenviar el mismo formulario no
    puede crear una segunda visita: esta búsqueda es la que lo detecta.
    """
    with _conexion() as con:
        fila = con.execute(
            "SELECT id FROM visitas WHERE ruta_id=? AND tienda=? AND "
            "hora_inicio=? AND hora_fin=? AND tipo=? ORDER BY id LIMIT 1",
            (ruta_id, tienda, hora_inicio, hora_fin, tipo)).fetchone()
    return int(fila["id"]) if fila else None


def registrar_visita(ruta_id: int, tienda: str, hora_inicio: str,
                     hora_fin: str, tipo: str, notas: str = None,
                     lat: float = None, lon: float = None,
                     llegada_id: int = None,
                     permitir_repetida: bool = False) -> int:
    """Registra una visita y devuelve su id.

    Bloque 5: si ya existe una visita en la misma ruta con la misma
    tienda, hora de inicio, hora de fin y tipo, **no se inserta otra**:
    se devuelve la existente (doble toque o reenvío no duplica visitas).
    ``permitir_repetida=True`` deja crear duplicados a propósito (pruebas
    y casos especiales).

    Bloque 5: si se pasa ``llegada_id`` (la llegada de "Llegué a la
    tienda"), la visita **hereda su ubicación** y queda atada a esa
    llegada en la misma transacción: o se guarda todo o no se guarda
    nada. Si no se pasan lat/lon, se usan los de la llegada.
    """
    with _conexion() as con:
        if not permitir_repetida:
            fila = con.execute(
                "SELECT id FROM visitas WHERE ruta_id=? AND tienda=? AND "
                "hora_inicio=? AND hora_fin=? AND tipo=? ORDER BY id LIMIT 1",
                (ruta_id, tienda, hora_inicio, hora_fin, tipo)).fetchone()
            if fila is not None:
                if llegada_id is not None:
                    con.execute(
                        "UPDATE llegadas SET visita_id=? WHERE id=? AND "
                        "visita_id IS NULL", (fila["id"], llegada_id))
                return int(fila["id"])
        if llegada_id is not None:
            llegada = con.execute(
                "SELECT * FROM llegadas WHERE id=?", (llegada_id,)).fetchone()
            if llegada is None:
                raise ValueError("La llegada no existe.")
            ruta = con.execute("SELECT * FROM rutas WHERE id=?",
                               (ruta_id,)).fetchone()
            if ruta is not None and (
                    llegada["usuario_id"] != ruta["usuario_id"]
                    or llegada["fecha"] != ruta["fecha"]):
                raise ValueError("La llegada no corresponde a esta ruta.")
            if lat is None and lon is None:
                lat, lon = llegada["lat"], llegada["lon"]
        cur = con.execute(
            "INSERT INTO visitas (ruta_id,tienda,hora_inicio,hora_fin,"
            "tipo,notas,lat,lon) VALUES (?,?,?,?,?,?,?,?)",
            (ruta_id, tienda, hora_inicio, hora_fin, tipo, notas, lat, lon))
        visita_id = cur.lastrowid
        if llegada_id is not None:
            con.execute("UPDATE llegadas SET visita_id=? WHERE id=?",
                        (visita_id, llegada_id))
        return visita_id


def llegada_pendiente(uid: int, fecha: str) -> dict:
    """Última llegada del día que todavía no tiene visita (bloque 5).

    Es la que ancla el formulario de visita: tienda y hora quedan fijas a
    lo que se registró al tocar "Llegué a la tienda".
    """
    with _conexion() as con:
        fila = con.execute(
            "SELECT * FROM llegadas WHERE usuario_id=? AND fecha=? AND "
            "visita_id IS NULL ORDER BY momento DESC, id DESC LIMIT 1",
            (uid, fecha)).fetchone()
    return dict(fila) if fila else None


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
                     descripcion: str = None, foto_rel: str = None,
                     categoria: str = "otro") -> int:
    """Crea una incidencia. ``categoria`` es la tipificación del bloque 7
    (powerwing_ocupado, gerente_no_disponible, ...); por defecto "otro",
    igual que las incidencias viejas."""
    if categoria not in CATEGORIAS_INCIDENCIA:
        raise ValueError(f"Categoría inválida: {categoria!r}.")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO incidencias (visita_id,tipo,sku,cantidad,"
            "descripcion,foto,resuelta,categoria) VALUES (?,?,?,?,?,?,0,?)",
            (visita_id, tipo, (sku or "").strip().upper(), cantidad,
             descripcion, foto_rel, categoria))
        return cur.lastrowid


def actualizar_categoria_incidencia(iid: int, categoria: str) -> None:
    """Tipifica (o re-tipifica) una incidencia existente."""
    if categoria not in CATEGORIAS_INCIDENCIA:
        raise ValueError(f"Categoría inválida: {categoria!r}.")
    with _conexion() as con:
        con.execute("UPDATE incidencias SET categoria=? WHERE id=?",
                    (categoria, iid))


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


# --------------------------------- expediente de la tienda (B7)
# Catálogo de productos, líneas de producto por visita, acuerdos, checklist
# y datos del POD. Lo que no se reconoce contra el catálogo se guarda con
# producto_id nulo y se marca: NUNCA se corrige en silencio.
ESTADOS_PRODUCTO = ("trabajado", "pedido", "credito", "planograma")
ETIQUETAS_ESTADO_PRODUCTO = {
    "trabajado": "Trabajado",
    "pedido": "Pedido",
    "credito": "Crédito",
    "planograma": "Planograma",
}
TIPOS_ACUERDO = ("prueba", "programa", "acuerdo")
ETIQUETAS_TIPO_ACUERDO = {
    "prueba": "Prueba",
    "programa": "Programa",
    "acuerdo": "Acuerdo",
}
CATEGORIAS_INCIDENCIA = ("powerwing_ocupado", "gerente_no_disponible",
                         "cambio_gerencia", "bloqueo_temporal",
                         "tienda_cancelada", "faltante_pod", "otro")
ETIQUETAS_CATEGORIA_INCIDENCIA = {
    "powerwing_ocupado": "Powerwing ocupado",
    "gerente_no_disponible": "Gerente no disponible",
    "cambio_gerencia": "Cambio de gerencia",
    "bloqueo_temporal": "Bloqueo temporal",
    "tienda_cancelada": "Tienda cancelada",
    "faltante_pod": "Faltante de POD",
    "otro": "Otro",
}
# Checklist sugerido por visita (el admin puede agregar o quitar).
TAREAS_SUGERIDAS = (
    "Check-in",
    "POD",
    "Merch",
    "Imprimir check-in",
    "Caja UPS",
    "Display Arymar",
    "Orden telefónica con el Sr. Luis",
)


# ------------------------------------------- créditos de tienda (B4)
# Mercancía que sale de la tienda porque caducó o salió del planograma.
# GLCD es responsable y la tienda da un recibo de crédito. El monto es
# OPCIONAL a propósito: hay recibos que solo traen cajas y producto, y el
# sistema no puede exigir un dato que el papel no tiene.
ESTADOS_CREDITO = ("en_casa", "entregado_glcd", "acreditado")
MOTIVOS_CREDITO = ("vencido", "planograma", "otro")
ETIQUETAS_ESTADO_CREDITO = {
    "en_casa": "En casa",
    "entregado_glcd": "Entregado a GLCD",
    "acreditado": "Acreditado",
}


def _monto_o_none(valor):
    """Convierte el monto a número; vacío -> None; texto inválido -> error.

    Acepta "125", "125.50", "$1,250.00" y "1,50". Si el usuario escribe
    algo que no es un número se avisa en vez de guardar un dato falso.
    """
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return round(float(valor), 2)
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if not texto:
        return None
    if "," in texto and "." in texto:
        texto = texto.replace(",", "")
    else:
        texto = texto.replace(",", ".")
    try:
        return round(float(texto), 2)
    except ValueError:
        raise ValueError("Monto inválido: usa solo números, por ejemplo "
                         "125.50 (o dejalo vacío si el recibo no lo trae).")


def crear_credito(uid: int, fecha: str, tienda: str, cajas: int,
                  motivo: str = "vencido", numero_recibo: str = None,
                  descripcion: str = None, monto=None,
                  estado: str = "en_casa", notas: str = None) -> int:
    """Guarda un crédito de tienda y devuelve su id.

    ``cajas`` tiene que ser mayor que cero. ``monto`` puede quedar vacío
    (None) y entonces no suma dinero en los totales.
    """
    try:
        int(cajas)
    except (TypeError, ValueError):
        raise ValueError("Las cajas tienen que ser un número entero.")
    if int(cajas) <= 0:
        raise ValueError("Las cajas tienen que ser más de cero.")
    if motivo not in MOTIVOS_CREDITO:
        raise ValueError(f"Motivo inválido: {motivo!r}.")
    if estado not in ESTADOS_CREDITO:
        raise ValueError(f"Estado inválido: {estado!r}.")
    tienda = (tienda or "").strip()
    if not tienda:
        raise ValueError("Falta la tienda.")
    try:
        datetime.strptime((fecha or "").strip(), "%Y-%m-%d")
    except ValueError:
        raise ValueError("Fecha inválida: usa AAAA-MM-DD.")
    momento = ahora().isoformat()
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO creditos (fecha,tienda,numero_recibo,motivo,cajas,"
            "descripcion,monto,estado,usuario_id,momento,notas) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (fecha.strip(), tienda, (numero_recibo or "").strip() or None,
             motivo, int(cajas), (descripcion or "").strip() or None,
             _monto_o_none(monto), estado, uid, momento, notas))
        return cur.lastrowid


def obtener_credito(cid: int):
    with _conexion() as con:
        fila = con.execute("SELECT * FROM creditos WHERE id=?",
                           (cid,)).fetchone()
    return dict(fila) if fila else None


def cambiar_estado_credito(cid: int, estado: str) -> None:
    if estado not in ESTADOS_CREDITO:
        raise ValueError(f"Estado inválido: {estado!r}.")
    with _conexion() as con:
        con.execute("UPDATE creditos SET estado=? WHERE id=?",
                    (estado, cid))


def _filtros_creditos(estado=None, tienda=None, desde=None, hasta=None,
                      uid=None):
    """Cláusula WHERE y argumentos compartidos por listado y totales."""
    condiciones, args = [], []
    if estado:
        condiciones.append("estado=?")
        args.append(estado)
    if tienda:
        condiciones.append("tienda=?")
        args.append(tienda)
    if desde:
        condiciones.append("fecha>=?")
        args.append(desde)
    if hasta:
        condiciones.append("fecha<=?")
        args.append(hasta)
    if uid is not None:
        condiciones.append("usuario_id=?")
        args.append(uid)
    return (" WHERE " + " AND ".join(condiciones)) if condiciones else "", \
        tuple(args)


def listar_creditos(estado: str = None, tienda: str = None,
                    desde: str = None, hasta: str = None,
                    uid: int = None) -> list[dict]:
    """Créditos filtrados, del más nuevo al más viejo (sin fotos)."""
    where, args = _filtros_creditos(estado, tienda, desde, hasta, uid)
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT * FROM creditos" + where +
            " ORDER BY fecha DESC, id DESC", args)]


def totales_creditos(estado: str = None, tienda: str = None,
                     desde: str = None, hasta: str = None,
                     uid: int = None) -> dict:
    """Totales del filtro: cajas por estado y dinero (si hay montos).

    Los totales suman CAJAS, no filas: una fila puede traer 20 cajas.
    """
    where, args = _filtros_creditos(estado, tienda, desde, hasta, uid)
    with _conexion() as con:
        filas = con.execute(
            "SELECT estado, COUNT(*) AS filas, "
            "COALESCE(SUM(cajas), 0) AS cajas, "
            "COALESCE(SUM(monto), 0) AS monto, "
            "COUNT(monto) AS con_monto "
            "FROM creditos" + where + " GROUP BY estado", args).fetchall()
    por_estado = {e: 0 for e in ESTADOS_CREDITO}
    filas_por_estado = {e: 0 for e in ESTADOS_CREDITO}
    cajas_total = 0
    monto_total = 0.0
    con_monto = 0
    filas_total = 0
    for f in filas:
        estado_fila = f["estado"] if f["estado"] in por_estado else "otro"
        if estado_fila in por_estado:
            por_estado[estado_fila] += int(f["cajas"] or 0)
            filas_por_estado[estado_fila] += int(f["filas"] or 0)
        cajas_total += int(f["cajas"] or 0)
        monto_total += float(f["monto"] or 0)
        con_monto += int(f["con_monto"] or 0)
        filas_total += int(f["filas"] or 0)
    return {
        "por_estado": por_estado,
        "filas_por_estado": filas_por_estado,
        "cajas_total": cajas_total,
        "monto_total": round(monto_total, 2),
        "con_monto": con_monto,
        "hay_montos": con_monto > 0,
        "filas": filas_total,
    }


def tiendas_de_creditos() -> list[str]:
    """Tiendas que ya tienen créditos cargados (para los filtros)."""
    with _conexion() as con:
        return [f["tienda"] for f in con.execute(
            "SELECT DISTINCT tienda FROM creditos ORDER BY tienda")]


def eliminar_credito(cid: int) -> None:
    """Borra el crédito y sus fotos en UNA transacción (nunca a medias)."""
    with _conexion() as con:
        con.execute("DELETE FROM fotos_credito WHERE credito_id=?", (cid,))
        con.execute("DELETE FROM creditos WHERE id=?", (cid,))


def crear_foto_credito(credito_id: int, imagen: bytes,
                       tipo_mime: str = "image/jpeg") -> int:
    """Guarda una foto del recibo de crédito (vive dentro de la base)."""
    if not imagen:
        raise ValueError("La foto llegó vacía: no se guarda.")
    momento = ahora().isoformat()
    with _conexion() as con:
        fila = con.execute(
            "SELECT COALESCE(MAX(orden), 0) + 1 AS siguiente "
            "FROM fotos_credito WHERE credito_id=?", (credito_id,)
        ).fetchone()
        orden = fila["siguiente"] if fila else 1
        cur = con.execute(
            "INSERT INTO fotos_credito (credito_id,imagen,tipo_mime,orden,"
            "momento) VALUES (?,?,?,?,?)",
            (credito_id, imagen, tipo_mime or "image/jpeg", orden, momento))
        return cur.lastrowid


def listar_fotos_credito(credito_id: int) -> list[dict]:
    """Fotos de un crédito SIN los bytes (id, orden y momento)."""
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT id, orden, momento FROM fotos_credito "
            "WHERE credito_id=? ORDER BY orden, id", (credito_id,))]


def fotos_por_credito(credito_ids: list[int]) -> dict:
    """Igual que listar_fotos_credito pero para muchos créditos de una vez."""
    ids = [int(c) for c in (credito_ids or [])]
    if not ids:
        return {}
    marcas = ",".join("?" for _ in ids)
    with _conexion() as con:
        filas = con.execute(
            f"SELECT credito_id, id, orden, momento FROM fotos_credito "
            f"WHERE credito_id IN ({marcas}) ORDER BY credito_id, orden, id",
            tuple(ids)).fetchall()
    agrupado: dict = {}
    for f in filas:
        agrupado.setdefault(f["credito_id"], []).append(
            {"id": f["id"], "orden": f["orden"], "momento": f["momento"]})
    return agrupado


def obtener_imagen_credito(foto_id: int):
    """Bytes de una foto de crédito: {'imagen', 'tipo_mime'} o None."""
    with _conexion() as con:
        fila = con.execute(
            "SELECT imagen, tipo_mime FROM fotos_credito WHERE id=?",
            (foto_id,)).fetchone()
    if fila is None:
        return None
    imagen = fila["imagen"]
    if isinstance(imagen, memoryview):
        imagen = bytes(imagen)
    return {"imagen": imagen, "tipo_mime": fila["tipo_mime"]}


def eliminar_foto_credito(foto_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM fotos_credito WHERE id=?", (foto_id,))


def contar_fotos_credito(credito_id: int) -> int:
    with _conexion() as con:
        fila = con.execute(
            "SELECT COUNT(*) AS n FROM fotos_credito WHERE credito_id=?",
            (credito_id,)).fetchone()
    return fila["n"] if fila else 0


# ------------------------------------------------------------ gastos (bloque 10)
CONCEPTOS_GASTO = ("gasolina", "peaje", "comida", "estacionamiento",
                   "hotel", "materiales", "miscelaneos", "otro")


def crear_gasto(uid: int, fecha: str, concepto: str, monto=None,
                descripcion: str = None, nota: str = None) -> int:
    """Registra un gasto del día. El monto puede faltar (recibo perdido):
    en ese caso el gasto queda 'pendiente de confirmar' en el reporte."""
    concepto = (concepto or "otro").strip().lower()
    if concepto not in CONCEPTOS_GASTO:
        concepto = "otro"
    if monto not in (None, ""):
        try:
            monto = float(str(monto).replace("$", "").replace(",", ""))
        except (TypeError, ValueError):
            raise ValueError("El monto no es un número.")
        if monto <= 0:
            raise ValueError("El monto debe ser mayor que cero.")
    else:
        monto = None
    if monto is None and not ((descripcion or "").strip() or (nota or "").strip()):
        raise ValueError("Un gasto necesita monto o una descripción.")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO gastos (fecha,usuario_id,concepto,descripcion,monto,"
            "nota,momento) VALUES (?,?,?,?,?,?,?)",
            (fecha, uid, concepto, (descripcion or "").strip() or None,
             monto, (nota or "").strip() or None, ahora().isoformat()))
        return cur.lastrowid


def listar_gastos(fecha: str = None, uid: int = None) -> list[dict]:
    sql = "SELECT * FROM gastos"
    filtros, params = [], []
    if fecha:
        filtros.append("fecha=?")
        params.append(fecha)
    if uid is not None:
        filtros.append("usuario_id=?")
        params.append(uid)
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    sql += " ORDER BY momento, id"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(params))]


def total_gastos(fecha: str, uid: int = None) -> dict:
    """{'total': float, 'con_monto': int, 'sin_monto': int} del día."""
    gastos = listar_gastos(fecha, uid)
    total = sum(g["monto"] for g in gastos if g.get("monto") is not None)
    con_monto = sum(1 for g in gastos if g.get("monto") is not None)
    return {"total": round(total, 2), "con_monto": con_monto,
            "sin_monto": len(gastos) - con_monto}


def crear_foto_gasto(gasto_id: int, imagen: bytes,
                     tipo_mime: str = None) -> int:
    if not imagen:
        raise ValueError("La foto está vacía.")
    with _conexion() as con:
        fila = con.execute(
            "SELECT COALESCE(MAX(orden), 0) + 1 AS siguiente "
            "FROM gastos_fotos WHERE gasto_id=?", (gasto_id,)).fetchone()
        orden = fila["siguiente"] if fila else 1
        cur = con.execute(
            "INSERT INTO gastos_fotos (gasto_id,imagen,tipo_mime,orden,"
            "momento) VALUES (?,?,?,?,?)",
            (gasto_id, imagen, tipo_mime or "image/jpeg", orden,
             ahora().isoformat()))
        return cur.lastrowid


def listar_fotos_gasto(gasto_id: int) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT id, orden, momento FROM gastos_fotos "
            "WHERE gasto_id=? ORDER BY orden, id", (gasto_id,))]


def obtener_imagen_gasto(foto_id: int):
    with _conexion() as con:
        fila = con.execute(
            "SELECT imagen, tipo_mime FROM gastos_fotos WHERE id=?",
            (foto_id,)).fetchone()
    if fila is None:
        return None
    imagen = fila["imagen"]
    if isinstance(imagen, memoryview):
        imagen = bytes(imagen)
    return {"imagen": imagen, "tipo_mime": fila["tipo_mime"]}


def eliminar_foto_gasto(foto_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM gastos_fotos WHERE id=?", (foto_id,))


def crear_evento_dia(uid: int, fecha: str, titulo: str,
                     texto: str = None) -> int:
    titulo = (titulo or "").strip()
    if not titulo:
        raise ValueError("Falta el título del evento.")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO eventos_dia (fecha,usuario_id,titulo,texto,momento) "
            "VALUES (?,?,?,?,?)",
            (fecha, uid, titulo, (texto or "").strip() or None,
             ahora().isoformat()))
        return cur.lastrowid


def listar_eventos_dia(fecha: str = None, uid: int = None) -> list[dict]:
    sql = "SELECT * FROM eventos_dia"
    filtros, params = [], []
    if fecha:
        filtros.append("fecha=?")
        params.append(fecha)
    if uid is not None:
        filtros.append("usuario_id=?")
        params.append(uid)
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    sql += " ORDER BY momento, id"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(params))]


# ---------------------------------------------------- notas rápidas (bloque 11)
def crear_nota_rapida(uid: int, texto: str) -> int:
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("La nota está vacía.")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO notas_rapidas (usuario_id,texto,estado,creado) "
            "VALUES (?,?,'pendiente',?)", (uid, texto, ahora().isoformat()))
        return cur.lastrowid


def listar_notas_rapidas(estado: str = None, uid: int = None) -> list[dict]:
    sql = "SELECT * FROM notas_rapidas"
    filtros, params = [], []
    if estado:
        filtros.append("estado=?")
        params.append(estado)
    if uid is not None:
        filtros.append("usuario_id=?")
        params.append(uid)
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    sql += " ORDER BY creado DESC, id DESC"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(params))]


def cambiar_estado_nota(nota_id: int, estado: str) -> None:
    if estado not in ("pendiente", "convertida", "descartada"):
        raise ValueError("Estado de nota no válido.")
    with _conexion() as con:
        con.execute(
            "UPDATE notas_rapidas SET estado=?, procesado=? WHERE id=?",
            (estado, ahora().isoformat() if estado != "pendiente" else None,
             nota_id))


def contar_notas_pendientes(fecha: str = None, uid: int = None) -> int:
    """Notas pendientes, opcionalmente de un día (por la fecha de captura)."""
    sql = "SELECT COUNT(*) AS n FROM notas_rapidas WHERE estado='pendiente'"
    params: list = []
    if fecha:
        sql += " AND creado LIKE ?"
        params.append(fecha + "%")
    if uid is not None:
        sql += " AND usuario_id=?"
        params.append(uid)
    with _conexion() as con:
        fila = con.execute(sql, tuple(params)).fetchone()
    return fila["n"] if fila else 0


# ------------------------------------------- sesiones de dispositivo (7.1)
def _hash_token(token: str) -> str:
    import hashlib
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def crear_sesion_dispositivo(uid: int, token: str, dispositivo: str = None,
                             dias: int = 30) -> int:
    """Guarda SOLO el hash del token. Devuelve el id de la sesión."""
    import datetime as _dt
    token = (token or "").strip()
    if not token:
        raise ValueError("Token vacío.")
    expira = (ahora() + _dt.timedelta(days=dias)).isoformat()
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO sesiones_dispositivo "
            "(usuario_id,token_hash,dispositivo,creado,expira,revocado) "
            "VALUES (?,?,?,?,?,0)",
            (uid, _hash_token(token), (dispositivo or "")[:120] or None,
             ahora().isoformat(), expira))
        return cur.lastrowid


def sesion_valida(token: str):
    """Usuario de un token de sesión, o None. Toca 'ultimo_uso' al validar."""
    token = (token or "").strip()
    if not token:
        return None
    momento = ahora().isoformat()
    with _conexion() as con:
        fila = con.execute(
            "SELECT * FROM sesiones_dispositivo WHERE token_hash=? AND "
            "revocado=0 AND expira>?",
            (_hash_token(token), momento)).fetchone()
        if fila is None:
            return None
        con.execute("UPDATE sesiones_dispositivo SET ultimo_uso=? WHERE id=?",
                    (momento, fila["id"]))
        us = con.execute("SELECT * FROM usuarios WHERE id=? AND activo=1",
                         (fila["usuario_id"],)).fetchone()
    return dict(us) if us else None


def revocar_sesion(sesion_id: int) -> None:
    with _conexion() as con:
        con.execute("UPDATE sesiones_dispositivo SET revocado=1 WHERE id=?",
                    (sesion_id,))


def revocar_sesion_por_token(token: str) -> None:
    token = (token or "").strip()
    if not token:
        return
    with _conexion() as con:
        con.execute("UPDATE sesiones_dispositivo SET revocado=1 "
                    "WHERE token_hash=? AND revocado=0",
                    (_hash_token(token),))


def revocar_sesiones_usuario(uid: int) -> None:
    with _conexion() as con:
        con.execute("UPDATE sesiones_dispositivo SET revocado=1 "
                    "WHERE usuario_id=? AND revocado=0", (uid,))


def listar_sesiones_usuario(uid: int) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT id, dispositivo, creado, expira, ultimo_uso, revocado "
            "FROM sesiones_dispositivo WHERE usuario_id=? ORDER BY id DESC",
            (uid,))]


# ------------------------------------------- novedades del día (cambio de
# parada y notas merch <-> admin)
TIPOS_NOVEDAD = ("nota", "cambio_parada")


def crear_novedad(uid: int, fecha: str, texto: str, tipo: str = "nota",
                  tienda: str = None) -> int:
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("La novedad está vacía.")
    if tipo not in TIPOS_NOVEDAD:
        tipo = "nota"
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO novedades (fecha,usuario_id,tipo,tienda,texto,"
            "resuelta,momento) VALUES (?,?,?,?,?,0,?)",
            (fecha, uid, tipo, (tienda or "").strip() or None, texto,
             ahora().isoformat()))
        return cur.lastrowid


def listar_novedades(fecha: str = None, uid: int = None,
                     solo_pendientes: bool = False) -> list[dict]:
    sql = "SELECT * FROM novedades"
    filtros, params = [], []
    if fecha:
        filtros.append("fecha=?")
        params.append(fecha)
    if uid is not None:
        filtros.append("usuario_id=?")
        params.append(uid)
    if solo_pendientes:
        filtros.append("resuelta=0")
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    sql += " ORDER BY momento, id"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(params))]


def marcar_novedad(novedad_id: int, resuelta: bool = True) -> None:
    with _conexion() as con:
        con.execute("UPDATE novedades SET resuelta=? WHERE id=?",
                    (1 if resuelta else 0, novedad_id))


# ------------------------------------------- correcciones de hora
def _validar_hora(hora: str) -> str:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (hora or "").strip())
    if not m:
        raise ValueError("La hora debe ser HH:MM (ej. 17:30).")
    hh, mm = int(m.group(1)), int(m.group(2))
    if hh > 23 or mm > 59:
        raise ValueError("La hora no es válida.")
    return f"{hh:02d}:{mm:02d}"


def crear_solicitud_hora(uid: int, fecha: str, tipo: str, hora_nueva: str,
                         motivo: str = None) -> int:
    """El merch pide corregir un clock in/out. Queda 'pendiente'."""
    hora = _validar_hora(hora_nueva)
    tipo = tipo if tipo in ("in", "out") else "out"
    with _conexion() as con:
        pendiente = con.execute(
            "SELECT id FROM solicitudes_hora WHERE usuario_id=? AND fecha=?"
            " AND tipo=? AND estado='pendiente'",
            (uid, fecha, tipo)).fetchone()
        if pendiente:
            raise ValueError("Ya hay una corrección pendiente para ese día.")
        original = con.execute(
            "SELECT momento FROM marcajes WHERE usuario_id=? AND fecha=? "
            "AND tipo=?", (uid, fecha, tipo)).fetchone()
        cur = con.execute(
            "INSERT INTO solicitudes_hora (usuario_id,fecha,tipo,hora_nueva,"
            "hora_original,motivo,estado,creado) "
            "VALUES (?,?,?,?,?,?,'pendiente',?)",
            (uid, fecha, tipo, hora,
             (original["momento"][11:16] if original else None),
             (motivo or "").strip() or None, ahora().isoformat()))
        return cur.lastrowid


def listar_solicitudes_hora(estado: str = None, uid: int = None,
                            fecha: str = None) -> list[dict]:
    sql = "SELECT * FROM solicitudes_hora"
    filtros, params = [], []
    if estado:
        filtros.append("estado=?")
        params.append(estado)
    if uid is not None:
        filtros.append("usuario_id=?")
        params.append(uid)
    if fecha:
        filtros.append("fecha=?")
        params.append(fecha)
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    sql += " ORDER BY creado DESC, id DESC"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(params))]


def decidir_solicitud_hora(solicitud_id: int, aprobar: bool,
                           admin_id: int) -> None:
    """Aprueba o rechaza. Al aprobar, el marcaje queda con la hora nueva
    (se crea si el merch se olvidó de fichar esa salida)."""
    with _conexion() as con:
        s = con.execute("SELECT * FROM solicitudes_hora WHERE id=?",
                        (solicitud_id,)).fetchone()
        if s is None:
            raise ValueError("La solicitud no existe.")
        if s["estado"] != "pendiente":
            raise ValueError("La solicitud ya fue decidida.")
        if aprobar:
            # Con zona horaria, como los marcajes normales: si no, restar
            # horas en el PDF falla (naive vs aware).
            nuevo = datetime.strptime(
                f"{s['fecha']} {s['hora_nueva']}:00",
                "%Y-%m-%d %H:%M:%S").replace(tzinfo=_tz()).isoformat()
            marcaje = con.execute(
                "SELECT id FROM marcajes WHERE usuario_id=? AND fecha=? "
                "AND tipo=?", (s["usuario_id"], s["fecha"], s["tipo"])
            ).fetchone()
            if marcaje:
                con.execute("UPDATE marcajes SET momento=? WHERE id=?",
                            (nuevo, marcaje["id"]))
            else:
                con.execute(
                    "INSERT INTO marcajes (usuario_id,tipo,fecha,momento) "
                    "VALUES (?,?,?,?)",
                    (s["usuario_id"], s["tipo"], s["fecha"], nuevo))
        con.execute(
            "UPDATE solicitudes_hora SET estado=?, admin_id=?, decidido=? "
            "WHERE id=?",
            ("aprobada" if aprobar else "rechazada", admin_id,
             ahora().isoformat(), solicitud_id))


def configuracion(nombre: str, por_defecto=None):
    """Valor de configuración: entorno -> .env.local -> secretos."""
    valor = os.environ.get(nombre)
    if valor:
        return valor
    valor = _parsear_archivo_env(ENV_FILE).get(nombre)
    if valor:
        return valor
    valor = _desde_secrets(nombre)
    return valor if valor else por_defecto


# ------------------------------------------- embarques GLCD (bloque 11)
def guardar_embarques(filas: list, consultado: str) -> dict:
    """Upsert del espejo de embarques. Las órdenes que ya no vienen se
    desactivan (nunca se borran: los comentarios dependen de la orden)."""
    import json as _json
    agregados = actualizados = desactivados = 0
    presentes = set()
    with _conexion() as con:
        for f in filas:
            oid = str(f.get("id") or f.get("orden_id") or "").strip()
            if not oid:
                continue
            presentes.add(oid)
            exc = f.get("exc")
            exc_txt = _json.dumps(exc, ensure_ascii=False) \
                if isinstance(exc, (list, dict)) else None
            cajas = f.get("cajas")
            cajas_txt = _json.dumps(cajas, ensure_ascii=False) \
                if isinstance(cajas, list) else None
            valores = (
                f.get("tienda"), f.get("city"), f.get("state"),
                f.get("zip"), f.get("street"), f.get("banner"),
                str(f.get("grupo")) if f.get("grupo") is not None else None,
                f.get("prio"), f.get("est"), f.get("nCajas"),
                1 if f.get("cajasConf") else 0, f.get("ent"),
                f.get("fUlt"), f.get("fEnvio"), f.get("fEntrega"),
                f.get("upsSt"), f.get("inv"), f.get("adicional"),
                exc_txt, cajas_txt,
            )
            existente = con.execute(
                "SELECT id FROM embarques WHERE orden_id=?", (oid,)
            ).fetchone()
            if existente:
                con.execute(
                    "UPDATE embarques SET tienda=?,city=?,state=?,zip=?,"
                    "street=?,banner=?,grupo=?,prio=?,est=?,n_cajas=?,"
                    "cajas_conf=?,ent=?,f_ultimo=?,f_envio=?,f_entrega=?,"
                    "ups_st=?,inv=?,adicional=?,exc=?,cajas=?,activo=1,"
                    "consultado=? WHERE orden_id=?",
                    (*valores, consultado, oid))
                actualizados += 1
            else:
                con.execute(
                    "INSERT INTO embarques (orden_id,tienda,city,state,zip,"
                    "street,banner,grupo,prio,est,n_cajas,cajas_conf,ent,"
                    "f_ultimo,f_envio,f_entrega,ups_st,inv,adicional,exc,"
                    "cajas,activo,consultado) VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)",
                    (oid, *valores, consultado))
                agregados += 1
        viejas = [f["orden_id"] for f in con.execute(
            "SELECT orden_id FROM embarques WHERE activo=1")]
        for oid in viejas:
            if oid not in presentes:
                con.execute("UPDATE embarques SET activo=0 WHERE orden_id=?",
                            (oid,))
                desactivados += 1
    return {"agregados": agregados, "actualizados": actualizados,
            "desactivados": desactivados}


def listar_embarques(activo: bool = True, est: str = None,
                     buscar: str = None, limite: int = 500) -> list[dict]:
    sql = "SELECT * FROM embarques"
    filtros, params = [], []
    if activo:
        filtros.append("activo=1")
    if est:
        filtros.append("est=?")
        params.append(est)
    if buscar:
        parte = f"%{buscar}%"
        filtros.append("(orden_id LIKE ? OR tienda LIKE ? OR city LIKE ?)")
        params.extend([parte, parte, parte])
    if filtros:
        sql += " WHERE " + " AND ".join(filtros)
    sql += " ORDER BY orden_id LIMIT ?"
    params.append(limite)
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql, tuple(params))]


def obtener_embarque(orden_id: str):
    with _conexion() as con:
        fila = con.execute("SELECT * FROM embarques WHERE orden_id=?",
                           (orden_id,)).fetchone()
    return dict(fila) if fila else None


def ultima_consulta_embarques():
    with _conexion() as con:
        fila = con.execute("SELECT MAX(consultado) AS u FROM embarques"
                           ).fetchone()
    return fila["u"] if fila else None


def crear_comentario_embarque(orden_id: str, uid: int, texto: str,
                              tipo: str = "comentario") -> int:
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("El comentario está vacío.")
    if tipo not in ("comentario", "incidencia"):
        tipo = "comentario"
    with _conexion() as con:
        existe = con.execute("SELECT id FROM embarques WHERE orden_id=?",
                             (orden_id,)).fetchone()
        if existe is None:
            raise ValueError("Esa orden no existe en los embarques.")
        cur = con.execute(
            "INSERT INTO comentarios_embarque "
            "(orden_id,usuario_id,tipo,texto,resuelta,momento) "
            "VALUES (?,?,?,?,0,?)",
            (orden_id, uid, tipo, texto, ahora().isoformat()))
        return cur.lastrowid


def listar_comentarios_embarque(orden_id: str) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT * FROM comentarios_embarque WHERE orden_id=? "
            "ORDER BY momento, id", (orden_id,))]


def marcar_comentario_resuelto(comentario_id: int,
                               resuelta: bool = True) -> None:
    with _conexion() as con:
        con.execute("UPDATE comentarios_embarque SET resuelta=? WHERE id=?",
                    (1 if resuelta else 0, comentario_id))


def medidor_embarques() -> dict:
    """Métricas de cómo llega la mercancía: estatus, excepciones UPS e
    incidencias abiertas, con las tiendas más afectadas."""
    with _conexion() as con:
        filas = con.execute(
            "SELECT * FROM embarques WHERE activo=1").fetchall()
        incs = con.execute(
            "SELECT orden_id, COUNT(*) AS n FROM comentarios_embarque "
            "WHERE tipo='incidencia' AND resuelta=0 GROUP BY orden_id"
        ).fetchall()
    abiertas = {f["orden_id"]: f["n"] for f in incs}
    por_estatus: dict = {}
    con_excepcion = 0
    afectadas: dict = {}
    for f in filas:
        est = f["est"] or "Sin estatus"
        por_estatus[est] = por_estatus.get(est, 0) + 1
        es_excepcion = est == "Excepción UPS"
        if es_excepcion:
            con_excepcion += 1
        incs_tienda = abiertas.get(f["orden_id"], 0)
        if es_excepcion or incs_tienda:
            clave = (f["tienda"] or "?") + "|" + (f["city"] or "?")
            reg = afectadas.setdefault(clave, {
                "tienda": f["tienda"] or "?", "city": f["city"] or "?",
                "excepciones": 0, "incidencias": 0})
            if es_excepcion:
                reg["excepciones"] += 1
            reg["incidencias"] += incs_tienda
    tiendas = sorted(afectadas.values(),
                     key=lambda r: -(r["excepciones"] + r["incidencias"]))
    return {
        "total": len(filas),
        "por_estatus": por_estatus,
        "con_excepcion": con_excepcion,
        "incidencias_abiertas": sum(abiertas.values()),
        "tiendas_afectadas": tiendas[:20],
    }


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
                      lon: float = None, precision_m: float = None) -> int:
    """Clock in/out. tipo debe ser 'in' o 'out'.

    En el clock out se mide el tramo que cierra el recorrido (desde el
    último punto) y se congela en la fila del marcaje: así el PDF no tiene
    que volver a calcularlo nunca. ``precision_m`` es la precisión que
    informa el GPS: con eso se marcan los extremos "poco confiables".
    """
    if tipo not in ("in", "out"):
        raise ValueError("tipo debe ser 'in' o 'out'")
    ahora_ts = ahora()
    fecha = ahora_ts.strftime("%Y-%m-%d")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon,"
            "precision_m) VALUES (?,?,?,?,?,?,?)",
            (uid, tipo, fecha, ahora_ts.isoformat(), lat, lon, precision_m))
        marcaje_id = cur.lastrowid
        if tipo == "out":
            anterior = _ultimo_punto_previo(con, uid, fecha)
            if anterior is not None:
                _tabla, punto = anterior
                tramo = _calcular_tramo(punto["lat"], punto["lon"],
                                        lat, lon)
                _guardar_tramo(con, "marcajes", marcaje_id, tramo)
        return marcaje_id


def _ultimo_punto_previo(con, uid: int, fecha: str):
    """Último punto registrado antes del clock out (llegada o entrada).

    Se ordena por hora real (``momento``), no por la posición en la ruta.
    """
    llegada = con.execute(
        "SELECT id, momento, lat, lon FROM llegadas WHERE usuario_id=? AND "
        "fecha=? ORDER BY momento DESC, id DESC LIMIT 1",
        (uid, fecha)).fetchone()
    entrada = con.execute(
        "SELECT id, momento, lat, lon FROM marcajes WHERE usuario_id=? AND "
        "fecha=? AND tipo='in' ORDER BY momento, id LIMIT 1",
        (uid, fecha)).fetchone()
    candidatos = [("marcajes", entrada), ("llegadas", llegada)]
    candidatos = [(tabla, fila) for tabla, fila in candidatos
                  if fila is not None]
    if not candidatos:
        return None
    return max(candidatos, key=lambda par: par[1]["momento"])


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


# ============================ expediente de la tienda (B7) ==========
def normalizar_texto(texto) -> str:
    """Minúsculas, sin acentos, sin signos y con espacios simples.

    Base de la búsqueda tolerante del catálogo: "Té de Cúrcuma" y
    "te de curcuma" son lo mismo, y "Camphor" encuentra "ARY CAMPHOR
    OINTMT". No sirve para mostrar: sólo para comparar.
    """
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def _claves_producto(producto: dict) -> list[str]:
    """Nombre y aliases normalizados de un producto (para comparar)."""
    claves = [normalizar_texto(producto.get("nombre"))]
    for parte in str(producto.get("alias") or "").split("|"):
        clave = normalizar_texto(parte)
        if clave:
            claves.append(clave)
    return [c for c in dict.fromkeys(claves) if c]


def _coincide(producto: dict, clave: str):
    """'exacto' si una clave es igual, 'parcial' si una contiene a la otra."""
    if not clave:
        return None
    claves = _claves_producto(producto)
    if clave in claves:
        return "exacto"
    for k in claves:
        if clave in k or k in clave:
            return "parcial"
    return None


def buscar_producto(texto):
    """Producto activo que coincide con ``texto``, o None.

    Tolerante: sin acentos, mayúsculas ni signos, y parcial ("Camphor"
    encuentra "ARY CAMPHOR OINTMT"). Si hay VARIAS coincidencias parciales
    no se elige una al azar: devuelve None. Se sugiere, no se corrige.
    """
    clave = normalizar_texto(texto)
    if not clave:
        return None
    with _conexion() as con:
        productos = [dict(f) for f in con.execute(
            "SELECT * FROM productos WHERE activo=1 ORDER BY id")]
    exactos = [p for p in productos if _coincide(p, clave) == "exacto"]
    if len(exactos) == 1:
        return exactos[0]
    if len(exactos) > 1:
        return None
    parciales = [p for p in productos if _coincide(p, clave) == "parcial"]
    if len(parciales) == 1:
        return parciales[0]
    return None


def buscar_productos(texto, limite: int = 8) -> list[dict]:
    """Sugerencias del catálogo: exactos primero, luego parciales."""
    clave = normalizar_texto(texto)
    if not clave:
        return []
    with _conexion() as con:
        productos = [dict(f) for f in con.execute(
            "SELECT * FROM productos WHERE activo=1 ORDER BY id")]
    hallados = []
    for p in productos:
        tipo = _coincide(p, clave)
        if tipo:
            hallados.append((0 if tipo == "exacto" else 1, p))
    hallados.sort(key=lambda par: (par[0], len(par[1]["nombre"]),
                                   par[1]["id"]))
    return [p for _, p in hallados[:limite]]


def listar_productos(solo_activos: bool = True) -> list[dict]:
    sql = "SELECT * FROM productos"
    if solo_activos:
        sql += " WHERE activo=1"
    sql += " ORDER BY nombre"
    with _conexion() as con:
        return [dict(f) for f in con.execute(sql)]


def obtener_producto(pid: int):
    with _conexion() as con:
        fila = con.execute("SELECT * FROM productos WHERE id=?",
                           (pid,)).fetchone()
    return dict(fila) if fila else None


def importar_catalogo(ruta_csv: str = None) -> dict:
    """Carga el catálogo GLCD desde un CSV (sku,nombre,presentacion,categoria).

    Es upsert y no destructivo: agrega lo nuevo, completa el sku y la
    categoría de lo que ya existía por sku o por nombre normalizado, y no
    borra productos creados a mano. Devuelve un resumen con los conteos.
    """
    import csv
    ruta = Path(ruta_csv) if ruta_csv else (
        Path(__file__).resolve().parent / "catalogo_glcd.csv")
    if not ruta.exists():
        raise ValueError(f"No existe el archivo de catálogo: {ruta}")

    filas = []
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        lector = csv.DictReader(fh)
        for fila in lector:
            if fila.get("nombre") or fila.get("sku"):
                filas.append(fila)

    agregados = 0
    actualizados = 0
    ignorados = 0
    with _conexion() as con:
        todos = [dict(f) for f in con.execute(
            "SELECT * FROM productos ORDER BY id")]
        por_sku = {p["sku"]: p for p in todos if p.get("sku")}
        nombres = [normalizar_texto(p["nombre"]) for p in todos]
        for fila in filas:
            nombre = (fila.get("nombre") or "").strip()
            sku = (fila.get("sku") or "").strip() or None
            categoria = (fila.get("categoria") or "").strip() or None
            if not nombre and not sku:
                ignorados += 1
                continue
            existente = None
            if sku and sku in por_sku:
                existente = por_sku[sku]
            elif nombre:
                clave = normalizar_texto(nombre)
                existente = next(
                    (p for p in todos if normalizar_texto(p["nombre"]) == clave),
                    None)
            if existente:
                con.execute(
                    "UPDATE productos SET sku=?, categoria=?, nombre=? "
                    "WHERE id=?",
                    (sku or existente.get("sku"),
                     categoria or existente.get("categoria"),
                     nombre or existente["nombre"], existente["id"]))
                actualizados += 1
            else:
                con.execute(
                    "INSERT INTO productos "
                    "(nombre,upc,sku,categoria,activo,alias,creado) "
                    "VALUES (?,?,?,?,1,NULL,?)",
                    (nombre or ("SKU " + sku), None, sku, categoria,
                     ahora().isoformat()))
                agregados += 1
    return {"filas": len(filas), "agregados": agregados,
            "actualizados": actualizados, "ignorados": ignorados}


def crear_producto(nombre: str, upc: str = None, alias: str = None,
                   activo: bool = True) -> int:
    """Agrega un producto al catálogo (nombre obligatorio y único, comparado
    sin acentos ni mayúsculas)."""
    nombre = (nombre or "").strip()
    if not nombre:
        raise ValueError("Falta el nombre del producto.")
    clave = normalizar_texto(nombre)
    with _conexion() as con:
        for fila in con.execute("SELECT nombre FROM productos"):
            if normalizar_texto(fila["nombre"]) == clave:
                raise ValueError("Ya existe un producto con ese nombre.")
        partes = [p.strip() for p in str(alias or "").split("|")
                  if p.strip()]
        cur = con.execute(
            "INSERT INTO productos (nombre,upc,activo,alias,creado) "
            "VALUES (?,?,?,?,?)",
            (nombre, (upc or "").strip() or None, 1 if activo else 0,
             " | ".join(partes) or None, ahora().isoformat()))
        return cur.lastrowid


def agregar_alias_producto(producto_id: int, alias: str) -> list[str]:
    """Suma un alias al producto (sin repetir) y devuelve la lista final."""
    alias = (alias or "").strip()
    if not alias:
        raise ValueError("Falta el alias.")
    producto = obtener_producto(producto_id)
    if producto is None:
        raise ValueError("El producto no existe.")
    partes = [p.strip() for p in str(producto.get("alias") or "").split("|")
              if p.strip()]
    if normalizar_texto(alias) not in [normalizar_texto(p) for p in partes]:
        partes.append(alias)
    with _conexion() as con:
        con.execute("UPDATE productos SET alias=? WHERE id=?",
                    (" | ".join(partes) or None, producto_id))
    return partes


def registrar_producto_visita(visita_id: int, texto: str, cantidad=1,
                              estado: str = "trabajado",
                              producto_id: int = None) -> dict:
    """Agrega una línea de producto a la visita y devuelve el resultado.

    - Compara ``texto`` con el catálogo (sin acentos, mayúsculas, parcial).
    - Si no hay coincidencia unívoca: ``producto_id`` queda NULL, se guarda
      el texto original tal cual y el resultado trae ``reconocido=False``
      ("Producto no reconocido"). Las sugerencias vuelven para MOSTRARLAS:
      nunca se reemplaza el texto sin que una persona lo confirme.
    - ``producto_id`` explícito = mapeo decidido por la persona.
    """
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("Falta el producto.")
    if estado not in ESTADOS_PRODUCTO:
        raise ValueError(f"Estado inválido: {estado!r}.")
    try:
        cantidad = float(cantidad)
    except (TypeError, ValueError):
        raise ValueError("Cantidad inválida: usa un número.")
    if cantidad <= 0:
        raise ValueError("La cantidad tiene que ser más de cero.")
    sugerencias = buscar_productos(texto, limite=5)
    if producto_id is not None:
        producto = obtener_producto(producto_id)
        if producto is None:
            raise ValueError("El producto no existe.")
    else:
        producto = buscar_producto(texto)
    reconocido = producto is not None
    momento = ahora().isoformat()
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO visita_productos (visita_id,producto_id,"
            "texto_original,cantidad,estado,momento) VALUES (?,?,?,?,?,?)",
            (visita_id, producto["id"] if reconocido else None, texto,
             cantidad, estado, momento))
        linea_id = cur.lastrowid
    return {"id": linea_id,
            "producto_id": producto["id"] if reconocido else None,
            "nombre": producto["nombre"] if reconocido else None,
            "reconocido": reconocido, "texto_original": texto,
            "cantidad": cantidad, "estado": estado,
            "sugerencias": [s["nombre"] for s in sugerencias]}


def listar_productos_visita(visita_id: int) -> list[dict]:
    """Líneas de la visita con el nombre del producto (si se reconoció).

    ``producto_id`` nulo = "Producto no reconocido"; ``nombre`` cae al
    texto original y ``reconocido`` es False.
    """
    with _conexion() as con:
        filas = con.execute(
            "SELECT vp.*, p.nombre AS nombre_producto "
            "FROM visita_productos vp "
            "LEFT JOIN productos p ON p.id = vp.producto_id "
            "WHERE vp.visita_id=? ORDER BY vp.id", (visita_id,)).fetchall()
    salida = []
    for fila in filas:
        dato = dict(fila)
        dato["reconocido"] = dato.get("producto_id") is not None
        dato["nombre"] = (dato.get("nombre_producto")
                          if dato["reconocido"] else dato["texto_original"])
        salida.append(dato)
    return salida


def eliminar_producto_visita(linea_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM visita_productos WHERE id=?",
                    (linea_id,))


def productos_no_reconocidos() -> list[dict]:
    """Textos sin producto (agrupados) para mapearlos en el panel del admin."""
    with _conexion() as con:
        filas = con.execute(
            "SELECT texto_original, COUNT(*) AS n FROM visita_productos "
            "WHERE producto_id IS NULL GROUP BY texto_original "
            "ORDER BY n DESC, texto_original").fetchall()
    return [{"texto_original": f["texto_original"], "n": f["n"]}
            for f in filas]


def mapear_producto_no_reconocido(texto_original: str,
                                  producto_id: int = None,
                                  nuevo_nombre: str = None) -> dict:
    """Mapea un texto no reconocido a un producto (existente o nuevo).

    - ``producto_id``: le agrega el texto como ALIAS y ata todas las líneas
      con ese texto al producto.
    - ``nuevo_nombre``: crea el producto (o usa el que ya se llame así) y
      lo mapea. Es la opción "es producto nuevo".
    Devuelve {"producto_id", "alias", "lineas"}.
    """
    texto_original = (texto_original or "").strip()
    if not texto_original:
        raise ValueError("Falta el texto original.")
    if producto_id is not None and nuevo_nombre:
        raise ValueError("Elegí una opción: producto existente o producto "
                         "nuevo.")
    if producto_id is None and not nuevo_nombre:
        raise ValueError("Falta el producto al que mapear.")
    if producto_id is None:
        nombre = (nuevo_nombre or texto_original).strip()
        existente = None
        clave = normalizar_texto(nombre)
        for producto in listar_productos(solo_activos=False):
            if normalizar_texto(producto["nombre"]) == clave:
                existente = producto
                break
        producto_id = (existente["id"] if existente
                       else crear_producto(nombre))
    elif obtener_producto(producto_id) is None:
        raise ValueError("El producto no existe.")
    alias = agregar_alias_producto(producto_id, texto_original)
    with _conexion() as con:
        cur = con.execute(
            "UPDATE visita_productos SET producto_id=? "
            "WHERE producto_id IS NULL AND texto_original=?",
            (producto_id, texto_original))
        lineas = cur.rowcount if cur.rowcount is not None else 0
    return {"producto_id": producto_id, "alias": alias,
            "lineas": max(0, int(lineas))}


# ---- acuerdos / programas por visita --------------------------------
def registrar_acuerdo_visita(visita_id: int, tipo: str, texto: str,
                             producto_id: int = None, cantidad=None) -> int:
    if tipo not in TIPOS_ACUERDO:
        raise ValueError(f"Tipo de acuerdo inválido: {tipo!r}.")
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("Falta el texto del acuerdo.")
    if producto_id is not None and obtener_producto(producto_id) is None:
        raise ValueError("El producto no existe.")
    cant = None
    if cantidad is not None and str(cantidad).strip() != "":
        try:
            cant = float(cantidad)
        except (TypeError, ValueError):
            raise ValueError("Cantidad inválida.")
        if cant <= 0:
            raise ValueError("La cantidad tiene que ser más de cero.")
    with _conexion() as con:
        cur = con.execute(
            "INSERT INTO visita_acuerdos (visita_id,tipo,texto,producto_id,"
            "cantidad,momento) VALUES (?,?,?,?,?,?)",
            (visita_id, tipo, texto, producto_id, cant,
             ahora().isoformat()))
        return cur.lastrowid


def listar_acuerdos_visita(visita_id: int) -> list[dict]:
    with _conexion() as con:
        filas = con.execute(
            "SELECT a.*, p.nombre AS nombre_producto FROM visita_acuerdos a "
            "LEFT JOIN productos p ON p.id = a.producto_id "
            "WHERE a.visita_id=? ORDER BY a.id", (visita_id,)).fetchall()
    return [dict(f) for f in filas]


def eliminar_acuerdo_visita(acuerdo_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM visita_acuerdos WHERE id=?",
                    (acuerdo_id,))


# ---- checklist por visita -------------------------------------------
def registrar_tarea_visita(visita_id: int, nombre: str,
                           orden: int = None) -> int:
    nombre = (nombre or "").strip()
    if not nombre:
        raise ValueError("Falta el nombre de la tarea.")
    with _conexion() as con:
        if orden is None:
            fila = con.execute(
                "SELECT COALESCE(MAX(orden), 0) + 1 AS siguiente "
                "FROM visita_tareas WHERE visita_id=?",
                (visita_id,)).fetchone()
            orden = int(fila["siguiente"]) if fila else 1
        cur = con.execute(
            "INSERT INTO visita_tareas (visita_id,nombre,hecha,orden) "
            "VALUES (?,?,0,?)", (visita_id, nombre, int(orden)))
        return cur.lastrowid


def listar_tareas_visita(visita_id: int) -> list[dict]:
    with _conexion() as con:
        return [dict(f) for f in con.execute(
            "SELECT * FROM visita_tareas WHERE visita_id=? "
            "ORDER BY orden, id", (visita_id,))]


def marcar_tarea(tarea_id: int, hecha: bool) -> None:
    with _conexion() as con:
        con.execute("UPDATE visita_tareas SET hecha=? WHERE id=?",
                    (1 if hecha else 0, tarea_id))


def eliminar_tarea(tarea_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM visita_tareas WHERE id=?", (tarea_id,))


def crear_tareas_sugeridas(visita_id: int) -> list[str]:
    """Agrega al checklist las tareas sugeridas que la visita no tenga aún.

    Devuelve los nombres agregados (vacío si ya estaban todas).
    """
    existentes = {normalizar_texto(t["nombre"])
                  for t in listar_tareas_visita(visita_id)}
    agregadas = []
    for nombre in TAREAS_SUGERIDAS:
        if normalizar_texto(nombre) not in existentes:
            registrar_tarea_visita(visita_id, nombre)
            agregadas.append(nombre)
    return agregadas


# ---- datos del POD ---------------------------------------------------
def _entero_o_none(valor, que: str):
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        entero = int(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{que} inválido: usa un número entero.")
    if entero < 0:
        raise ValueError(f"{que} no puede ser negativo.")
    return entero


def _fecha_iso_o_none(valor, que: str):
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    texto = str(valor).strip()
    try:
        datetime.strptime(texto, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"{que} inválida: usa AAAA-MM-DD.")
    return texto


def guardar_pod(visita_id: int, numero_factura: str = None, monto=None,
                unidades=None, fecha_factura: str = None,
                fecha_recibida: str = None, paginas=None,
                paginas_factura=None) -> int:
    """Guarda (crea o reemplaza) los datos del POD de una visita.

    Un POD por visita (la foto vive en recibos_visita). ``paginas`` es
    cuántas se subieron y ``paginas_factura`` cuántas dice la factura (si
    se conoce): con eso el reporte reclama la página faltante. Si todo
    viene vacío, se borra el registro y devuelve 0.
    """
    monto_num = _monto_o_none(monto) if monto is not None else None
    unidades_num = _entero_o_none(unidades, "Unidades")
    paginas_num = _entero_o_none(paginas, "Páginas")
    paginas_fact_num = _entero_o_none(paginas_factura,
                                      "Páginas de la factura")
    fecha_fact = _fecha_iso_o_none(fecha_factura, "Fecha de factura")
    fecha_rec = _fecha_iso_o_none(fecha_recibida, "Fecha de recibido")
    factura = (str(numero_factura).strip() or None
               if numero_factura is not None else None)
    vacio = all(v is None for v in (factura, monto_num, unidades_num,
                                    fecha_fact, fecha_rec, paginas_num,
                                    paginas_fact_num))
    with _conexion() as con:
        fila = con.execute("SELECT id FROM pods WHERE visita_id=?",
                           (visita_id,)).fetchone()
        if vacio:
            if fila:
                con.execute("DELETE FROM pods WHERE id=?", (fila["id"],))
            return 0
        datos = (factura, monto_num, unidades_num, fecha_fact, fecha_rec,
                 paginas_num, paginas_fact_num, ahora().isoformat())
        if fila:
            con.execute(
                "UPDATE pods SET numero_factura=?,monto=?,unidades=?,"
                "fecha_factura=?,fecha_recibida=?,paginas=?,"
                "paginas_factura=?,momento=? WHERE id=?",
                datos + (fila["id"],))
            return int(fila["id"])
        cur = con.execute(
            "INSERT INTO pods (visita_id,numero_factura,monto,unidades,"
            "fecha_factura,fecha_recibida,paginas,paginas_factura,momento) "
            "VALUES (?,?,?,?,?,?,?,?,?)", (visita_id,) + datos)
        return cur.lastrowid


def obtener_pod(visita_id: int):
    """Datos del POD de la visita (o None). La foto está en recibos_visita."""
    with _conexion() as con:
        fila = con.execute("SELECT * FROM pods WHERE visita_id=?",
                           (visita_id,)).fetchone()
    return dict(fila) if fila else None


def eliminar_pod(visita_id: int) -> None:
    with _conexion() as con:
        con.execute("DELETE FROM pods WHERE visita_id=?", (visita_id,))


def marcar_solo_venta(visita_id: int, solo_venta: bool) -> None:
    """Marca la visita como "solo venta": no se le exige POD."""
    with _conexion() as con:
        con.execute("UPDATE visitas SET solo_venta=? WHERE id=?",
                    (1 if solo_venta else 0, visita_id))


# ------------------------------------------- sucesos por visita (B5)
# Hilo de lo que pasó en una visita: sólo se agrega. No existe editar ni
# borrar a propósito: en un reclamo un historial editable no prueba nada.
def _sucesos_con_autor(con, visita_ids) -> list[dict]:
    if not visita_ids:
        return []
    marcas = ",".join("?" for _ in visita_ids)
    filas = con.execute(
        "SELECT s.id, s.visita_id, s.usuario_id, s.momento, s.texto, "
        "u.nombre AS autor, u.usuario AS autor_usuario, "
        "(SELECT COUNT(*) FROM fotos_suceso f WHERE f.suceso_id = s.id) "
        "AS n_fotos FROM sucesos_visita s "
        "LEFT JOIN usuarios u ON u.id = s.usuario_id "
        f"WHERE s.visita_id IN ({marcas}) ORDER BY s.momento, s.id",
        tuple(visita_ids)).fetchall()
    return [dict(f) for f in filas]


def crear_suceso(visita_id: int, usuario_id: int, texto: str,
                 fotos: list = None) -> int:
    """Agrega un suceso (comentario) a una visita y devuelve su id.

    - Texto obligatorio; las fotos (bytes JPEG) son opcionales.
    - Autor = ``usuario_id``. Un merchandiser sólo puede comentar sus
      propias visitas; un administrador, cualquiera.
    - No se edita ni se borra: sólo se agrega.
    """
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("El texto del suceso es obligatorio.")
    momento = ahora().isoformat()
    with _conexion() as con:
        visita = con.execute(
            "SELECT v.id, r.usuario_id AS dueno FROM visitas v "
            "JOIN rutas r ON r.id = v.ruta_id WHERE v.id=?",
            (visita_id,)).fetchone()
        if visita is None:
            raise ValueError("La visita no existe.")
        autor = con.execute("SELECT rol FROM usuarios WHERE id=?",
                            (usuario_id,)).fetchone()
        if autor is None:
            raise ValueError("El usuario no existe.")
        es_admin = (autor["rol"] or "").strip().lower() == "admin"
        if not es_admin and visita["dueno"] != usuario_id:
            raise PermissionError("Sólo el dueño de la visita o un "
                                  "administrador puede comentarla.")
        cur = con.execute(
            "INSERT INTO sucesos_visita (visita_id,usuario_id,momento,"
            "texto) VALUES (?,?,?,?)",
            (visita_id, usuario_id, momento, texto))
        suceso_id = cur.lastrowid
        orden = 0
        for datos in (fotos or []):
            if not datos:
                continue
            orden += 1
            con.execute(
                "INSERT INTO fotos_suceso (suceso_id,imagen,tipo_mime,orden,"
                "momento) VALUES (?,?,?,?,?)",
                (suceso_id, datos, "image/jpeg", orden, momento))
        return suceso_id


def listar_sucesos(visita_id: int) -> list[dict]:
    """Sucesos de la visita (del más viejo al más nuevo), sin bytes."""
    with _conexion() as con:
        return _sucesos_con_autor(con, [visita_id])


def contar_sucesos(visita_id: int) -> int:
    with _conexion() as con:
        fila = con.execute(
            "SELECT COUNT(*) AS n FROM sucesos_visita WHERE visita_id=?",
            (visita_id,)).fetchone()
    return int(fila["n"])


def fotos_por_suceso(suceso_ids) -> dict:
    """Fotos de los sucesos (sin bytes), agrupadas por suceso."""
    sucesos = [int(i) for i in (suceso_ids or []) if i is not None]
    if not sucesos:
        return {}
    marcas = ",".join("?" for _ in sucesos)
    with _conexion() as con:
        filas = con.execute(
            "SELECT id, suceso_id, orden, momento FROM fotos_suceso "
            f"WHERE suceso_id IN ({marcas}) ORDER BY suceso_id, orden, id",
            tuple(sucesos)).fetchall()
    agrupado: dict = {}
    for fila in filas:
        agrupado.setdefault(fila["suceso_id"], []).append(dict(fila))
    return agrupado


def sucesos_por_visita(visita_ids) -> dict:
    """Sucesos (con autor y fotos sin bytes) agrupados por visita (PDF)."""
    ids = [int(i) for i in (visita_ids or []) if i is not None]
    if not ids:
        return {}
    with _conexion() as con:
        sucesos = _sucesos_con_autor(con, ids)
    fotos = fotos_por_suceso([s["id"] for s in sucesos])
    agrupado: dict = {}
    for suceso in sucesos:
        suceso["fotos"] = fotos.get(suceso["id"], [])
        agrupado.setdefault(suceso["visita_id"], []).append(suceso)
    return agrupado


def obtener_imagen_suceso(foto_id: int):
    """Bytes de una foto de suceso, o None si no existe."""
    with _conexion() as con:
        fila = con.execute(
            "SELECT imagen, tipo_mime FROM fotos_suceso WHERE id=?",
            (foto_id,)).fetchone()
    if not fila or not fila["imagen"]:
        return None
    return {"imagen": fila["imagen"],
            "tipo_mime": fila["tipo_mime"] or "image/jpeg"}


def visitas_recientes(uid: int, dias: int = 14, limite: int = 60) -> list[dict]:
    """Visitas de los últimos ``dias`` de un merchandiser (para comentar)."""
    desde = (ahora() - timedelta(days=int(dias))).strftime("%Y-%m-%d")
    with _conexion() as con:
        filas = con.execute(
            "SELECT v.*, r.fecha AS fecha, "
            "(SELECT COUNT(*) FROM sucesos_visita s "
            " WHERE s.visita_id = v.id) AS n_sucesos "
            "FROM visitas v JOIN rutas r ON r.id = v.ruta_id "
            "WHERE r.usuario_id=? AND r.fecha>=? "
            "ORDER BY r.fecha DESC, v.hora_inicio DESC, v.id DESC LIMIT ?",
            (uid, desde, int(limite))).fetchall()
    return [dict(f) for f in filas]


# --------------------------------------- llegadas y millas (B3 y B3.1)
# El botón "Llegué a la tienda" guarda un punto confirmado por la persona
# (no hay rastreo en segundo plano: el navegador deja de enviar ubicación
# cuando se apaga la pantalla). Desde el bloque 3.1 la distancia de cada
# tramo se mide por calle con OSRM y se CONGELA en la base: el número es
# prueba de pago y no puede moverse de un día para otro.
FACTOR_RUTA = 1.30          # sólo para el respaldo sin internet
PRECISION_CONFIABLE_M = 500.0
RADIO_TIERRA_MILLAS = 3958.8
OSRM_URL = ("https://router.project-osrm.org/route/v1/driving/"
            "{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}?overview=false")
OSRM_TIMEOUT = 3.5
METODO_CALLE = "calle"
METODO_RECTO = "recto_x1.3"
METODO_SIN_CALCULAR = "sin_calcular"
ETIQUETAS_METODO = {
    METODO_CALLE: "medida por calle",
    METODO_RECTO: "estimada (línea recta x1.3)",
    METODO_SIN_CALCULAR: "sin ubicación",
}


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


def _osrm_deshabilitado() -> bool:
    """MERCH_SIN_OSRM=1 evita la red (lo usan smoke_test y las pruebas)."""
    return os.environ.get("MERCH_SIN_OSRM", "").strip().lower() in (
        "1", "true", "si", "sí", "yes")


def _contexto_ssl():
    """Contexto SSL con los certificados de certifi, si están instalados.

    En algunas máquinas el almacén de Windows tiene una raíz vencida y
    Python rechaza el certificado de OSRM ("certificate has expired");
    certifi trae su propio paquete. Si no está, se usa el contexto normal
    (y si igual falla, el tramo cae al respaldo de línea recta).
    """
    global _CONTEXTO_SSL, _CONTEXTO_SSL_LISTO
    if not _CONTEXTO_SSL_LISTO:
        _CONTEXTO_SSL_LISTO = True
        try:
            import ssl
            try:
                import certifi
                _CONTEXTO_SSL = ssl.create_default_context(
                    cafile=certifi.where())
            except Exception:
                _CONTEXTO_SSL = ssl.create_default_context()
        except Exception:
            _CONTEXTO_SSL = None
    return _CONTEXTO_SSL


_CONTEXTO_SSL = None
_CONTEXTO_SSL_LISTO = False


def distancia_ruta_millas(lat1, lon1, lat2, lon2):
    """Distancia real por calle con OSRM: (millas, minutos) o None.

    Si no hay internet, el servicio no responde o responde raro, devuelve
    None y quien llama usa el respaldo (línea recta x1.30). Nunca levanta
    excepciones: la app no puede caerse por un servicio externo.
    """
    if None in (lat1, lon1, lat2, lon2) or _osrm_deshabilitado():
        return None
    url = OSRM_URL.format(lon1=float(lon1), lat1=float(lat1),
                          lon2=float(lon2), lat2=float(lat2))
    try:
        pedido = urllib.request.Request(
            url, headers={"User-Agent": "GLCD-Texas/1.0 (merchandising)"})
        with urllib.request.urlopen(pedido, timeout=OSRM_TIMEOUT,
                                    context=_contexto_ssl()) as resp:
            datos = json.loads(resp.read().decode("utf-8"))
        rutas = datos.get("routes") or []
        if not rutas:
            return None
        metros = float(rutas[0]["distance"])
        segundos = float(rutas[0].get("duration") or 0.0)
        return (metros / 1609.344, segundos / 60.0)
    except Exception:
        return None


def _calcular_tramo(lat1, lon1, lat2, lon2) -> dict:
    """Mide un tramo: por calle si se puede; si no, línea recta x1.30.

    Devuelve el diccionario que se congela en la fila del punto de
    llegada (millas, minutos, metodo, calculado_en).
    """
    momento = ahora().isoformat()
    if None in (lat1, lon1, lat2, lon2):
        return {"millas": 0.0, "minutos": None,
                "metodo": METODO_SIN_CALCULAR, "calculado_en": momento}
    try:
        medida = distancia_ruta_millas(lat1, lon1, lat2, lon2)
    except Exception:      # defensa extra: un servicio raro no nos tumba
        medida = None
    if medida is not None:
        return {"millas": round(medida[0], 2),
                "minutos": round(medida[1], 1),
                "metodo": METODO_CALLE, "calculado_en": momento}
    recto = distancia_millas(lat1, lon1, lat2, lon2)
    return {"millas": round(recto * FACTOR_RUTA, 2), "minutos": None,
            "metodo": METODO_RECTO, "calculado_en": momento}


def _punto_anterior(con, uid: int, fecha: str, momento: str,
                    excluir_id: int = None):
    """Último punto registrado ANTES de ese momento (llegada o entrada).

    Se ordena por hora real, no por la posición en la ruta (bloque 5): si
    el merchandiser visita las tiendas en otro orden, el tramo se mide
    desde el punto anterior de verdad.
    """
    entrada = con.execute(
        "SELECT id, momento, lat, lon FROM marcajes WHERE usuario_id=? AND "
        "fecha=? AND tipo='in' ORDER BY momento, id LIMIT 1",
        (uid, fecha)).fetchone()
    previa = con.execute(
        "SELECT id, momento, lat, lon FROM llegadas WHERE usuario_id=? AND "
        "fecha=? AND id<>? AND momento<? ORDER BY momento DESC, id DESC "
        "LIMIT 1",
        (uid, fecha, excluir_id if excluir_id is not None else -1,
         momento)).fetchone()
    candidatos = [("marcajes", entrada), ("llegadas", previa)]
    candidatos = [(tabla, fila) for tabla, fila in candidatos
                  if fila is not None]
    if not candidatos:
        return None
    # La entrada cuenta sólo si es anterior a la llegada que se está midiendo.
    candidatos = [par for par in candidatos
                  if par[1]["momento"] <= momento]
    if not candidatos:
        return None
    return max(candidatos, key=lambda par: par[1]["momento"])


def _guardar_tramo(con, tabla: str, fila_id: int, tramo: dict) -> None:
    """Congela el tramo en la fila del punto de llegada."""
    con.execute(
        f"UPDATE {tabla} SET millas_ruta=?, minutos_ruta=?, calculado_en=?, "
        "metodo=? WHERE id=?",
        (tramo["millas"], tramo["minutos"], tramo["calculado_en"],
         tramo["metodo"], fila_id))


def registrar_llegada(uid: int, orden: int = None, lat: float = None,
                      lon: float = None, precision_m: float = None) -> dict:
    """Registra la llegada a una tienda y devuelve la fila guardada.

    - ``orden`` identifica la tienda dentro del día (1, 2, 3…). Si se
      toca dos veces el botón para la misma tienda se **actualiza** la
      llegada anterior, salvo que el tramo ya esté medido: en ese caso el
      segundo toque es un no-op con aviso (``ya_registrado=True``) y el
      punto no se mueve (bloque 5: el tramo congelado es prueba de pago y
      no puede quedar apuntando a otro punto).
    - Sin ``orden`` se usa el siguiente número del día.
    - Sin GPS se guarda igual, con lat/lon nulos ("sin ubicación").
    - Al registrar se mide el tramo desde el punto anterior (por hora
      real) y **se congela** en la fila (no se vuelve a calcular nunca).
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
            "SELECT id, millas_ruta, metodo FROM llegadas WHERE usuario_id=? AND "
            "fecha=? AND orden=?", (uid, fecha, orden)).fetchone()
        ya_medida = (fila is not None and fila["millas_ruta"] is not None
                     and (fila["metodo"] or "") != METODO_SIN_CALCULAR)
        if ya_medida:
            guardada = con.execute(
                "SELECT * FROM llegadas WHERE id=?", (fila["id"],)).fetchone()
            resultado = dict(guardada)
            resultado["ya_registrado"] = True
            return resultado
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
        anterior = _punto_anterior(con, uid, fecha, momento, llegada_id)
        if anterior is not None:
            tabla, punto = anterior
            tramo = _calcular_tramo(punto["lat"], punto["lon"], lat, lon)
        else:
            tramo = {"millas": 0.0, "minutos": None,
                     "metodo": METODO_SIN_CALCULAR,
                     "calculado_en": momento}
        _guardar_tramo(con, "llegadas", llegada_id, tramo)
        guardada = con.execute(
            "SELECT * FROM llegadas WHERE id=?", (llegada_id,)).fetchone()
    resultado = dict(guardada)
    resultado["ya_registrado"] = False
    return resultado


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


def _puntos_del_dia(con, uid: int, fecha: str):
    """Puntos del día en orden por HORA REAL (Entrada, llegadas, Salida).

    Bloque 5: las llegadas se ordenan por ``momento`` (no por la posición
    planificada en la ruta). Si el orden real no coincide con el
    planificado, cada llegada fuera de orden queda marcada
    (``fuera_de_orden=True``) y se agrega un aviso. El campo ``orden`` de
    cada punto sigue siendo el número planificado.
    """
    marcajes = [dict(f) for f in con.execute(
        "SELECT id, tipo, momento, lat, lon, precision_m, millas_ruta, "
        "minutos_ruta, metodo, calculado_en FROM marcajes WHERE usuario_id=? AND "
        "fecha=? ORDER BY momento, id", (uid, fecha))]
    llegadas = [dict(f) for f in con.execute(
        "SELECT l.*, v.tienda AS tienda FROM llegadas l "
        "LEFT JOIN visitas v ON v.id = l.visita_id "
        "WHERE l.usuario_id=? AND l.fecha=? ORDER BY l.momento, l.id",
        (uid, fecha))]
    entradas = [m for m in marcajes if m["tipo"] == "in"]
    salidas = [m for m in marcajes if m["tipo"] == "out"]
    puntos: list[dict] = []
    avisos: list[str] = []

    # Orden real vs. orden planificado de la ruta (bloque 5).
    planes = [l["orden"] for l in llegadas]
    fuera_de_orden = {
        l["id"] for i, l in enumerate(llegadas)
        if l["orden"] != sorted(planes)[i]
    }

    if entradas:
        e = entradas[0]
        puntos.append({"_tabla": "marcajes", "_id": e["id"],
                       "tipo": "clock in", "momento": e["momento"],
                       "lat": e["lat"], "lon": e["lon"],
                       "precision_m": e["precision_m"],
                       "millas_ruta": e["millas_ruta"],
                       "minutos_ruta": e["minutos_ruta"],
                       "metodo": e["metodo"],
                       "calculado_en": e["calculado_en"],
                       "etiqueta": "Entrada " + _hhmm(e["momento"])})
    else:
        avisos.append("Falta el clock in: se cuenta desde la primera "
                      "llegada.")
    for numero_real, llegada in enumerate(llegadas, start=1):
        tienda = llegada.get("tienda") or ""
        etiqueta = "Llegada " + str(numero_real) + " " + \
                   _hhmm(llegada["momento"])
        if llegada["id"] in fuera_de_orden:
            etiqueta += " (fuera del orden planificado)"
        if tienda:
            etiqueta += " · " + tienda
        if llegada["lat"] is None:
            etiqueta += " (sin ubicación)"
        puntos.append({"_tabla": "llegadas", "_id": llegada["id"],
                       "tipo": "llegada", "momento": llegada["momento"],
                       "lat": llegada["lat"], "lon": llegada["lon"],
                       "precision_m": llegada["precision_m"],
                       "millas_ruta": llegada["millas_ruta"],
                       "minutos_ruta": llegada["minutos_ruta"],
                       "metodo": llegada["metodo"],
                       "calculado_en": llegada["calculado_en"],
                       "llegada_id": llegada["id"],
                       "visita_id": llegada["visita_id"],
                       "orden_plan": llegada["orden"],
                       "numero_real": numero_real,
                       "fuera_de_orden": llegada["id"] in fuera_de_orden,
                       "tienda": tienda, "etiqueta": etiqueta})
    if salidas:
        s = salidas[-1]
        puntos.append({"_tabla": "marcajes", "_id": s["id"],
                       "tipo": "clock out", "momento": s["momento"],
                       "lat": s["lat"], "lon": s["lon"],
                       "precision_m": s["precision_m"],
                       "millas_ruta": s["millas_ruta"],
                       "minutos_ruta": s["minutos_ruta"],
                       "metodo": s["metodo"],
                       "calculado_en": s["calculado_en"],
                       "etiqueta": "Salida " + _hhmm(s["momento"])})
    elif llegadas:
        avisos.append("Falta el clock out: se cuenta hasta la última "
                      "llegada.")
    if fuera_de_orden:
        avisos.append("El orden real de las llegadas no coincide con el "
                      "planificado: las millas se cuentan por hora real.")
    return puntos, llegadas, avisos


def _obtener_ajuste(con, uid: int, fecha: str):
    fila = con.execute(
        "SELECT * FROM ajustes_millas WHERE usuario_id=? AND fecha=?",
        (uid, fecha)).fetchone()
    return dict(fila) if fila else None


def obtener_ajuste_millas(uid: int, fecha: str):
    """Odómetro declarado de ese día (o None). Es la cifra oficial."""
    with _conexion() as con:
        return _obtener_ajuste(con, uid, fecha)


def guardar_ajuste_millas(uid: int, fecha: str, millas,
                          nota: str = None) -> None:
    """Guarda (o reemplaza) las millas del odómetro declaradas del día."""
    try:
        valor = float(str(millas).replace(",", ".").replace("$", "")
                      .replace(" ", ""))
    except (TypeError, ValueError):
        raise ValueError("Millas del odómetro inválidas: usa números, "
                         "por ejemplo 148.3")
    if valor < 0:
        raise ValueError("Las millas del odómetro no pueden ser negativas.")
    momento = ahora().isoformat()
    with _conexion() as con:
        con.execute(
            "INSERT INTO ajustes_millas (fecha,usuario_id,millas_odometro,"
            "nota,momento) VALUES (?,?,?,?,?) "
            "ON CONFLICT(usuario_id,fecha) DO UPDATE SET "
            "millas_odometro=excluded.millas_odometro, "
            "nota=excluded.nota, momento=excluded.momento",
            (fecha, uid, round(valor, 1), (nota or "").strip() or None,
             momento))


def _tramo_medido(punto: dict) -> bool:
    return (punto.get("metodo") or "") == METODO_CALLE


def recalcular_tramos_del_dia(uid: int, fecha: str) -> dict:
    """Vuelve a medir sólo los tramos que quedaron sin medición real.

    Los tramos medidos por calle NO se tocan nunca (son prueba de pago).
    """
    resultado = {METODO_CALLE: 0, METODO_RECTO: 0, METODO_SIN_CALCULAR: 0}
    with _conexion() as con:
        puntos, _llegadas, _avisos = _puntos_del_dia(con, uid, fecha)
        for a, b in zip(puntos, puntos[1:]):
            if _tramo_medido(b):
                continue
            tramo = _calcular_tramo(a["lat"], a["lon"], b["lat"], b["lon"])
            _guardar_tramo(con, b["_tabla"], b["_id"], tramo)
            resultado[tramo["metodo"]] += 1
    return resultado


def millas_del_dia(uid: int, fecha: str) -> dict:
    """Millas del día: tramos medidos por calle y congelados en la base.

    Cada tramo se mide UNA sola vez (OSRM; si el servicio falla, línea
    recta x1.30) y queda guardado en la fila del punto de llegada. Reabrir
    el reporte no lo recalcula: es prueba de pago. El odómetro declarado
    (``ajustes_millas``), si existe, es la cifra oficial.
    """
    with _conexion() as con:
        puntos, llegadas, avisos = _puntos_del_dia(con, uid, fecha)
        tramos: list[dict] = []
        acumulado = 0.0
        for i, (a, b) in enumerate(zip(puntos, puntos[1:]), start=1):
            recto = distancia_millas(a["lat"], a["lon"], b["lat"], b["lon"])
            if b["millas_ruta"] is None:
                # Tramo sin medir (llegada vieja o clock out insertado a
                # mano): se mide ahora y queda congelado.
                tramo = _calcular_tramo(a["lat"], a["lon"], b["lat"],
                                        b["lon"])
                _guardar_tramo(con, b["_tabla"], b["_id"], tramo)
                millas = tramo["millas"]
                minutos = tramo["minutos"]
                metodo = tramo["metodo"]
                calculado_en = tramo["calculado_en"]
            else:
                millas = float(b["millas_ruta"])
                minutos = b["minutos_ruta"]
                metodo = b["metodo"] or METODO_SIN_CALCULAR
                calculado_en = b["calculado_en"]
            acumulado += millas
            confiable = (_precision_ok(a["precision_m"])
                         and _precision_ok(b["precision_m"]))
            if not confiable:
                avisos.append(f"Tramo {i} con precisión peor a "
                              f"{int(PRECISION_CONFIABLE_M)} m: poco "
                              "confiable.")
            tramos.append({"numero": i, "desde": a["etiqueta"],
                           "hasta": b["etiqueta"], "millas": millas,
                           "millas_recto": round(recto, 2),
                           "minutos": minutos, "metodo": metodo,
                           "calculado_en": calculado_en,
                           "acumulado": acumulado,
                           "confiable": confiable,
                           "fuera_de_orden": bool(b.get("fuera_de_orden"))})
        ajuste = _obtener_ajuste(con, uid, fecha)

    millas_calle = round(sum(t["millas"] for t in tramos
                             if t["metodo"] == METODO_CALLE), 2)
    estimados = [t for t in tramos if t["metodo"] != METODO_CALLE]
    millas_estimadas = round(sum(t["millas"] for t in estimados), 2)
    millas_calculadas = round(millas_calle + millas_estimadas, 2)
    millas_recto = round(sum(t["millas_recto"] for t in tramos), 2)
    if estimados:
        avisos.append(f"{len(estimados)} tramo(s) sin medición real: se "
                      f"usó línea recta x{FACTOR_RUTA:.2f}.")
    sin_visita = [l for l in llegadas if not l["visita_id"]]
    if sin_visita:
        avisos.append(f"{len(sin_visita)} llegada(s) sin reporte "
                      "registrado.")
    millas_declaradas = (float(ajuste["millas_odometro"]) if ajuste
                         else None)
    return {
        "fecha": fecha,
        "millas_calle": millas_calle,
        "millas_estimadas": millas_estimadas,
        "millas_calculadas": millas_calculadas,
        "millas_recto": millas_recto,
        # Compatibilidad con el bloque 3 (nombres anteriores).
        "millas_directas": millas_recto,
        "factor_ruta": FACTOR_RUTA,
        "millas_declaradas": millas_declaradas,
        "millas_oficiales": (millas_declaradas if millas_declaradas
                             is not None else millas_calculadas),
        "ajuste": ajuste,
        "tramos_total": len(tramos),
        "tramos_estimados": len(estimados),
        "orden_real_distinto": any(p.get("fuera_de_orden")
                                   for p in puntos),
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
