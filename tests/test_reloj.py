"""test_reloj.py — la suite no depende de la hora del reloj.

Motivo (bug de la madrugada): los tests que mezclan marcajes insertados a
mano con ``registrar_llegada``/``registrar_marcaje`` (que sellan el
momento con ``ahora()``) usaban horas fijas tipo "08:00:00". A las 00:05
ese clock in queda en el futuro, la llegada no encuentra punto anterior y
el tramo sale ``sin_calcular`` (0.0 mi): la suite quedaba verde de día y
roja de noche.

Acá se congela el reloj a las 00:05 con ``unittest.mock.patch`` de
``database.ahora``/``database.hoy`` y se repite el flujo crítico.
"""
from __future__ import annotations

import unittest
from unittest import mock
from uuid import uuid4

import tests

import database as db

A = (29.7604, -95.3698)
B = (29.9000, -95.5000)
C = (30.0500, -95.6500)


class RelojMadrugadaTests(unittest.TestCase):
    """El flujo normal, pero con el reloj fijado a las 00:05 de hoy."""

    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        base = db.ahora()
        self.fijo = base.replace(hour=0, minute=5, second=0, microsecond=0)
        self.hoy = self.fijo.strftime("%Y-%m-%d")
        self._parches = [
            mock.patch.object(db, "ahora", return_value=self.fijo),
            mock.patch.object(db, "hoy", return_value=self.hoy),
        ]
        for parche in self._parches:
            parche.start()
        self.addCleanup(self._detener)

    def _detener(self):
        for parche in reversed(self._parches):
            parche.stop()
        self._parches = []

    def _usuario(self):
        return db.crear_usuario("Madrugada", "mad_" + uuid4().hex[:8],
                                "Merchandiser", "Madrugada2026#")

    def test_el_reloj_esta_realmente_en_la_madrugada(self):
        self.assertEqual(db.ahora().hour, 0)
        self.assertEqual(db.ahora().minute, 5)
        self.assertEqual(db.hoy(), self.hoy)

    def test_clock_in_relativo_queda_antes_de_ahora(self):
        momento = tests.momento_relativo(-120)
        self.assertEqual(momento[:10], self.hoy)
        self.assertLess(momento, self.fijo.isoformat())

    def test_el_momento_relativo_no_se_sale_de_hoy(self):
        for delta in (-10000, -120, 0, 120, 10000):
            momento = tests.momento_relativo(delta)
            self.assertEqual(momento[:10], self.hoy, delta)

    def test_llegada_a_las_00_05_mide_el_tramo(self):
        uid = self._usuario()
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (uid, "in", self.hoy, tests.momento_relativo(-120),
                 A[0], A[1]))
        llegada = db.registrar_llegada(uid, orden=1, lat=B[0], lon=B[1])
        self.assertEqual(llegada["fecha"], self.hoy)
        self.assertNotEqual(llegada["metodo"], db.METODO_SIN_CALCULAR)
        self.assertGreater(llegada["millas_ruta"], 0.0)
        millas = db.millas_del_dia(uid, self.hoy)
        self.assertGreater(millas["millas_calculadas"], 0.0)
        self.assertEqual(millas["tramos_estimados"], 1)   # sin OSRM en tests

    def test_dia_completo_a_las_00_05(self):
        uid = self._usuario()
        ruta = db.asignar_ruta_estructurada(
            uid, self.hoy,
            [{"numero": "#1", "direccion": "1 Main St", "accion": "",
              "contacto": ""}], admin_id=None)
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (uid, "in", self.hoy, tests.momento_relativo(-120),
                 A[0], A[1]))
        llegada = db.registrar_llegada(uid, orden=1, lat=B[0], lon=B[1])
        # La visita queda anclada a la llegada y hereda su ubicación.
        vid = db.registrar_visita(ruta, "1 Main St", "00:01", "00:04",
                                  "Regular", None,
                                  llegada_id=llegada["id"])
        self.assertEqual(db.obtener_visita(vid)["lat"], B[0])
        # El clock out cierra el tramo desde la llegada.
        db.registrar_marcaje(uid, "out", C[0], C[1])
        millas = db.millas_del_dia(uid, self.hoy)
        self.assertEqual(len(millas["tramos"]), 2)
        self.assertTrue(all(t["metodo"] != db.METODO_SIN_CALCULAR
                            for t in millas["tramos"]))
        self.assertGreater(millas["millas_calculadas"], 0.0)


class GuardiaHorasFijasTests(unittest.TestCase):
    """Guardia anti-regresión para el bug de la madrugada.

    Un momento con la FECHA DE HOY y una hora fija (p. ej. "08:00:00")
    queda en el futuro si la suite corre a la madrugada. Los tests deben
    usar ``tests.momento_relativo`` (o fechas históricas completas que no
    se comparan con ``ahora()``).
    """

    def test_ningun_test_usa_hora_fija_con_el_dia_de_hoy(self):
        from pathlib import Path

        raiz = Path(__file__).resolve().parent
        expresiones = ('f"{self.hoy}T', 'f"{hoy}T',
                       "f'{self.hoy}T", "f'{hoy}T")
        for archivo in raiz.glob("test_*.py"):
            if archivo.name == "test_reloj.py":
                continue
            texto = archivo.read_text(encoding="utf-8")
            for expresion in expresiones:
                self.assertNotIn(
                    expresion, texto,
                    f"{archivo.name} usa {expresion}: hora fija con el día "
                    "de hoy (ver tests.momento_relativo)")


if __name__ == "__main__":
    unittest.main()
