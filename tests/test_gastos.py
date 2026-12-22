"""test_gastos.py — gastos por día, eventos y reporte de días sin ruta.

Corre con SQLite (tests/__init__.py fuerza ese motor). Las mismas funciones
se prueban contra Postgres si se agregan allá en el futuro.
"""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (entorno SQLite temporal + sin OSRM)

import database as db
import pdf_report


class GastosBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Gastos User", "gastos_" + uuid4().hex[:8], "Merchandiser",
            "Gastos2026#")
        self.fecha = db.hoy()


class GastosTests(GastosBase):
    def test_crear_y_listar(self):
        gid = db.crear_gasto(self.uid, self.fecha, "gasolina", 25.5,
                             "Shell I-10")
        gastos = db.listar_gastos(self.fecha, self.uid)
        self.assertEqual(len(gastos), 1)
        self.assertEqual(gastos[0]["id"], gid)
        self.assertAlmostEqual(gastos[0]["monto"], 25.5)

    def test_total_y_sin_monto(self):
        db.crear_gasto(self.uid, self.fecha, "comida", 10)
        db.crear_gasto(self.uid, self.fecha, "peaje", None,
                       "recibo perdido")
        t = db.total_gastos(self.fecha, self.uid)
        self.assertAlmostEqual(t["total"], 10.0)
        self.assertEqual(t["sin_monto"], 1)

    def test_monto_invalido_rechazado(self):
        with self.assertRaises(ValueError):
            db.crear_gasto(self.uid, self.fecha, "gasolina", -5)
        with self.assertRaises(ValueError):
            db.crear_gasto(self.uid, self.fecha, "gasolina", "no es numero")

    def test_sin_monto_necesita_descripcion(self):
        with self.assertRaises(ValueError):
            db.crear_gasto(self.uid, self.fecha, "gasolina", None)

    def test_concepto_desconocido_pasa_a_otro(self):
        gid = db.crear_gasto(self.uid, self.fecha, "cohetes", 9)
        g = db.listar_gastos(self.fecha, self.uid)[0]
        self.assertEqual(g["concepto"], "otro")

    def test_foto_gasto_roundtrip(self):
        gid = db.crear_gasto(self.uid, self.fecha, "hotel", 120)
        from tests.test_pdf import _jpeg
        fid = db.crear_foto_gasto(gid, _jpeg((200, 300)))
        fotos = db.listar_fotos_gasto(gid)
        self.assertEqual(len(fotos), 1)
        img = db.obtener_imagen_gasto(fid)
        self.assertTrue(img["imagen"])
        self.assertEqual(img["tipo_mime"], "image/jpeg")

    def test_eventos(self):
        db.crear_evento_dia(self.uid, self.fecha, "Viaje", "Reunión GLCD")
        eventos = db.listar_eventos_dia(self.fecha, self.uid)
        self.assertEqual(len(eventos), 1)
        self.assertEqual(eventos[0]["titulo"], "Viaje")


class ReporteDiaSinRutaTests(GastosBase):
    def test_reporte_de_dia_sin_ruta_con_gastos(self):
        db.crear_gasto(self.uid, self.fecha, "gasolina", 30, "I-35")
        db.crear_gasto(self.uid, self.fecha, "comida", None, "recibo pendiente")
        db.crear_evento_dia(self.uid, self.fecha, "Viaje",
                            "Visita a oficinas GLCD")
        pdf = pdf_report.generar_reporte_dia(self.uid, self.fecha)
        self.assertEqual(pdf[:4], b"%PDF")
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        texto = "\n".join(p.get_textpage().get_text_range() for p in doc)
        doc.close()
        self.assertIn("GLCD TEXAS TIME MANAGEMENT", texto)
        self.assertIn("Gastos del día", texto)
        self.assertIn("gasolina", texto)
        self.assertIn("Eventos del día", texto)
        self.assertIn("Viaje", texto)

    def test_reporte_solo_gastos_con_total(self):
        db.crear_gasto(self.uid, self.fecha, "peaje", 3.75)
        db.crear_gasto(self.uid, self.fecha, "hotel", 89.99)
        pdf = pdf_report.generar_reporte_dia(self.uid, self.fecha)
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        texto = "\n".join(p.get_textpage().get_text_range() for p in doc)
        doc.close()
        self.assertIn("Total del día", texto)


if __name__ == "__main__":
    unittest.main()
