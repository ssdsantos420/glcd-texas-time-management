"""test_creditos.py — créditos de tienda (bloque 4).

Cubre la etapa A (carga histórica desde el panel) y sirve de base para la
etapa B. Corre con SQLite; las mismas funciones se prueban contra
Postgres en tests/test_postgres.py.

Regla clave: el monto es OPCIONAL. Un recibo sin monto no puede romper ni
el listado ni el PDF (el papel no siempre lo trae).
"""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (garantiza el entorno SQLite temporal)

import database as db
import pdf_report


def _foto(mini: bool = False) -> bytes:
    """Un 'JPEG' cualquiera: para las fotos de crédito alcanza."""
    return b"\xff\xd8" + (b"x" * (50 if mini else 500)) + b"\xff\xd9"


class CreditosBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        # Un usuario nuevo por prueba: así los totales no arrastran filas
        # de las otras pruebas (los totales se piden filtrando por uid).
        self.uid = db.crear_usuario(
            "Credito User", "cred_" + uuid4().hex[:10], "Admin",
            "Creditos2026#")
        self.hoy = db.hoy()

    def _credito(self, **cambios):
        datos = {"uid": self.uid, "fecha": self.hoy,
                 "tienda": "6742 CVS", "cajas": 3}
        datos.update(cambios)
        return db.crear_credito(**datos)


class CrearCreditoTests(CreditosBase):
    def test_credito_minimo(self):
        cid = self._credito()
        self.assertIsInstance(cid, int)
        self.assertGreater(cid, 0)
        fila = db.obtener_credito(cid)
        self.assertEqual(fila["tienda"], "6742 CVS")
        self.assertEqual(fila["cajas"], 3)
        self.assertEqual(fila["estado"], "en_casa")
        self.assertEqual(fila["motivo"], "vencido")
        self.assertIsNone(fila["monto"])

    def test_monto_vacio_queda_en_none(self):
        for vacio in ("", None, "   "):
            with self.subTest(valor=vacio):
                cid = self._credito(monto=vacio, tienda=f"T{vacio!r}")
                self.assertIsNone(db.obtener_credito(cid)["monto"])

    def test_monto_con_simbolo_y_comas(self):
        cid = self._credito(monto="$1,250.50")
        self.assertEqual(db.obtener_credito(cid)["monto"], 1250.50)
        cid2 = self._credito(monto="1,50")
        self.assertEqual(db.obtener_credito(cid2)["monto"], 1.50)

    def test_monto_invalido_avisa(self):
        with self.assertRaises(ValueError):
            self._credito(monto="como cien")

    def test_cajas_mayor_que_cero(self):
        for malo in (0, -2):
            with self.subTest(cajas=malo):
                with self.assertRaises(ValueError):
                    self._credito(cajas=malo)

    def test_fecha_valida(self):
        with self.assertRaises(ValueError):
            self._credito(fecha="ayer")

    def test_motivo_y_estado_validos(self):
        with self.assertRaises(ValueError):
            self._credito(motivo="inventado")
        with self.assertRaises(ValueError):
            self._credito(estado="perdido")

    def test_tienda_obligatoria(self):
        with self.assertRaises(ValueError):
            self._credito(tienda="   ")

    def test_cambiar_estado(self):
        cid = self._credito()
        db.cambiar_estado_credito(cid, "entregado_glcd")
        self.assertEqual(db.obtener_credito(cid)["estado"],
                         "entregado_glcd")
        with self.assertRaises(ValueError):
            db.cambiar_estado_credito(cid, "otro_cosa")


class TotalesTests(CreditosBase):
    def test_suma_cajas_y_no_filas(self):
        db.crear_credito(self.uid, self.hoy, "A", 10)
        db.crear_credito(self.uid, self.hoy, "B", 5)
        db.crear_credito(self.uid, self.hoy, "C", 2, estado="acreditado")
        db.crear_credito(self.uid, self.hoy, "D", 1, monto="99.90")
        # 4 filas, 18 cajas en total; en_casa = 10+5+1 = 16.
        total = db.totales_creditos(uid=self.uid)
        self.assertEqual(total["filas"], 4)
        self.assertEqual(total["cajas_total"], 18)
        self.assertEqual(total["por_estado"]["en_casa"], 16)
        self.assertEqual(total["por_estado"]["acreditado"], 2)
        self.assertEqual(total["por_estado"]["entregado_glcd"], 0)

    def test_dinero_solo_si_hay_montos(self):
        db.crear_credito(self.uid, self.hoy, "Sin monto", 4)
        self.assertFalse(db.totales_creditos(uid=self.uid)["hay_montos"])
        db.crear_credito(self.uid, self.hoy, "Con monto", 1, monto="10.25")
        total = db.totales_creditos(uid=self.uid)
        self.assertTrue(total["hay_montos"])
        self.assertEqual(total["con_monto"], 1)
        self.assertAlmostEqual(total["monto_total"], 10.25)

    def test_filtros_por_estado_tienda_y_fecha(self):
        db.crear_credito(self.uid, "2026-01-05", "Katy", 2)
        db.crear_credito(self.uid, "2026-01-06", "Katy", 7,
                         estado="acreditado")
        db.crear_credito(self.uid, "2026-02-01", "Cypress", 3)
        self.assertEqual(len(db.listar_creditos(tienda="Katy",
                                                uid=self.uid)), 2)
        self.assertEqual(
            len(db.listar_creditos(tienda="Katy", estado="acreditado",
                                   uid=self.uid)), 1)
        self.assertEqual(
            len(db.listar_creditos(desde="2026-01-01", hasta="2026-01-31",
                                   uid=self.uid)), 2)
        total = db.totales_creditos(desde="2026-01-01", hasta="2026-01-31",
                                    uid=self.uid)
        self.assertEqual(total["cajas_total"], 9)

    def test_tiendas_para_el_filtro(self):
        db.crear_credito(self.uid, self.hoy, "Zeta", 1)
        db.crear_credito(self.uid, self.hoy, "Alfa", 1)
        tiendas = db.tiendas_de_creditos()
        self.assertIn("Alfa", tiendas)
        self.assertIn("Zeta", tiendas)
        self.assertEqual(tiendas, sorted(tiendas))


class FotosCreditoTests(CreditosBase):
    def test_varias_fotos_en_orden(self):
        cid = self._credito()
        db.crear_foto_credito(cid, _foto())
        db.crear_foto_credito(cid, _foto())
        fotos = db.listar_fotos_credito(cid)
        self.assertEqual([f["orden"] for f in fotos], [1, 2])
        self.assertEqual(db.contar_fotos_credito(cid), 2)

    def test_el_listado_no_trae_bytes(self):
        cid = self._credito()
        db.crear_foto_credito(cid, _foto())
        for foto in db.listar_fotos_credito(cid):
            self.assertEqual(set(foto), {"id", "orden", "momento"})
        for credito in db.listar_creditos():
            self.assertNotIn("imagen", credito)

    def test_leer_los_bytes(self):
        cid = self._credito()
        datos = _foto()
        foto_id = db.crear_foto_credito(cid, datos)
        leido = db.obtener_imagen_credito(foto_id)
        self.assertEqual(leido["imagen"], datos)
        self.assertEqual(leido["tipo_mime"], "image/jpeg")
        self.assertIsNone(db.obtener_imagen_credito(999999))

    def test_fotos_por_credito_agrupa(self):
        uno = self._credito()
        dos = self._credito()
        db.crear_foto_credito(uno, _foto())
        db.crear_foto_credito(uno, _foto())
        db.crear_foto_credito(dos, _foto())
        agrupado = db.fotos_por_credito([uno, dos])
        self.assertEqual(len(agrupado[uno]), 2)
        self.assertEqual(len(agrupado[dos]), 1)
        self.assertEqual(db.fotos_por_credito([]), {})

    def test_foto_vacia_rechazada(self):
        with self.assertRaises(ValueError):
            db.crear_foto_credito(self._credito(), b"")

    def test_borrar_credito_borra_sus_fotos(self):
        cid = self._credito()
        foto_id = db.crear_foto_credito(cid, _foto())
        db.eliminar_credito(cid)
        self.assertIsNone(db.obtener_credito(cid))
        self.assertIsNone(db.obtener_imagen_credito(foto_id))
        self.assertEqual(db.contar_fotos_credito(cid), 0)


class ReporteCreditosTests(CreditosBase):
    def test_pdf_sin_fotos(self):
        self._credito(monto="120.00")
        pdf = pdf_report.generar_reporte_creditos(self.hoy, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertGreater(len(pdf), 800)

    def test_pdf_con_fotos_pesa_mas(self):
        cid = self._credito()
        sin = pdf_report.generar_reporte_creditos(self.hoy, self.hoy)
        db.crear_foto_credito(cid, _foto(mini=False))
        con = pdf_report.generar_reporte_creditos(self.hoy, self.hoy)
        self.assertGreater(len(con), len(sin))

    def test_pdf_con_foto_ilegible_no_rompe(self):
        cid = self._credito()
        db.crear_foto_credito(cid, b"esto no es una foto")
        pdf = pdf_report.generar_reporte_creditos(self.hoy, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")

    def test_pdf_sin_creditos(self):
        pdf = pdf_report.generar_reporte_creditos("2020-01-01",
                                                  "2020-01-02")
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertGreater(len(pdf), 500)

    def test_pdf_con_y_sin_monto(self):
        self._credito(tienda="Con monto", monto="50.00")
        self._credito(tienda="Sin monto")
        pdf = pdf_report.generar_reporte_creditos(self.hoy, self.hoy)
        self.assertEqual(pdf[:4], b"%PDF")

    def test_csv_del_filtro(self):
        self._credito(tienda="CSV Tienda", cajas=4, monto="9.99",
                      numero_recibo="R-77")
        self._credito(tienda="CSV Sin monto", cajas=2)
        filas = db.listar_creditos(tienda="CSV Tienda")
        csv_bytes = pdf_report.creditos_a_csv(filas)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))  # BOM Excel
        texto = csv_bytes.decode("utf-8-sig")
        lineas = [l for l in texto.splitlines() if l.strip()]
        self.assertIn("Fecha", lineas[0])
        self.assertIn("Monto", lineas[0])
        self.assertEqual(len(lineas), 2)          # cabecera + 1 fila
        self.assertIn("R-77", lineas[1])
        self.assertIn("9.99", lineas[1])

    def test_csv_con_monto_vacio_no_rompe(self):
        self._credito(tienda="CSV Vacío")
        filas = db.listar_creditos(tienda="CSV Vacío")
        texto = pdf_report.creditos_a_csv(filas).decode("utf-8-sig")
        self.assertIn("CSV Vacío", texto)


if __name__ == "__main__":
    unittest.main()
