"""test_correcciones_hora.py — corrección de clock in/out con aprobación."""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (entorno SQLite temporal)

import database as db
import pdf_report


class CorreccionesBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Correcciones", "corr_" + uuid4().hex[:8], "Merchandiser",
            "Corr2026#")
        self.admin = db.crear_usuario(
            "Admin Correcciones", "admc_" + uuid4().hex[:8], "Admin",
            "AdmCorr2026#")
        self.fecha = db.hoy()

    def salida(self):
        return db.ultimo_marcaje(self.uid, self.fecha)


class SolicitudTests(CorreccionesBase):
    def test_crear_pendiente(self):
        sid = db.crear_solicitud_hora(self.uid, self.fecha, "out", "17:30",
                                      "me olvidé")
        sols = db.listar_solicitudes_hora(estado="pendiente",
                                          uid=self.uid)
        self.assertEqual(len(sols), 1)
        self.assertEqual(sols[0]["hora_nueva"], "17:30")

    def test_hora_invalida_rechazada(self):
        with self.assertRaises(ValueError):
            db.crear_solicitud_hora(self.uid, self.fecha, "out", "25:00")
        with self.assertRaises(ValueError):
            db.crear_solicitud_hora(self.uid, self.fecha, "out", "5pm")

    def test_duplicado_pendiente_rechazado(self):
        db.crear_solicitud_hora(self.uid, self.fecha, "out", "17:30")
        with self.assertRaises(ValueError):
            db.crear_solicitud_hora(self.uid, self.fecha, "out", "18:00")

    def test_aprobar_sin_marcaje_lo_crea(self):
        sid = db.crear_solicitud_hora(self.uid, self.fecha, "out", "17:45")
        db.decidir_solicitud_hora(sid, True, self.admin)
        salida = self.salida()
        self.assertIsNotNone(salida)
        self.assertIn("T17:45:00", salida["momento"])
        # con zona horaria (regresión: naive rompía el PDF al restar horas)
        self.assertGreater(len(salida["momento"]), 19)
        sol = db.listar_solicitudes_hora(uid=self.uid)[0]
        self.assertEqual(sol["estado"], "aprobada")
        self.assertEqual(sol["admin_id"], self.admin)

    def test_reporte_no_rompe_con_hora_corregida(self):
        # El bug reportado: aprobar una salida y generar el PDF del día.
        db.registrar_marcaje(self.uid, "in")
        sid = db.crear_solicitud_hora(self.uid, self.fecha, "out", "17:45")
        db.decidir_solicitud_hora(sid, True, self.admin)
        pdf = pdf_report.generar_reporte_dia(self.uid, self.fecha)
        self.assertEqual(pdf[:4], b"%PDF")

    def test_aprobar_con_marcaje_lo_corrige(self):
        db.registrar_marcaje(self.uid, "out")
        sid = db.crear_solicitud_hora(self.uid, self.fecha, "out", "16:20")
        db.decidir_solicitud_hora(sid, True, self.admin)
        salida = self.salida()
        self.assertIn("T16:20:00", salida["momento"])

    def test_rechazar_no_toca_el_marcaje(self):
        db.registrar_marcaje(self.uid, "out")
        sid = db.crear_solicitud_hora(self.uid, self.fecha, "out", "14:00")
        db.decidir_solicitud_hora(sid, False, self.admin)
        sol = db.listar_solicitudes_hora(uid=self.uid)[0]
        self.assertEqual(sol["estado"], "rechazada")
        self.assertNotIn("T14:00:00", self.salida()["momento"])

    def test_decidir_dos_veces_rechazado(self):
        sid = db.crear_solicitud_hora(self.uid, self.fecha, "out", "15:00")
        db.decidir_solicitud_hora(sid, True, self.admin)
        with self.assertRaises(ValueError):
            db.decidir_solicitud_hora(sid, False, self.admin)


if __name__ == "__main__":
    unittest.main()
