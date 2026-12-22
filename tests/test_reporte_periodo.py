"""test_reporte_periodo.py — reporte de actividad por rango de fechas.

Cubre la necesidad operativa: el merchandiser tiene que poder sacar sus
horas y sus tiendas de una semana (no de un día suelto) y descargarlas en
PDF, con la tabla en pantalla saliendo de la misma fuente de datos.

Usa la BD temporal de tests/__init__.py; nunca toca data/merchandising.db.
"""
from __future__ import annotations

import unittest

import tests  # noqa: F401  (fija MERCH_DB_PATH / MERCH_MEDIA_DIR)

import database as db  # noqa: E402
import pdf_report  # noqa: E402

PW = "AdminTest2026!"


class ReportePeriodoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db(PW)
        cls.uid = db.crear_usuario("QA Periodo", "qa_periodo", "Merchandiser",
                                   "MerchTest2026!")
        # Día 1: 08:00 a 17:00 => 9 h (540 min), con una ruta y una visita.
        cls.dia1 = "2026-12-07"
        cls._marcaje(cls.dia1, "in", "08:00:00")
        cls._marcaje(cls.dia1, "out", "17:00:00")
        tiendas = [{"numero": "#7231", "direccion": "4702 Irvington Blvd",
                    "accion": "Revisita", "contacto": ""}]
        db.asignar_ruta_estructurada(cls.uid, cls.dia1, tiendas,
                                     admin_id=cls.uid)
        ruta = db.obtener_ruta_del_dia(cls.uid, cls.dia1)
        db.registrar_visita(ruta["id"], "#7231", "09:10", "10:05",
                            "merchandising", "Revisión de anaquel")
        # Día 3: solo entrada (jornada abierta).
        cls.dia3 = "2026-12-09"
        cls._marcaje(cls.dia3, "in", "07:45:00")

    @staticmethod
    def _marcaje(fecha: str, tipo: str, hora: str) -> None:
        """Inserta un marcaje con fecha/hora fija (registrar_marcaje usa ahora())."""
        momento = f"{fecha}T{hora}-06:00"
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon) "
                "VALUES (?,?,?,?,?,?)",
                (ReportePeriodoTests.uid, tipo, fecha, momento,
                 29.76, -95.36))

    # ----------------------------------------------------------- pruebas
    def test_resumen_del_periodo_suma_horas_y_tiendas(self):
        filas = pdf_report.resumen_periodo(self.uid, "2026-12-07",
                                           "2026-12-09")
        self.assertEqual(len(filas), 2, "deberían ser 2 días con actividad")
        dia1 = next(f for f in filas if f["fecha"] == self.dia1)
        self.assertAlmostEqual(dia1["minutos"], 540.0, places=1)
        self.assertEqual(len(dia1["visitas"]), 1)
        self.assertEqual(dia1["visitas"][0]["tienda"], "#7231")
        self.assertFalse(dia1["abierta"])

    def test_dia_sin_salida_queda_marcado_como_abierto(self):
        filas = pdf_report.resumen_periodo(self.uid, self.dia3, self.dia3)
        self.assertEqual(len(filas), 1)
        self.assertTrue(filas[0]["abierta"])
        self.assertIsNone(filas[0]["salida"])

    def test_rango_sin_actividad_no_inventa_filas(self):
        filas = pdf_report.resumen_periodo(self.uid, "2026-11-01",
                                           "2026-11-05")
        self.assertEqual(filas, [])

    def test_pdf_del_periodo_es_pdf_valido(self):
        pdf = pdf_report.generar_reporte_periodo(self.uid, "2026-12-07",
                                                 "2026-12-09")
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreater(len(pdf), 800, "el PDF del período salió vacío")

    def test_pdf_sin_actividad_tambien_es_valido(self):
        pdf = pdf_report.generar_reporte_periodo(self.uid, "2026-11-01",
                                                 "2026-11-05")
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreater(len(pdf), 400)

    def test_rango_invertido_se_corrige(self):
        filas = pdf_report.resumen_periodo(self.uid, "2026-12-09",
                                           "2026-12-07")
        self.assertEqual(len(filas), 2)


if __name__ == "__main__":
    unittest.main()
