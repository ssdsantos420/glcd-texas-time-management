"""test_millas.py — llegadas a tienda y millas del día (bloque 3).

Corre con SQLite (tests/__init__.py fuerza ese motor). Las mismas
funciones se prueban contra Postgres en tests/test_postgres.py.

Regla de honestidad del bloque: las millas son una estimación geográfica
entre puntos confirmados por la persona, nunca el odómetro del vehículo.
"""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (garantiza el entorno SQLite temporal)

import database as db
import pdf_report

# Puntos de referencia en Texas (lat, lon)
HOUSTON = (29.7604, -95.3698)
DALLAS = (32.7767, -96.7970)
A = (29.7604, -95.3698)
B = (29.9000, -95.5000)
C = (30.0500, -95.6500)
D = (29.8000, -95.4000)


class MillasBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Millas User", "millas_" + uuid4().hex[:8], "Merchandiser",
            "Millas2026#")
        self.hoy = db.hoy()
        self.ruta = db.asignar_ruta_estructurada(
            self.uid, self.hoy,
            [{"numero": "#1", "direccion": "1 Main St", "accion": "",
              "contacto": ""},
             {"numero": "#2", "direccion": "2 Oak Rd", "accion": "",
              "contacto": ""}], admin_id=self.uid)

    def _marcaje(self, tipo, delta_min: int, punto):
        """Marcaje de HOY con momento relativo a ``ahora()`` (delta en min).

        No se usan horas fijas: si la suite corre a las 00:05, un clock in
        "de las 08:00" queda en el futuro y las llegadas (que sellan con
        ``ahora()``) no encuentran punto anterior → tramo ``sin_calcular``.
        Negativo = antes de ahora (entrada); positivo = después (salida).
        Ver ``tests.momento_relativo``.
        """
        momento = tests.momento_relativo(delta_min)
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (self.uid, tipo, momento[:10], momento,
                 punto[0], punto[1]))


class HaversineTests(unittest.TestCase):
    def test_ida_y_vuelta_da_cero(self):
        self.assertEqual(
            db.distancia_millas(HOUSTON[0], HOUSTON[1],
                                HOUSTON[0], HOUSTON[1]), 0.0)

    def test_houston_dallas_son_unas_225_millas(self):
        millas = db.distancia_millas(HOUSTON[0], HOUSTON[1],
                                     DALLAS[0], DALLAS[1])
        self.assertAlmostEqual(millas, 225.0, delta=2.25)   # 1%

    def test_tramo_corto_es_coherente(self):
        # 0.1 grado de latitud son ~6.9 millas.
        millas = db.distancia_millas(29.0, -95.0, 29.1, -95.0)
        self.assertAlmostEqual(millas, 6.9, delta=0.1)

    def test_sin_coordenadas_da_cero(self):
        self.assertEqual(db.distancia_millas(None, None, 29.0, -95.0), 0.0)


class LlegadaTests(MillasBase):
    def test_registrar_llegada_guarda_hora_y_gps(self):
        fila = db.registrar_llegada(self.uid, orden=1, lat=A[0], lon=A[1],
                                    precision_m=35)
        self.assertGreater(fila["id"], 0)
        self.assertEqual(fila["orden"], 1)
        self.assertEqual(fila["lat"], A[0])
        self.assertEqual(fila["precision_m"], 35)
        self.assertIsNone(fila["visita_id"])

    def test_llegada_duplicada_no_mueve_el_punto_ya_medido(self):
        """Bloque 5: si el tramo ya está medido, el segundo toque es no-op."""
        self._marcaje("in", -120, A)
        primera = db.registrar_llegada(self.uid, orden=1, lat=A[0], lon=A[1])
        self.assertEqual(primera["metodo"], db.METODO_RECTO)   # sin red
        segunda = db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        self.assertEqual(primera["id"], segunda["id"])
        self.assertTrue(segunda["ya_registrado"])
        self.assertFalse(primera["ya_registrado"])
        self.assertEqual(segunda["lat"], A[0])       # el punto no se movió
        self.assertEqual(segunda["millas_ruta"],
                         primera["millas_ruta"])     # tampoco el tramo
        with db._conexion() as con:
            self.assertEqual(con.execute(
                "SELECT COUNT(*) AS n FROM llegadas WHERE usuario_id=?",
                (self.uid,)).fetchone()["n"], 1)

    def test_llegada_sin_ubicacion_se_puede_corregir(self):
        """Si no se había medido (sin GPS), el segundo toque sí corrige."""
        self._marcaje("in", -120, A)
        primera = db.registrar_llegada(self.uid, orden=1)
        self.assertEqual(primera["metodo"], db.METODO_SIN_CALCULAR)
        segunda = db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        self.assertFalse(segunda["ya_registrado"])
        self.assertEqual(segunda["lat"], B[0])
        self.assertNotEqual(segunda["metodo"], db.METODO_SIN_CALCULAR)

    def test_orden_automatico_es_el_siguiente_del_dia(self):
        db.registrar_llegada(self.uid, lat=A[0], lon=A[1])
        segunda = db.registrar_llegada(self.uid, lat=B[0], lon=B[1])
        self.assertEqual(segunda["orden"], 2)

    def test_sin_gps_se_registra_igual(self):
        fila = db.registrar_llegada(self.uid, orden=1)
        self.assertIsNone(fila["lat"])
        self.assertIsNone(fila["lon"])
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(len(millas["llegadas"]), 1)
        self.assertTrue(any("sin ubicación" in p["etiqueta"]
                            for p in millas["puntos"]))

    def test_vincular_llegada_a_visita(self):
        llegada = db.registrar_llegada(self.uid, orden=1, lat=A[0], lon=A[1])
        visita = db.registrar_visita(self.ruta, "1 Main St", "08:00",
                                     "09:00", "Regular", None, A[0], A[1])
        db.vincular_llegada(self.uid, self.hoy, 1, visita)
        filas = db.listar_llegadas(self.uid, self.hoy)
        self.assertEqual(filas[0]["visita_id"], visita)
        self.assertEqual(filas[0]["tienda"], "1 Main St")
        self.assertEqual(db.millas_del_dia(self.uid, self.hoy)["sin_visita"],
                         [])


class MillasDelDiaTests(MillasBase):
    def _dia_completo(self):
        """clock in A, llegadas B y C, clock out D."""

        def _llegada(orden, punto, precision):
            return db.registrar_llegada(self.uid, orden=orden, lat=punto[0],
                                        lon=punto[1], precision_m=precision)

        self._marcaje("in", -120, A)
        _llegada(1, B, 30)
        _llegada(2, C, 900)      # precisión mala a propósito
        self._marcaje("out", 60, D)

    def test_los_tramos_se_arman_en_orden(self):
        self._dia_completo()
        millas = db.millas_del_dia(self.uid, self.hoy)
        etiquetas = [t["desde"] for t in millas["tramos"]]
        self.assertTrue(etiquetas[0].startswith("Entrada"))
        self.assertTrue(etiquetas[1].startswith("Llegada 1"))
        self.assertTrue(etiquetas[2].startswith("Llegada 2"))
        self.assertTrue(millas["tramos"][-1]["hasta"].startswith("Salida"))

    def test_el_acumulado_crece_en_orden(self):
        self._dia_completo()
        millas = db.millas_del_dia(self.uid, self.hoy)
        tramos = millas["tramos"]
        self.assertEqual(len(tramos), 3)
        total = 0.0
        for tramo in tramos:
            self.assertGreater(tramo["millas"], 0.0)
            self.assertGreater(tramo["millas_recto"], 0.0)
            total += tramo["millas"]
            self.assertAlmostEqual(tramo["acumulado"], total, places=6)
            # Sin red (MERCH_SIN_OSRM=1) cada tramo usa el respaldo.
            self.assertEqual(tramo["metodo"], db.METODO_RECTO)
        self.assertAlmostEqual(millas["millas_calculadas"], total, places=6)
        self.assertAlmostEqual(millas["millas_estimadas"], total, places=6)
        self.assertEqual(millas["millas_calle"], 0.0)
        self.assertEqual(millas["tramos_estimados"], 3)
        self.assertAlmostEqual(millas["millas_oficiales"],
                               millas["millas_calculadas"], places=6)

    def test_el_primer_tramo_es_la_distancia_conocida(self):
        self._dia_completo()
        millas = db.millas_del_dia(self.uid, self.hoy)
        esperado = db.distancia_millas(A[0], A[1], B[0], B[1])
        self.assertAlmostEqual(millas["tramos"][0]["millas_recto"], esperado,
                               places=2)
        self.assertAlmostEqual(millas["tramos"][0]["millas"],
                               round(esperado * db.FACTOR_RUTA, 2),
                               places=6)

    def test_precision_mala_marca_el_tramo_poco_confiable(self):
        self._dia_completo()
        millas = db.millas_del_dia(self.uid, self.hoy)
        confiables = [t["confiable"] for t in millas["tramos"]]
        self.assertEqual(confiables, [True, False, False])
        self.assertTrue(any("poco confiable" in a for a in millas["avisos"]))

    def test_sin_clock_out_calcula_hasta_la_ultima_llegada(self):
        self._marcaje("in", -120, A)
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        db.registrar_llegada(self.uid, orden=2, lat=C[0], lon=C[1])
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(len(millas["tramos"]), 2)
        self.assertTrue(millas["tramos"][-1]["hasta"].startswith("Llegada 2"))
        self.assertTrue(any("clock out" in a for a in millas["avisos"]))

    def test_sin_clock_in_avisa_y_cuenta_desde_las_llegadas(self):
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        db.registrar_llegada(self.uid, orden=2, lat=C[0], lon=C[1])
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(len(millas["tramos"]), 1)
        self.assertTrue(any("clock in" in a for a in millas["avisos"]))

    def test_dia_sin_datos_da_cero_y_no_rompe(self):
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(millas["millas_directas"], 0.0)
        self.assertEqual(millas["millas_estimadas"], 0.0)
        self.assertEqual(millas["tramos"], [])
        pdf = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")

    def test_solo_clock_in_y_out_es_un_tramo(self):
        self._marcaje("in", -120, A)
        self._marcaje("out", 60, B)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(len(millas["tramos"]), 1)
        self.assertGreater(millas["millas_directas"], 0.0)


class ReporteConMillasTests(MillasBase):
    def test_el_reporte_del_dia_incluye_el_recorrido(self):
        self._marcaje("in", -120, A)
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        db.registrar_llegada(self.uid, orden=2, lat=C[0], lon=C[1])
        self._marcaje("out", 60, D)
        sin = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(sin[:4], b"%PDF")
        self.assertGreater(len(sin), 900)

    def test_llegada_sin_reporte_aparece_en_el_pdf(self):
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(len(millas["sin_visita"]), 1)
        pdf = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")

    def test_reporte_de_periodo_tambien(self):
        self._marcaje("in", -120, A)
        db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        self._marcaje("out", 60, D)
        pdf = pdf_report.generar_reporte_periodo(self.uid, self.hoy,
                                                 self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertGreater(len(pdf), 900)


if __name__ == "__main__":
    unittest.main()
