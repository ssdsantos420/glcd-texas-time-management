"""test_recibos.py — comprobante de entrega guardado DENTRO de la base.

Cubre el bloque 2: compresión a 1000 px, guardado/recuperación de bytes,
varios comprobantes en orden, listados sin bytes, PDF con y sin
comprobante y la tabla que se limpia al borrar la visita.

Corre con SQLite (tests/__init__.py fuerza ese motor). Las mismas
funciones se prueban contra Postgres en tests/test_postgres.py.
"""
from __future__ import annotations

import io
import unittest
from uuid import uuid4

import tests  # noqa: F401  (garantiza el entorno SQLite temporal)
from PIL import Image

import database as db
import imagenes
import pdf_report


def _jpeg_ruidoso(ancho: int = 1200, alto: int = 800) -> bytes:
    """JPEG con ruido (no comprime casi nada): sirve para medir tamaños."""
    img = Image.effect_noise((ancho, alto), 90).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    return buf.getvalue()


class ReciboBase(unittest.TestCase):
    """Un usuario, una ruta y una visita para toda la clase."""

    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")
        cls.uid = db.crear_usuario("Recibos User", "rec_" + uuid4().hex[:8],
                                   "Merchandiser", "Recibos2026#")
        cls.hoy = db.hoy()
        cls.ruta = db.asignar_ruta_estructurada(
            cls.uid, cls.hoy,
            [{"numero": "#9421", "direccion": "7 Elm St",
              "accion": "entregar", "contacto": ""}], admin_id=cls.uid)

    def _visita(self, tienda="7 Elm St") -> int:
        # permitir_repetida: estas pruebas crean una visita nueva por caso
        # aunque tengan los mismos datos (la idempotencia es del bloque 5).
        return db.registrar_visita(self.ruta, tienda, "08:00", "09:00",
                                   "Regular", None, 29.7, -95.3,
                                   permitir_repetida=True)


class CompresionReciboTests(unittest.TestCase):
    def test_ancho_maximo_1000_px(self):
        grande = _jpeg_ruidoso(3000, 2000)
        comprimido = imagenes.comprimir_recibo(grande)
        with Image.open(io.BytesIO(comprimido)) as img:
            self.assertEqual(img.width, 1000)
            self.assertEqual(img.height, 667)   # respeta la proporción
            self.assertEqual(img.format, "JPEG")

    def test_imagen_chica_no_se_agranda(self):
        chica = _jpeg_ruidoso(640, 480)
        comprimido = imagenes.comprimir_recibo(chica)
        with Image.open(io.BytesIO(comprimido)) as img:
            self.assertEqual(img.width, 640)

    def test_comprimir_pesa_menos_que_el_original(self):
        original = _jpeg_ruidoso(3000, 2000)
        comprimido = imagenes.comprimir_recibo(original)
        self.assertLess(len(comprimido), len(original))
        self.assertEqual(comprimido[:2], b"\xff\xd8")   # magic de JPEG


class GuardarReciboTests(ReciboBase):
    def test_guardar_y_recuperar_los_mismos_bytes(self):
        visita = self._visita()
        datos = imagenes.comprimir_recibo(_jpeg_ruidoso(1600, 1200))
        recibo_id = db.crear_recibo(visita, datos)
        self.assertIsInstance(recibo_id, int)
        self.assertGreater(recibo_id, 0)
        guardado = db.obtener_imagen_recibo(recibo_id)
        self.assertIsNotNone(guardado)
        self.assertEqual(bytes(guardado["imagen"]), datos)
        self.assertEqual(guardado["tipo_mime"], "image/jpeg")

    def test_dos_comprobantes_quedan_en_orden(self):
        visita = self._visita()
        for _ in range(2):
            db.crear_recibo(visita, imagenes.comprimir_recibo(
                _jpeg_ruidoso(900, 700)))
        recibos = db.listar_recibos(visita)
        self.assertEqual([r["orden"] for r in recibos], [1, 2])
        self.assertEqual(db.contar_recibos(visita), 2)

    def test_el_listado_no_trae_los_bytes(self):
        visita = self._visita()
        db.crear_recibo(visita, imagenes.comprimir_recibo(
            _jpeg_ruidoso(800, 600)))
        for recibo in db.listar_recibos(visita):
            self.assertEqual(set(recibo), {"id", "orden", "momento"})
            self.assertNotIn("imagen", recibo)

    def test_recibos_por_visita_agrupa(self):
        visita = self._visita()
        otra = self._visita("8 Oak Rd")
        db.crear_recibo(visita, b"x" * 10)
        db.crear_recibo(visita, b"y" * 10)
        agrupado = db.recibos_por_visita([visita, otra])
        self.assertEqual(len(agrupado[visita]), 2)
        self.assertNotIn(otra, agrupado)
        self.assertEqual(db.recibos_por_visita([]), {})

    def test_eliminar_recibo(self):
        visita = self._visita()
        recibo = db.crear_recibo(visita, b"z" * 10)
        db.eliminar_recibo(recibo)
        self.assertIsNone(db.obtener_imagen_recibo(recibo))
        self.assertEqual(db.contar_recibos(visita), 0)

    def test_recibo_vacio_rechazado(self):
        with self.assertRaises(ValueError):
            db.crear_recibo(self._visita(), b"")

    def test_borrar_la_visita_borra_sus_comprobantes(self):
        visita = self._visita()
        recibo = db.crear_recibo(visita, b"w" * 10)
        with db._conexion() as con:
            con.execute("DELETE FROM visitas WHERE id=?", (visita,))
        self.assertIsNone(db.obtener_imagen_recibo(recibo))


class ReporteConReciboTests(ReciboBase):
    def test_visita_sin_comprobante_no_rompe_el_reporte(self):
        self._visita()
        pdf = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertGreater(len(pdf), 800)

    def test_pdf_con_comprobante_pesa_mas(self):
        visita = self._visita()
        sin = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        db.crear_recibo(visita, imagenes.comprimir_recibo(
            _jpeg_ruidoso(1200, 900)))
        con = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertGreater(len(con), len(sin) + 2000,
                           "la foto del comprobante no llegó al PDF")

    def test_comprobante_ilegible_no_rompe_el_pdf(self):
        visita = self._visita()
        db.crear_recibo(visita, b"esto no es una imagen")
        pdf = pdf_report.generar_reporte_dia(self.uid, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertGreater(len(pdf), 800)

    def test_reporte_de_periodo_con_comprobantes(self):
        visita = self._visita()
        db.crear_recibo(visita, imagenes.comprimir_recibo(
            _jpeg_ruidoso(1000, 800)))
        sin = pdf_report.generar_reporte_periodo(self.uid, self.hoy, self.hoy)
        self.assertGreater(len(sin), 800)
        self.assertEqual(sin[:4], b"%PDF")


if __name__ == "__main__":
    unittest.main()
