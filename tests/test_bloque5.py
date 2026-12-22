"""test_bloque5.py — mejoras del flujo (bloque 5).

Cubre:
- Hilo de sucesos por visita (sólo agregar; autor y permisos; fotos).
- Visita idempotente (doble toque no duplica).
- Visita atada a la llegada (hereda ubicación y la vincula).
- Llegadas ordenadas por HORA REAL (no por la ruta) y marca de fuera de orden.
- Precisión del GPS en los marcajes (extremos "poco confiables").
- El PDF muestra sucesos, coordenadas y marca el orden real distinto.
"""
from __future__ import annotations

import io
import unittest
from datetime import timedelta
from uuid import uuid4

import tests  # noqa: F401  (SQLite temporal, sin OSRM)

import database as db
import pdf_report

FECHA_DIA = "2026-12-14"
A = (29.7604, -95.3698)
B = (29.9000, -95.5000)
C = (30.0500, -95.6500)


def _jpeg(tam=(200, 300)):
    from PIL import Image

    img = Image.new("RGB", tam, (250, 248, 240))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=60)
    return buf.getvalue()


def _texto_pdf(pdf_bytes: bytes) -> str:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        return "\n".join(page.get_textpage().get_text_range()
                         for page in doc)
    finally:
        doc.close()


class Bloque5Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "B5 Merch", "b5_" + uuid4().hex[:10], "Merchandiser",
            "Bloque5_2026#")
        self.admin = db.crear_usuario(
            "B5 Admin", "b5a_" + uuid4().hex[:10], "Admin",
            "Bloque5_2026#")
        self.hoy = db.hoy()
        self.ruta = db.asignar_ruta_estructurada(
            self.uid, self.hoy,
            [{"numero": "#100", "direccion": "100 First St",
              "accion": "Auditoría", "contacto": ""}],
            admin_id=self.admin)

    def _visita(self, tienda="100 First St", ini="09:00", fin="09:30",
                tipo="Auditoría", ruta=None, repetida=False):
        return db.registrar_visita(
            ruta or self.ruta, tienda, ini, fin, tipo, None,
            permitir_repetida=repetida)

    def _marcaje_raw(self, uid, tipo, delta_min: int, punto):
        """Marcaje de HOY relativo a ``ahora()`` (delta en minutos).

        No horas fijas: a las 00:05 un clock in "de las 08:00" quedaría en
        el futuro y las llegadas (que sellan con ``ahora()``) no tendrían
        punto anterior. Ver ``tests.momento_relativo``.
        """
        momento = tests.momento_relativo(delta_min)
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (uid, tipo, momento[:10], momento, punto[0], punto[1]))


class SucesosTests(Bloque5Base):
    def test_agregar_y_listar_con_autor_y_fotos(self):
        vid = self._visita()
        sid = db.crear_suceso(vid, self.uid, "La tienda pidió reposición",
                              fotos=[_jpeg(), _jpeg()])
        self.assertIsInstance(sid, int)
        lista = db.listar_sucesos(vid)
        self.assertEqual(len(lista), 1)
        suceso = lista[0]
        self.assertEqual(suceso["texto"], "La tienda pidió reposición")
        self.assertEqual(suceso["autor"], "B5 Merch")
        self.assertEqual(suceso["n_fotos"], 2)
        self.assertNotIn("imagen", suceso)
        fotos = db.fotos_por_suceso([sid])[sid]
        self.assertEqual([f["orden"] for f in fotos], [1, 2])
        self.assertEqual(set(fotos[0]), {"id", "suceso_id", "orden",
                                         "momento"})
        leido = db.obtener_imagen_suceso(fotos[0]["id"])
        self.assertTrue(leido["imagen"].startswith(b"\xff\xd8"))
        self.assertEqual(db.contar_sucesos(vid), 1)

    def test_texto_obligatorio(self):
        vid = self._visita()
        for malo in ("", "   ", None):
            with self.assertRaises(ValueError):
                db.crear_suceso(vid, self.uid, malo)

    def test_orden_cronologico(self):
        vid = self._visita()
        db.crear_suceso(vid, self.uid, "primero")
        db.crear_suceso(vid, self.uid, "segundo")
        textos = [s["texto"] for s in db.listar_sucesos(vid)]
        self.assertEqual(textos, ["primero", "segundo"])

    def test_permisos(self):
        vid = self._visita()
        otro = db.crear_usuario("Otro", "otro_" + uuid4().hex[:8],
                                "Merchandiser", "Otro2026#")
        with self.assertRaises(PermissionError):
            db.crear_suceso(vid, otro, "no soy el dueño")
        # El admin puede comentar cualquier visita.
        sid = db.crear_suceso(vid, self.admin, "revisión del admin")
        self.assertEqual(db.listar_sucesos(vid)[-1]["autor"], "B5 Admin")
        self.assertGreater(sid, 0)

    def test_visita_inexistente_avisa(self):
        with self.assertRaises(ValueError):
            db.crear_suceso(99999999, self.uid, "hola")

    def test_solo_agregar_no_hay_editar_ni_borrar(self):
        for nombre in ("editar_suceso", "actualizar_suceso",
                       "borrar_suceso", "eliminar_suceso"):
            self.assertFalse(hasattr(db, nombre), nombre)

    def test_comentar_visita_de_dia_anterior(self):
        ayer = (db.ahora() - timedelta(days=1)).strftime("%Y-%m-%d")
        ruta_ayer = db.asignar_ruta_estructurada(
            self.uid, ayer, [{"numero": "#100",
                              "direccion": "100 First St",
                              "accion": "", "contacto": ""}],
            admin_id=self.admin)
        vid = self._visita(ruta=ruta_ayer, repetida=True)
        db.crear_suceso(vid, self.uid, "comentario del día anterior")
        recientes = db.visitas_recientes(self.uid, dias=14)
        self.assertIn(vid, [v["id"] for v in recientes])
        self.assertEqual([s["texto"] for s in db.listar_sucesos(vid)],
                         ["comentario del día anterior"])

    def test_sucesos_por_visita_en_lote(self):
        v1 = self._visita(ini="09:00", fin="09:30")
        v2 = self._visita(ini="10:00", fin="10:20")
        db.crear_suceso(v1, self.uid, "uno", fotos=[_jpeg()])
        db.crear_suceso(v2, self.uid, "dos")
        agrupado = db.sucesos_por_visita([v1, v2, 999999])
        self.assertEqual(len(agrupado[v1]), 1)
        self.assertEqual(len(agrupado[v1][0]["fotos"]), 1)
        self.assertEqual(agrupado[v2][0]["texto"], "dos")
        self.assertNotIn(999999, agrupado)
        self.assertEqual(db.sucesos_por_visita([]), {})


class VisitaIdempotenteTests(Bloque5Base):
    def test_doble_toque_no_duplica(self):
        v1 = self._visita()
        v2 = self._visita()
        self.assertEqual(v1, v2)
        with db._conexion() as con:
            n = con.execute(
                "SELECT COUNT(*) AS n FROM visitas WHERE ruta_id=?",
                (self.ruta,)).fetchone()["n"]
        self.assertEqual(n, 1)

    def test_otra_hora_o_otro_tipo_si_es_otra_visita(self):
        v1 = self._visita(ini="09:00", fin="09:30")
        v2 = self._visita(ini="10:00", fin="10:30")
        v3 = self._visita(tipo="Regular")
        self.assertEqual(len({v1, v2, v3}), 3)

    def test_permitir_repetida_crea_otra(self):
        v1 = self._visita(repetida=True)
        v2 = self._visita(repetida=True)
        self.assertNotEqual(v1, v2)

    def test_buscar_visita_igual(self):
        v1 = self._visita()
        self.assertEqual(
            db.buscar_visita_igual(self.ruta, "100 First St", "09:00",
                                   "09:30", "Auditoría"), v1)
        self.assertIsNone(
            db.buscar_visita_igual(self.ruta, "100 First St", "09:00",
                                   "09:30", "Regular"))


class VisitaAncladaALaLlegadaTests(Bloque5Base):
    def test_hereda_ubicacion_y_vincula_la_llegada(self):
        llegada = db.registrar_llegada(self.uid, orden=1, lat=B[0],
                                       lon=B[1], precision_m=20)
        self.assertIsNone(llegada["visita_id"])
        pendiente = db.llegada_pendiente(self.uid, self.hoy)
        self.assertEqual(pendiente["id"], llegada["id"])
        vid = db.registrar_visita(self.ruta, "100 First St", "09:00",
                                  "09:30", "Auditoría", None,
                                  llegada_id=llegada["id"])
        visita = db.obtener_visita(vid)
        self.assertEqual(visita["lat"], B[0])
        self.assertEqual(visita["lon"], B[1])
        with db._conexion() as con:
            fila = con.execute(
                "SELECT visita_id FROM llegadas WHERE id=?",
                (llegada["id"],)).fetchone()
        self.assertEqual(fila["visita_id"], vid)
        # Ya no queda pendiente ninguna llegada.
        self.assertIsNone(db.llegada_pendiente(self.uid, self.hoy))

    def test_llegada_inexistente_no_guarda_nada(self):
        with self.assertRaises(ValueError):
            db.registrar_visita(self.ruta, "100 First St", "09:00", "09:30",
                                "Auditoría", None, llegada_id=99999999)
        with db._conexion() as con:
            n = con.execute(
                "SELECT COUNT(*) AS n FROM visitas WHERE ruta_id=?",
                (self.ruta,)).fetchone()["n"]
        self.assertEqual(n, 0)

    def test_llegada_de_otro_dia_no_sirve(self):
        tmp_admin = self.admin
        otro_dia = (db.ahora() - timedelta(days=2)).strftime("%Y-%m-%d")
        ruta_ayer = db.asignar_ruta_estructurada(
            self.uid, otro_dia,
            [{"numero": "#100", "direccion": "100 First St",
              "accion": "", "contacto": ""}], admin_id=tmp_admin)
        with db._conexion() as con:
            con.execute(
                "INSERT INTO llegadas (fecha,usuario_id,orden,momento,lat,"
                "lon) VALUES (?,?,?,?,?,?)",
                (otro_dia, self.uid, 1, f"{otro_dia}T09:00:00-06:00",
                 B[0], B[1]))
            lid = con.execute(
                "SELECT id FROM llegadas WHERE fecha=? AND "
                "usuario_id=?", (otro_dia, self.uid)).fetchone()["id"]
        with self.assertRaises(ValueError):
            db.registrar_visita(self.ruta, "100 First St", "09:00", "09:30",
                                "Auditoría", None, llegada_id=lid)
        with db._conexion() as con:
            n = con.execute("SELECT COUNT(*) AS n FROM visitas WHERE "
                            "ruta_id=?", (self.ruta,)).fetchone()["n"]
        self.assertEqual(n, 0)
        self.assertIsNotNone(ruta_ayer)


class MillasPorHoraRealTests(Bloque5Base):
    def test_llegadas_desordenadas_se_ordenan_por_hora_real(self):
        self._marcaje_raw(self.uid, "in", -120, A)
        # Primera llega a la tienda del orden 2 y después a la del orden 1.
        db.registrar_llegada(self.uid, orden=2, lat=B[0], lon=B[1])
        db.registrar_llegada(self.uid, orden=1, lat=C[0], lon=C[1])
        self._marcaje_raw(self.uid, "out", 60, A)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertTrue(millas["orden_real_distinto"])
        etiquetas = [p["etiqueta"] for p in millas["puntos"]]
        self.assertIn("Llegada 1", etiquetas[1])
        self.assertIn("Llegada 2", etiquetas[2])
        # El punto 1 (por hora) es la llegada 2 del plan.
        self.assertEqual(millas["puntos"][1]["orden_plan"], 2)
        self.assertTrue(millas["puntos"][1]["fuera_de_orden"])
        self.assertTrue(any("orden real" in a for a in millas["avisos"]))
        # El segundo tramo se midió desde la llegada anterior (B), no
        # desde el clock in (A).
        esperado = db.distancia_millas(B[0], B[1], C[0], C[1])
        self.assertAlmostEqual(
            millas["tramos"][1]["millas"], round(esperado * 1.30, 2),
            places=2)

    def test_en_orden_normal_no_marca_nada(self):
        self._marcaje_raw(self.uid, "in", -120, A)
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        db.registrar_llegada(self.uid, orden=2, lat=C[0], lon=C[1])
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertFalse(millas["orden_real_distinto"])
        self.assertFalse(any(p.get("fuera_de_orden")
                             for p in millas["puntos"]))


class PrecisionDelGpsTests(Bloque5Base):
    def test_precision_se_guarda_en_el_marcaje(self):
        db.registrar_marcaje(self.uid, "in", A[0], A[1], precision_m=18.5)
        with db._conexion() as con:
            fila = con.execute(
                "SELECT precision_m FROM marcajes WHERE usuario_id=? AND "
                "tipo='in'", (self.uid,)).fetchone()
        self.assertEqual(fila["precision_m"], 18.5)

    def test_extremo_poco_confiable_marca_el_tramo(self):
        db.registrar_marcaje(self.uid, "in", A[0], A[1], precision_m=900)
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1],
                             precision_m=15)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertFalse(millas["tramos"][0]["confiable"])
        self.assertTrue(any("precisión peor" in a for a in millas["avisos"]))
        # El clock out (con precisión buena) sigue siendo confiable.
        db.registrar_marcaje(self.uid, "out", A[0], A[1], precision_m=10)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertTrue(millas["tramos"][-1]["confiable"])


class PdfBloque5Tests(Bloque5Base):
    def test_sucesos_bajo_la_visita(self):
        vid = self._visita()
        db.crear_suceso(vid, self.uid, "La tienda pidió reposición",
                        fotos=[_jpeg()])
        texto = _texto_pdf(pdf_report.generar_reporte_dia(self.uid,
                                                         self.hoy))
        self.assertIn("La tienda pidió reposición", texto)
        self.assertIn("Sucesos", texto)
        periodo = _texto_pdf(pdf_report.generar_reporte_periodo(
            self.uid, self.hoy, self.hoy))
        self.assertIn("La tienda pidió reposición", periodo)

    def test_sin_sucesos_no_aparece_el_bloque(self):
        self._visita()
        texto = _texto_pdf(pdf_report.generar_reporte_dia(self.uid,
                                                         self.hoy))
        self.assertNotIn("Sucesos", texto)

    def test_coordenadas_de_entrada_y_salida_en_el_pdf(self):
        self._marcaje_raw(self.uid, "in", -120, A)
        self._marcaje_raw(self.uid, "out", 60, B)
        texto = _texto_pdf(pdf_report.generar_reporte_dia(self.uid,
                                                         self.hoy))
        self.assertIn("29.76040", texto)
        self.assertIn("29.90000", texto)
        self.assertIn("GPS", texto)

    def test_pdf_marca_orden_real_distinto(self):
        self._marcaje_raw(self.uid, "in", -120, A)
        db.registrar_llegada(self.uid, orden=2, lat=B[0], lon=B[1])
        db.registrar_llegada(self.uid, orden=1, lat=C[0], lon=C[1])
        texto = _texto_pdf(pdf_report.generar_reporte_dia(self.uid,
                                                         self.hoy))
        self.assertIn("fuera del orden planificado", texto)


class MigracionPostgresTests(unittest.TestCase):
    def test_la_migracion_incluye_todas_las_tablas(self):
        import migrar_a_postgres as mig

        with db._conexion() as con:
            if db.hay_postgres():
                tablas = {r["table_name"] for r in con.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public'").fetchall()}
            else:
                tablas = {r["name"] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
        for exigida in ("usuarios", "rutas", "visitas", "incidencias",
                        "marcajes", "recibos_visita", "llegadas",
                        "creditos", "fotos_credito", "ajustes_millas",
                        "sucesos_visita", "fotos_suceso"):
            self.assertIn(exigida, tablas)
            self.assertIn(exigida, mig.TABLAS)


if __name__ == "__main__":
    unittest.main()
