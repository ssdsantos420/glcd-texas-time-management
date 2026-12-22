"""test_notas.py — notas rápidas: capturar ahora, clasificar después."""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (entorno SQLite temporal)

import database as db
import pdf_report


class NotasBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Notas User", "notas_" + uuid4().hex[:8], "Merchandiser",
            "Notas2026#")
        self.fecha = db.hoy()


class NotasRapidasTests(NotasBase):
    def test_crear_y_listar(self):
        nid = db.crear_nota_rapida(self.uid, "el lunes gasoliné 40")
        notas = db.listar_notas_rapidas("pendiente", self.uid)
        self.assertEqual(len(notas), 1)
        self.assertEqual(notas[0]["id"], nid)
        self.assertEqual(notas[0]["estado"], "pendiente")

    def test_vacia_rechazada(self):
        with self.assertRaises(ValueError):
            db.crear_nota_rapida(self.uid, "   ")

    def test_estados(self):
        nid = db.crear_nota_rapida(self.uid, "compra cajas")
        db.cambiar_estado_nota(nid, "convertida")
        self.assertEqual(
            db.listar_notas_rapidas("pendiente", self.uid), [])
        self.assertEqual(
            len(db.listar_notas_rapidas("convertida", self.uid)), 1)
        with self.assertRaises(ValueError):
            db.cambiar_estado_nota(nid, "volando")

    def test_conteo_por_dia(self):
        db.crear_nota_rapida(self.uid, "algo de hoy")
        self.assertEqual(db.contar_notas_pendientes(self.fecha, self.uid), 1)
        self.assertEqual(db.contar_notas_pendientes("1999-01-01",
                                                    self.uid), 0)

    def test_aislamiento_entre_usuarios(self):
        otro = db.crear_usuario("Otro", "otro_" + uuid4().hex[:8],
                                "Merchandiser", "Otro2026#")
        db.crear_nota_rapida(otro, "nota del otro")
        self.assertEqual(db.listar_notas_rapidas("pendiente", self.uid), [])


class ReporteAvisaPendientesTests(NotasBase):
    def test_reporte_avisa_notas_sin_clasificar(self):
        db.crear_nota_rapida(self.uid, "revisar display tienda 3")
        pdf = pdf_report.generar_reporte_dia(self.uid, self.fecha)
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        texto = "\n".join(p.get_textpage().get_text_range() for p in doc)
        doc.close()
        self.assertIn("sin clasificar", texto)


if __name__ == "__main__":
    unittest.main()
