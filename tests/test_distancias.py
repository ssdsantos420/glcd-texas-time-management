"""test_distancias.py — distancias reales por calle con OSRM (bloque 3.1).

Reglas que se prueban acá:
- Un tramo conocido (Houston–Dallas) mide entre 230 y 245 millas.
- Si el servicio falla, el tramo se guarda con ``recto_x1.3`` y no lanza.
- Un tramo ya medido NO se recalcula nunca (ni al reabrir el reporte ni con
  el botón de recálculo).
- El odómetro declarado es la cifra oficial; sin ajuste, la oficial es la
  calculada.

La suite corre con MERCH_SIN_OSRM=1 (sin red). Las pruebas que simulan el
servicio lo hacen con monkeypatch; la del tramo Houston–Dallas habilita la
red sólo mientras dura y se omite si no hay internet.
"""
from __future__ import annotations

import os
import unittest
from uuid import uuid4

import tests  # noqa: F401  (fuerza SQLite y MERCH_SIN_OSRM)

import database as db
import pdf_report

HOUSTON = (29.7604, -95.3698)
DALLAS = (32.7767, -96.7970)
A = (29.7604, -95.3698)
B = (29.9000, -95.5000)
C = (30.0500, -95.6500)


class DistanciasBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Millas Reales", "dist_" + uuid4().hex[:10], "Merchandiser",
            "Distancias2026#")
        self.hoy = db.hoy()

    def _marcaje(self, tipo, delta_min: int, punto):
        """Marcaje de HOY relativo a ``ahora()`` (delta en minutos).

        No se usan horas fijas: a las 00:05 un clock in "de las 08:00"
        queda en el futuro y las llegadas (que sellan con ``ahora()``) no
        encuentran punto anterior. Ver ``tests.momento_relativo``.
        """
        momento = tests.momento_relativo(delta_min)
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (self.uid, tipo, momento[:10], momento,
                 punto[0], punto[1]))

    def _simular(self, respuesta):
        """Reemplaza la consulta a OSRM por un valor fijo (o None)."""
        original = db.distancia_ruta_millas
        db.distancia_ruta_millas = lambda *a, **k: respuesta
        return original

    def _restaurar(self, original):
        db.distancia_ruta_millas = original


class ServicioRealTests(DistanciasBase):
    def test_tramo_houston_dallas_por_calle(self):
        """230 a 245 millas: la distancia real por carretera."""
        previo = os.environ.pop("MERCH_SIN_OSRM", None)
        try:
            resultado = db.distancia_ruta_millas(HOUSTON[0], HOUSTON[1],
                                                 DALLAS[0], DALLAS[1])
        finally:
            os.environ["MERCH_SIN_OSRM"] = previo or "1"
        if resultado is None:
            self.skipTest("OSRM no respondió ahora (sin internet o caído)")
        millas, minutos = resultado
        self.assertGreaterEqual(millas, 230.0)
        self.assertLessEqual(millas, 245.0)
        self.assertGreater(minutos, 0.0)


class ServicioCaidoTests(DistanciasBase):
    def test_servicio_que_devuelve_none_usa_recto(self):
        self._marcaje("in", -120, A)
        original = self._simular(None)
        try:
            fila = db.registrar_llegada(self.uid, orden=1, lat=B[0],
                                        lon=B[1])
        finally:
            self._restaurar(original)
        self.assertEqual(fila["metodo"], db.METODO_RECTO)
        self.assertIsNotNone(fila["calculado_en"])
        recto = db.distancia_millas(A[0], A[1], B[0], B[1])
        self.assertAlmostEqual(fila["millas_ruta"],
                               round(recto * db.FACTOR_RUTA, 2), places=2)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(millas["tramos_estimados"], 1)
        self.assertEqual(millas["millas_calle"], 0.0)
        pdf = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")

    def test_servicio_que_revienta_no_lanza(self):
        self._marcaje("in", -120, A)

        def _boom(*args, **kwargs):
            raise RuntimeError("sin red")

        original = db.distancia_ruta_millas
        db.distancia_ruta_millas = _boom
        try:
            fila = db.registrar_llegada(self.uid, orden=1, lat=B[0],
                                        lon=B[1])
        finally:
            self._restaurar(original)
        self.assertEqual(fila["metodo"], db.METODO_RECTO)

    def test_consulta_directa_no_lanza_sin_red(self):
        # Con MERCH_SIN_OSRM=1 devuelve None y no toca la red.
        self.assertIsNone(db.distancia_ruta_millas(A[0], A[1], B[0], B[1]))
        self.assertIsNone(db.distancia_ruta_millas(None, None, B[0], B[1]))


class CongeladoTests(DistanciasBase):
    def test_el_tramo_medido_no_se_recalcula(self):
        self._marcaje("in", -120, A)
        original = self._simular((238.5, 210.0))
        try:
            fila = db.registrar_llegada(self.uid, orden=1,
                                        lat=DALLAS[0], lon=DALLAS[1])
        finally:
            self._restaurar(original)
        self.assertEqual(fila["metodo"], db.METODO_CALLE)
        self.assertEqual(fila["millas_ruta"], 238.5)

        # El servicio ahora "dice" otra cosa: el tramo guardado no cambia.
        original = self._simular((999.0, 1.0))
        try:
            millas = db.millas_del_dia(self.uid, self.hoy)
            segunda = db.millas_del_dia(self.uid, self.hoy)
            resultado = db.recalcular_tramos_del_dia(self.uid, self.hoy)
        finally:
            self._restaurar(original)
        self.assertEqual(millas["tramos"][0]["millas"], 238.5)
        self.assertEqual(segunda["tramos"][0]["millas"], 238.5)
        self.assertEqual(millas["millas_calle"], 238.5)
        self.assertEqual(resultado[db.METODO_CALLE], 0)
        self.assertEqual(db.millas_del_dia(self.uid, self.hoy)
                         ["millas_calle"], 238.5)

    def test_el_tramo_anterior_se_guarda_en_la_llegada(self):
        self._marcaje("in", -120, A)
        original = self._simular((5.0, 8.0))
        try:
            db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
            segunda = db.registrar_llegada(self.uid, orden=2, lat=C[0],
                                           lon=C[1])
        finally:
            self._restaurar(original)
        self.assertEqual(segunda["millas_ruta"], 5.0)     # tramo B -> C
        self.assertEqual(segunda["metodo"], db.METODO_CALLE)

    def test_el_clock_out_congela_el_tramo_de_cierre(self):
        self._marcaje("in", -120, A)
        original = self._simular((5.0, 8.0))
        try:
            db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
            db.registrar_marcaje(self.uid, "out", C[0], C[1])
        finally:
            self._restaurar(original)
        with db._conexion() as con:
            salida = con.execute(
                "SELECT millas_ruta, metodo FROM marcajes WHERE "
                "usuario_id=? AND tipo='out'", (self.uid,)).fetchone()
        self.assertEqual(salida["millas_ruta"], 5.0)
        self.assertEqual(salida["metodo"], db.METODO_CALLE)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(len(millas["tramos"]), 2)
        self.assertEqual(millas["millas_calle"], 10.0)

    def test_el_boton_remide_solo_los_estimados(self):
        self._marcaje("in", -120, A)
        original = self._simular(None)
        try:
            db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        finally:
            self._restaurar(original)
        self.assertEqual(db.millas_del_dia(self.uid, self.hoy)
                         ["tramos_estimados"], 1)
        original = self._simular((12.5, 20.0))
        try:
            resultado = db.recalcular_tramos_del_dia(self.uid, self.hoy)
        finally:
            self._restaurar(original)
        self.assertEqual(resultado[db.METODO_CALLE], 1)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(millas["tramos_estimados"], 0)
        self.assertEqual(millas["millas_calle"], 12.5)

    def test_sin_ubicacion_no_inventa_millas(self):
        self._marcaje("in", -120, A)
        fila = db.registrar_llegada(self.uid, orden=1)      # sin GPS
        self.assertEqual(fila["metodo"], db.METODO_SIN_CALCULAR)
        self.assertEqual(fila["millas_ruta"], 0.0)
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(millas["tramos"][0]["millas"], 0.0)
        self.assertEqual(millas["tramos_estimados"], 1)


class AjusteOdometroTests(DistanciasBase):
    def _dia_con_tramo(self):
        self._marcaje("in", -120, A)
        original = self._simular((40.0, 50.0))
        try:
            db.registrar_llegada(self.uid, orden=1, lat=B[0], lon=B[1])
        finally:
            self._restaurar(original)

    def test_sin_ajuste_la_oficial_es_la_calculada(self):
        self._dia_con_tramo()
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertIsNone(millas["millas_declaradas"])
        self.assertEqual(millas["millas_oficiales"],
                         millas["millas_calculadas"])

    def test_el_odometro_manda(self):
        self._dia_con_tramo()
        db.guardar_ajuste_millas(self.uid, self.hoy, "48.7", "ida a Katy")
        millas = db.millas_del_dia(self.uid, self.hoy)
        self.assertEqual(millas["millas_declaradas"], 48.7)
        self.assertEqual(millas["millas_oficiales"], 48.7)
        self.assertEqual(millas["millas_calculadas"], 40.0)
        self.assertEqual(millas["ajuste"]["nota"], "ida a Katy")
        pdf = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertIsNotNone(db.obtener_ajuste_millas(self.uid, self.hoy))

    def test_guardar_dos_veces_reemplaza(self):
        self._dia_con_tramo()
        db.guardar_ajuste_millas(self.uid, self.hoy, "50")
        db.guardar_ajuste_millas(self.uid, self.hoy, "51.5", "corregido")
        ajuste = db.obtener_ajuste_millas(self.uid, self.hoy)
        self.assertEqual(ajuste["millas_odometro"], 51.5)
        self.assertEqual(ajuste["nota"], "corregido")

    def test_ajuste_invalido_avisa(self):
        with self.assertRaises(ValueError):
            db.guardar_ajuste_millas(self.uid, self.hoy, "bastante")
        with self.assertRaises(ValueError):
            db.guardar_ajuste_millas(self.uid, self.hoy, "-3")


if __name__ == "__main__":
    unittest.main()
