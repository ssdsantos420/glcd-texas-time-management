"""test_sesion_novedades.py — sesión persistente (7.1) y novedades del día."""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (entorno SQLite temporal)

import database as db
import pdf_report


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Sesión User", "ses_" + uuid4().hex[:8], "Merchandiser",
            "Sesion2026#")
        self.fecha = db.hoy()


class SesionesTests(Base):
    def test_token_valido_devuelve_usuario(self):
        db.crear_sesion_dispositivo(self.uid, "tok123")
        us = db.sesion_valida("tok123")
        self.assertIsNotNone(us)
        self.assertEqual(us["id"], self.uid)

    def test_la_base_guarda_hash_no_el_token(self):
        db.crear_sesion_dispositivo(self.uid, "tok-super-secreto")
        sesiones = db.listar_sesiones_usuario(self.uid)
        self.assertEqual(len(sesiones), 1)
        self.assertNotIn("tok-super-secreto",
                         str(sesiones[0].get("token_hash") or ""))

    def test_sesion_vencida_no_vale(self):
        db.crear_sesion_dispositivo(self.uid, "tok-viejo", dias=-1)
        self.assertIsNone(db.sesion_valida("tok-viejo"))

    def test_sesion_revocada_no_vale(self):
        sid = db.crear_sesion_dispositivo(self.uid, "tok-revocar")
        db.revocar_sesion(sid)
        self.assertIsNone(db.sesion_valida("tok-revocar"))

    def test_usuario_inactivo_no_vale(self):
        db.crear_sesion_dispositivo(self.uid, "tok-inactivo")
        db.set_activo(self.uid, False)
        self.assertIsNone(db.sesion_valida("tok-inactivo"))

    def test_cambiar_password_revoca_todo(self):
        db.crear_sesion_dispositivo(self.uid, "tok-clave")
        db.cambiar_password(self.uid, "NuevaClave2026#")
        self.assertIsNone(db.sesion_valida("tok-clave"))

    def test_token_vacio_o_basura(self):
        self.assertIsNone(db.sesion_valida(""))
        self.assertIsNone(db.sesion_valida("no-existe"))
        with self.assertRaises(ValueError):
            db.crear_sesion_dispositivo(self.uid, "  ")


class NovedadesTests(Base):
    _contador = 0

    def setUp(self):
        super().setUp()
        # Fecha única por prueba: la base es compartida entre pruebas del
        # módulo y listar_novedades(día) vería las de otros tests.
        NovedadesTests._contador += 1
        self.fecha = f"2099-01-{NovedadesTests._contador:02d}"

    def test_crear_y_listar(self):
        nid = db.crear_novedad(self.uid, self.fecha,
                               "la 7207 quedó cerrada",
                               tipo="cambio_parada", tienda="7207")
        novs = db.listar_novedades(self.fecha)
        self.assertEqual(len(novs), 1)
        self.assertEqual(novs[0]["tipo"], "cambio_parada")
        self.assertEqual(novs[0]["tienda"], "7207")

    def test_tipo_desconocido_pasa_a_nota(self):
        db.crear_novedad(self.uid, self.fecha, "hola", tipo="raro")
        self.assertEqual(db.listar_novedades(self.fecha)[0]["tipo"], "nota")

    def test_texto_vacio_rechazado(self):
        with self.assertRaises(ValueError):
            db.crear_novedad(self.uid, self.fecha, "   ")

    def test_resolver(self):
        nid = db.crear_novedad(self.uid, self.fecha, "pendiente")
        self.assertEqual(len(db.listar_novedades(self.fecha,
                                                solo_pendientes=True)), 1)
        db.marcar_novedad(nid, True)
        self.assertEqual(len(db.listar_novedades(self.fecha,
                                                solo_pendientes=True)), 0)
        self.assertEqual(db.listar_novedades(self.fecha)[0]["resuelta"], 1)

    def test_el_reporte_incluye_la_novedad(self):
        db.crear_novedad(self.uid, self.fecha, "cambio de parada 7207",
                         tipo="cambio_parada", tienda="7207")
        pdf = pdf_report.generar_reporte_dia(self.uid, self.fecha)
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        texto = "\n".join(p.get_textpage().get_text_range() for p in doc)
        doc.close()
        self.assertIn("Cambio de parada", texto)
        self.assertIn("cambio de parada 7207", texto)


if __name__ == "__main__":
    unittest.main()
