"""test_postgres.py — pruebas del motor Postgres (Supabase).

Se OMITEN si no hay `DATABASE_URL` (variable de entorno o el archivo
local `.env.local`, que no está versionado). Cuando lo hay:

- se crea un esquema temporal `merch_pruebas_<aleatorio>` y TODA la
  prueba trabaja ahí (``search_path`` forzado por `MERCH_PG_SCHEMA`);
  las tablas reales del proyecto nunca se tocan;
- al terminar se borra el esquema con ``DROP SCHEMA ... CASCADE``.

Las pruebas SQLite del resto de la suite siguen corriendo con
`MERCH_FORZAR_SQLITE=1` (lo fija tests/__init__.py); este módulo apaga
ese interruptor sólo mientras dura y lo deja como estaba.
"""
from __future__ import annotations

import os
import unittest
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import tests  # noqa: F401  (fija el entorno SQLite temporal primero)

_PYPROYECTO = Path(__file__).resolve().parent.parent
ESQUEMA = "merch_pruebas_" + uuid4().hex[:10]


def _leer_env_local() -> str | None:
    """DATABASE_URL desde .env.local, sin exponer el archivo ni el valor."""
    try:
        texto = (_PYPROYECTO / ".env.local").read_text(encoding="utf-8")
    except OSError:
        return None
    for linea in texto.splitlines():
        linea = linea.strip()
        if linea.startswith("DATABASE_URL="):
            return linea.split("=", 1)[1].strip().strip('"').strip("'")
    return None


URL = (os.environ.get("DATABASE_URL")
       or getattr(tests, "_DATABASE_URL_ORIGINAL", None)
       or _leer_env_local())

try:
    import psycopg
    HAY_PSYCOPG = True
except Exception:  # pragma: no cover
    HAY_PSYCOPG = False

OMITIR = URL is None or not HAY_PSYCOPG
MOTIVO = ("sin DATABASE_URL en el entorno ni en .env.local"
          if URL is None else "psycopg no está instalado (pip install "
                              "psycopg[binary])")

_ESTADO: dict = {}


def _conectar_directo():
    """Conexión de servicio, fuera del esquema temporal."""
    return psycopg.connect(URL, autocommit=True,
                           options="-c search_path=public")


def setUpModule() -> None:
    if OMITIR:
        return
    _ESTADO["forzar_previo"] = os.environ.get("MERCH_FORZAR_SQLITE")
    os.environ["DATABASE_URL"] = URL
    os.environ.pop("MERCH_FORZAR_SQLITE", None)
    os.environ["MERCH_PG_SCHEMA"] = ESQUEMA
    with _conectar_directo() as con:
        con.execute(f'CREATE SCHEMA "{ESQUEMA}"')
    _ESTADO["preparado"] = True


def tearDownModule() -> None:
    if not _ESTADO.get("preparado"):
        return
    try:
        import database as db
        db.cerrar_ociosas()          # nada de conexiones apuntando al esquema
        with _conectar_directo() as con:
            con.execute(f'DROP SCHEMA IF EXISTS "{ESQUEMA}" CASCADE')
    finally:
        import database as db
        db.cerrar_ociosas()
        os.environ.pop("MERCH_PG_SCHEMA", None)
        os.environ.pop("DATABASE_URL", None)
        os.environ["MERCH_FORZAR_SQLITE"] = _ESTADO.get(
            "forzar_previo") or "1"


@unittest.skipIf(OMITIR, MOTIVO)
class PostgresTests(unittest.TestCase):
    """Ejercita la API pública de database.py contra Postgres."""

    def setUp(self):
        import database as db
        self.db = db
        self.sufijo = uuid4().hex[:8]

    # -- infraestructura ------------------------------------------------
    def test_esta_usando_postgres_y_esquema_temporal(self):
        db = self.db
        self.assertTrue(db.hay_postgres())
        with db._conexion() as con:
            actual = con.execute(
                "SELECT current_schema() AS s").fetchone()["s"]
        self.assertEqual(actual, ESQUEMA)
        with db._conexion() as con:
            tablas = {f["table_name"] for f in con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema=?", (ESQUEMA,))}
        self.assertTrue({"usuarios", "rutas", "tiendas", "visitas",
                         "incidencias", "marcajes",
                         "intentos_login"} <= tablas)

    def _usuario(self, rol="Merchandiser"):
        login = "pg_" + self.sufijo
        uid = self.db.crear_usuario(f"Usuario {self.sufijo}", login, rol,
                                    "ClaveSegura2026#")
        return uid, login

    # -- usuarios -------------------------------------------------------
    def test_crear_usuario_devuelve_id_y_autentica(self):
        db = self.db
        uid, login = self._usuario()
        self.assertIsInstance(uid, int)
        self.assertGreater(uid, 0)
        self.assertIn(login, [u["usuario"] for u in db.listar_usuarios()])
        self.assertIsNotNone(db.autenticar(login, "ClaveSegura2026#"))
        self.assertIsNone(db.autenticar(login, "clave-incorrecta"))

    def test_usuario_duplicado_levanta_error_integridad(self):
        db = self.db
        _, login = self._usuario()
        with self.assertRaises(db.ErrorIntegridad):
            db.crear_usuario("Otro", login, "Admin", "OtraClave2026#")

    def test_ultimo_id_crece_por_identidad(self):
        db = self.db
        primero, _ = self._usuario()
        segundo = db.crear_usuario(f"Otro {self.sufijo}",
                                   "pg2_" + self.sufijo, "Merchandiser",
                                   "ClaveSegura2026#")
        self.assertGreater(segundo, primero)

    def test_lockout_usa_upsert_on_conflict(self):
        db = self.db
        _, login = self._usuario()
        db.autenticar(login, "mal-1")
        db.autenticar(login, "mal-2")
        with db._conexion() as con:
            fila = con.execute(
                "SELECT fallos FROM intentos_login WHERE usuario=?",
                (login,)).fetchone()
        self.assertEqual(fila["fallos"], 2)
        # Con la clave buena vuelve a entrar y se limpia el contador.
        self.assertIsNotNone(db.autenticar(login, "ClaveSegura2026#"))
        with db._conexion() as con:
            self.assertIsNone(con.execute(
                "SELECT 1 FROM intentos_login WHERE usuario=?",
                (login,)).fetchone())

    # -- rutas / visitas / incidencias ----------------------------------
    def test_ruta_estructurada_y_upsert_del_dia(self):
        db = self.db
        uid, _ = self._usuario()
        tiendas = [{"numero": "#1", "direccion": "812 Main St",
                    "accion": "surtir", "contacto": ""},
                   {"numero": "#2", "direccion": "900 Oak Rd",
                    "accion": "revisar", "contacto": "Luis"}]
        rid = db.asignar_ruta_estructurada(uid, db.hoy(), tiendas,
                                           admin_id=uid)
        self.assertGreater(rid, 0)
        ruta = db.obtener_ruta_del_dia(uid, db.hoy())
        self.assertEqual(ruta["id"], rid)
        self.assertEqual([t["direccion"] for t in ruta["tiendas_detalle"]],
                         ["812 Main St", "900 Oak Rd"])
        # Segundo guardado del mismo día: mismo id y sin filas de más.
        rid2 = db.asignar_ruta_estructurada(uid, db.hoy(), tiendas[:1],
                                            admin_id=uid)
        self.assertEqual(rid2, rid)
        ruta = db.obtener_ruta_del_dia(uid, db.hoy())
        self.assertEqual(len(ruta["tiendas_detalle"]), 1)
        self.assertEqual(ruta["tiendas"], ["812 Main St"])

    def test_visitas_incidencias_y_kpis(self):
        db = self.db
        uid, _ = self._usuario()
        rid = db.asignar_ruta_estructurada(
            uid, db.hoy(), [{"numero": "#9", "direccion": "1 Elm St",
                             "accion": "", "contacto": ""}], admin_id=uid)
        vid = db.registrar_visita(rid, "1 Elm St", "09:00", "10:30",
                                  "Regular", "prueba pg", 29.7, -95.3)
        self.assertGreater(vid, 0)
        visita = db.obtener_visita(vid)
        self.assertEqual(visita["ruta_id"], rid)
        self.assertEqual(db.minutos_visita(visita), 90)
        iid = db.crear_incidencia(vid, "Dañada", " sku-77 ", 3, "rota")
        self.assertGreater(iid, 0)
        incidencias = db.listar_incidencias(fecha=db.hoy())
        mia = [i for i in incidencias if i["id"] == iid][0]
        self.assertEqual(mia["sku"], "SKU-77")
        db.resolver_incidencia(iid, True)
        db.actualizar_foto_incidencia(iid, "incidencias/x.jpg")
        kpis = db.kpis_admin(db.hoy())
        self.assertGreaterEqual(kpis["visitas"], 1)
        self.assertGreaterEqual(kpis["incidencias"], 1)
        self.assertEqual(len(db.listar_incidencias_de_visita(vid)), 1)
        self.assertEqual(len(db.listar_visitas(rid)), 1)

    def test_clave_foranea_rota_levanta_error_integridad(self):
        db = self.db
        with self.assertRaises(db.ErrorIntegridad):
            db.registrar_visita(987654321, "Fantasma", "09:00", "10:00",
                                "Regular", None, None, None)

    # -- marcajes y reportes --------------------------------------------
    def test_marcajes_horas_y_estado(self):
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        self.assertEqual(db.estado_actual(uid), "out")
        t0 = db.ahora().replace(hour=9, minute=0, second=0, microsecond=0)
        t1 = t0.replace(hour=10, minute=30)
        with db._conexion() as con:
            con.execute("INSERT INTO marcajes (usuario_id,tipo,fecha,"
                        "momento,lat,lon) VALUES (?,?,?,?,?,?)",
                        (uid, "in", hoy, t0.isoformat(), 29.7, -95.3))
            con.execute("INSERT INTO marcajes (usuario_id,tipo,fecha,"
                        "momento,lat,lon) VALUES (?,?,?,?,?,?)",
                        (uid, "out", hoy, t1.isoformat(), 29.7, -95.3))
        self.assertEqual(db.horas_trabajadas(uid, hoy), 90.0)
        self.assertEqual(db.ultimo_marcaje(uid, hoy)["tipo"], "out")
        self.assertEqual(db.estado_actual(uid), "out")
        marcajes = db.listar_marcajes(hoy)
        self.assertGreaterEqual(len(marcajes), 2)
        self.assertIn("nombre", marcajes[0])

    def test_reporte_por_periodo(self):
        import pdf_report
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        rid = db.asignar_ruta_estructurada(
            uid, hoy, [{"numero": "#3", "direccion": "3 Pine Rd",
                        "accion": "check-in", "contacto": ""}],
            admin_id=uid)
        db.registrar_visita(rid, "3 Pine Rd", "08:00", "09:00", "Regular",
                            None, None, None)
        db.registrar_marcaje(uid, "in", 29.7, -95.3)
        db.registrar_marcaje(uid, "out", 29.7, -95.3)
        desde = (db.ahora() - timedelta(days=6)).strftime("%Y-%m-%d")
        filas = pdf_report.resumen_periodo(uid, desde, hoy)
        self.assertTrue(any(f["fecha"] == hoy for f in filas))
        pdf = pdf_report.generar_reporte_periodo(uid, desde, hoy)
        self.assertIsInstance(pdf, bytes)
        self.assertEqual(pdf[:4], b"%PDF")
        pdf_dia = pdf_report.generar_reporte_dia(uid, hoy)
        self.assertEqual(pdf_dia[:4], b"%PDF")

    # -- bloque 2: comprobantes dentro de la base ----------------------
    def test_recibos_en_bytea_se_guardan_y_vuelven_iguales(self):
        """BYTEA en Postgres: los mismos bytes de ida y vuelta."""
        import io

        import imagenes
        import pdf_report
        from PIL import Image

        db = self.db
        uid, _ = self._usuario()
        rid = db.asignar_ruta_estructurada(
            uid, db.hoy(), [{"numero": "#51", "direccion": "51 Ash St",
                             "accion": "", "contacto": ""}], admin_id=uid)
        vid = db.registrar_visita(rid, "51 Ash St", "08:00", "09:00",
                                  "Regular", None, None, None)
        buf = io.BytesIO()
        Image.effect_noise((1400, 900), 80).convert("RGB").save(
            buf, "JPEG", quality=90)
        datos = imagenes.comprimir_recibo(buf.getvalue())

        primero = db.crear_recibo(vid, datos)
        db.crear_recibo(vid, datos)
        self.assertGreater(primero, 0)
        guardado = db.obtener_imagen_recibo(primero)
        self.assertEqual(bytes(guardado["imagen"]), datos)
        listado = db.listar_recibos(vid)
        self.assertEqual([r["orden"] for r in listado], [1, 2])
        self.assertEqual(set(listado[0]), {"id", "orden", "momento"})
        self.assertEqual(db.contar_recibos(vid), 2)

        pdf = pdf_report.generar_reporte_dia(uid, db.hoy())
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertGreater(len(pdf), 2000)

        # La clave foránea en cascada funciona igual que en SQLite.
        with db._conexion() as con:
            con.execute("DELETE FROM visitas WHERE id=?", (vid,))
        self.assertEqual(db.contar_recibos(vid), 0)

    def test_comprobante_ilegible_no_rompe_el_pdf_en_postgres(self):
        import pdf_report
        db = self.db
        uid, _ = self._usuario()
        rid = db.asignar_ruta_estructurada(
            uid, db.hoy(), [{"numero": "#52", "direccion": "52 Beech Rd",
                             "accion": "", "contacto": ""}], admin_id=uid)
        vid = db.registrar_visita(rid, "52 Beech Rd", "10:00", "11:00",
                                  "Regular", None, None, None)
        db.crear_recibo(vid, b"no soy un jpeg")
        pdf = pdf_report.generar_reporte_dia(uid, db.hoy())
        self.assertEqual(pdf[:4], b"%PDF")

    def test_llegadas_y_millas_en_postgres(self):
        import pdf_report
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        with db._conexion() as con:
            # Clock in relativo a ahora(): con horas fijas, a la madrugada
            # queda en el futuro y la llegada no encuentra punto anterior.
            momento_in = tests.momento_relativo(-120)
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (uid, "in", momento_in[:10], momento_in, 29.7604, -95.3698))
        primera = db.registrar_llegada(uid, orden=1, lat=29.9000,
                                       lon=-95.5000, precision_m=25)
        # Bloque 5: tocar dos veces con el tramo ya medido es un no-op; el
        # punto no se mueve.
        segunda = db.registrar_llegada(uid, orden=1, lat=29.9500,
                                       lon=-95.5500, precision_m=900)
        self.assertEqual(primera["id"], segunda["id"])
        self.assertTrue(segunda["ya_registrado"])
        self.assertEqual(segunda["lat"], 29.9000)
        with db._conexion() as con:
            filas = con.execute(
                "SELECT COUNT(*) AS n FROM llegadas WHERE usuario_id=? AND "
                "fecha=?", (uid, hoy)).fetchone()["n"]
        self.assertEqual(filas, 1)
        with db._conexion() as con:
            momento_out = tests.momento_relativo(60)
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (uid, "out", momento_out[:10], momento_out, 29.8000,
                 -95.4000))
        millas = db.millas_del_dia(uid, hoy)
        self.assertEqual(len(millas["llegadas"]), 1)
        self.assertEqual(len(millas["tramos"]), 2)
        self.assertGreater(millas["millas_calculadas"], 0.0)
        # Sin red (MERCH_SIN_OSRM=1) los tramos usan el respaldo recto x1.3.
        self.assertEqual(millas["tramos_estimados"], 2)
        self.assertEqual(millas["millas_calle"], 0.0)
        # La precisión del marcaje se guarda: con 900 m el tramo no es
        # confiable (antes se usaba la de la llegada).
        with db._conexion() as con:
            con.execute(
                "UPDATE marcajes SET precision_m=900 WHERE usuario_id=? "
                "AND fecha=? AND tipo='in'", (uid, hoy))
        millas = db.millas_del_dia(uid, hoy)
        self.assertFalse(millas["tramos"][0]["confiable"])
        pdf = pdf_report.generar_reporte_dia(uid, hoy)
        self.assertEqual(pdf[:4], b"%PDF")

    # -- bloque 4: créditos de tienda ----------------------------------
    def test_creditos_y_fotos_en_postgres(self):
        """BYTEA de fotos, totales que suman cajas y borrado en cascada."""
        import pdf_report
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        primero = db.crear_credito(uid, hoy, "900 Katy", 4, monto="120.50")
        db.crear_credito(uid, hoy, "900 Katy", 6)
        foto1 = db.crear_foto_credito(primero,
                                      b"\xff\xd8" + b"x" * 300 + b"\xff\xd9")
        db.crear_foto_credito(primero,
                              b"\xff\xd8" + b"y" * 300 + b"\xff\xd9")
        total = db.totales_creditos(uid=uid)
        self.assertEqual(total["filas"], 2)
        self.assertEqual(total["cajas_total"], 10)
        self.assertTrue(total["hay_montos"])
        self.assertAlmostEqual(total["monto_total"], 120.50)
        fotos = db.listar_fotos_credito(primero)
        self.assertEqual([f["orden"] for f in fotos], [1, 2])
        self.assertEqual(set(fotos[0]), {"id", "orden", "momento"})
        leido = db.obtener_imagen_credito(foto1)
        self.assertEqual(leido["imagen"],
                         b"\xff\xd8" + b"x" * 300 + b"\xff\xd9")
        pdf = pdf_report.generar_reporte_creditos(hoy, hoy)
        self.assertEqual(pdf[:4], b"%PDF")
        csv_bytes = pdf_report.creditos_a_csv(db.listar_creditos(uid=uid))
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        db.eliminar_credito(primero)
        self.assertEqual(db.contar_fotos_credito(primero), 0)
        self.assertIsNone(db.obtener_credito(primero))

    # -- bloque 5: sucesos, visita idempotente y llegada anclada --------
    def test_sucesos_y_visita_anclada_en_postgres(self):
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        ruta = db.asignar_ruta_estructurada(
            uid, hoy, [{"numero": "#900", "direccion": "900 Oak St",
                        "accion": "", "contacto": ""}], admin_id=None)
        llegada = db.registrar_llegada(uid, orden=1, lat=29.85,
                                       lon=-95.45, precision_m=20)
        # Visita anclada: hereda la ubicación y vincula la llegada.
        vid = db.registrar_visita(ruta, "900 Oak St", "09:00", "09:30",
                                  "Auditoría", None,
                                  llegada_id=llegada["id"])
        visita = db.obtener_visita(vid)
        self.assertEqual(visita["lat"], 29.85)
        self.assertIsNone(db.llegada_pendiente(uid, hoy))
        # Idempotente: el mismo guardado no duplica.
        vid2 = db.registrar_visita(ruta, "900 Oak St", "09:00", "09:30",
                                   "Auditoría")
        self.assertEqual(vid, vid2)
        # Sucesos con foto BYTEA y autor.
        foto = b"\xff\xd8" + b"x" * 200 + b"\xff\xd9"
        sid = db.crear_suceso(vid, uid, "Suceso en Postgres", fotos=[foto])
        lista = db.listar_sucesos(vid)
        self.assertEqual(len(lista), 1)
        self.assertEqual(lista[0]["texto"], "Suceso en Postgres")
        self.assertEqual(lista[0]["n_fotos"], 1)
        self.assertNotIn("imagen", lista[0])
        fotos = db.fotos_por_suceso([sid])[sid]
        self.assertEqual(db.obtener_imagen_suceso(fotos[0]["id"])
                         ["imagen"], foto)
        # Precisión del marcaje guardada en Postgres.
        db.registrar_marcaje(uid, "in", 29.76, -95.36, precision_m=17.5)
        with db._conexion() as con:
            fila = con.execute(
                "SELECT precision_m FROM marcajes WHERE usuario_id=? AND "
                "tipo='in'", (uid,)).fetchone()
        self.assertEqual(fila["precision_m"], 17.5)

    # -- bloque 7: expediente de tienda y reporte automático -----------
    def test_expediente_b7_en_postgres(self):
        import expediente
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        sufijo = uuid4().hex[:8]
        ruta = db.asignar_ruta_estructurada(
            uid, hoy, [{"numero": "#700", "direccion": "700 Pine St",
                        "accion": "", "contacto": ""}], admin_id=None)
        vid = db.registrar_visita(ruta, "700 Pine St", "09:00", "09:30",
                                  "Auditoría", None)
        # Catálogo y búsqueda tolerante.
        producto = db.crear_producto(f"Camphor {sufijo}")
        self.assertEqual(db.buscar_producto(f"CAMPHOR {sufijo}")["id"],
                         producto)
        linea_ok = db.registrar_producto_visita(vid, f"camphor {sufijo}", 3,
                                                "trabajado")
        self.assertTrue(linea_ok["reconocido"])
        desconocido = f"Mutton {sufijo}"
        linea_mala = db.registrar_producto_visita(vid, desconocido, 16,
                                                  "pedido")
        self.assertFalse(linea_mala["reconocido"])
        self.assertIsNone(linea_mala["producto_id"])
        self.assertEqual(len(db.listar_productos_visita(vid)), 2)
        # Mapear el no reconocido lo convierte en alias.
        res = db.mapear_producto_no_reconocido(desconocido,
                                               producto_id=producto)
        self.assertIn(desconocido, res["alias"])
        self.assertTrue(db.registrar_producto_visita(vid, desconocido, 1,
                                                     "pedido")["reconocido"])
        # Acuerdos, checklist, POD y categoría de incidencia.
        db.registrar_acuerdo_visita(vid, "programa", "Programa de prueba")
        self.assertEqual(len(db.listar_acuerdos_visita(vid)), 1)
        db.crear_tareas_sugeridas(vid)
        self.assertEqual(len(db.listar_tareas_visita(vid)),
                         len(db.TAREAS_SUGERIDAS))
        db.guardar_pod(vid, "FG-1", "$99.90", 4, hoy, hoy, 2, 3)
        pod = db.obtener_pod(vid)
        self.assertEqual(pod["monto"], 99.9)
        self.assertEqual(pod["paginas_factura"], 3)
        db.crear_incidencia(vid, "Otra", "SKU-7", 1, "powerwing",
                            categoria="powerwing_ocupado")
        self.assertEqual(
            db.listar_incidencias_de_visita(vid)[-1]["categoria"],
            "powerwing_ocupado")
        db.crear_credito(uid, hoy, "700 Pine St", 2, motivo="vencido",
                         numero_recibo="R-7", estado="en_casa")
        db.marcar_solo_venta(vid, True)
        # El reporte se arma y no rompe.
        texto = expediente.generar_reporte_dia(uid, hoy)
        self.assertIn("Reporte del día", texto)
        self.assertIn("700 Pine St", texto)
        self.assertIn("powerwing ocupado", texto)
        self.assertIn("Programa de prueba", texto)

    # -- bloque 3.1: distancias reales congeladas ----------------------
    def test_distancias_congeladas_y_odometro_en_postgres(self):
        import pdf_report
        db = self.db
        uid, _ = self._usuario()
        hoy = db.hoy()
        with db._conexion() as con:
            momento_in = tests.momento_relativo(-120)
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (uid, "in", momento_in[:10], momento_in, 29.7604, -95.3698))
        original = db.distancia_ruta_millas
        db.distancia_ruta_millas = lambda *a, **k: (238.5, 210.0)
        try:
            llegada = db.registrar_llegada(uid, orden=1, lat=32.7767,
                                           lon=-96.7970)
        finally:
            db.distancia_ruta_millas = original
        self.assertEqual(llegada["metodo"], db.METODO_CALLE)
        self.assertEqual(llegada["millas_ruta"], 238.5)
        # El servicio "cambia": el tramo congelado no se mueve.
        db.distancia_ruta_millas = lambda *a, **k: (999.0, 1.0)
        try:
            millas = db.millas_del_dia(uid, hoy)
            resultado = db.recalcular_tramos_del_dia(uid, hoy)
        finally:
            db.distancia_ruta_millas = original
        self.assertEqual(millas["millas_calle"], 238.5)
        self.assertEqual(resultado[db.METODO_CALLE], 0)
        # El odómetro manda como cifra oficial.
        db.guardar_ajuste_millas(uid, hoy, "240.2", "odometro del día")
        millas = db.millas_del_dia(uid, hoy)
        self.assertEqual(millas["millas_declaradas"], 240.2)
        self.assertEqual(millas["millas_oficiales"], 240.2)
        self.assertEqual(millas["millas_calculadas"], 238.5)
        pdf = pdf_report.generar_reporte_dia(uid, hoy)
        self.assertEqual(pdf[:4], b"%PDF")


if __name__ == "__main__":
    unittest.main()
