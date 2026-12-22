"""test_nl.py — intérprete liviano de texto natural (Nivel 1).

Sin IA externa: reglas + catálogo. Verifica que las frases típicas del dueño
se conviertan en campos correctos, y que lo que no se entiende NO se invente.
"""
from __future__ import annotations

import unittest

import nl_ligero


class InterpretarGastoTests(unittest.TestCase):
    def test_gasolina_con_monto_y_descripcion(self):
        r = nl_ligero.interpretar_gasto("gasolina 30 dolares en la I-35")
        self.assertEqual(r["concepto"], "gasolina")
        self.assertEqual(r["monto"], 30.0)
        self.assertIn("i-35", r["descripcion"])

    def test_monto_con_coma_decimal(self):
        r = nl_ligero.interpretar_gasto("peaje 3,75")
        self.assertEqual(r["concepto"], "peaje")
        self.assertEqual(r["monto"], 3.75)

    def test_monto_con_miles(self):
        r = nl_ligero.interpretar_gasto("materiales 1,200")
        self.assertEqual(r["concepto"], "materiales")
        self.assertEqual(r["monto"], 1200.0)

    def test_comida_sin_moneda(self):
        r = nl_ligero.interpretar_gasto("almuerzo con el gerente 12")
        self.assertEqual(r["concepto"], "comida")
        self.assertEqual(r["monto"], 12.0)
        self.assertIn("gerente", r["descripcion"])

    def test_hotel_sin_monto(self):
        r = nl_ligero.interpretar_gasto("hotel sin recibo")
        self.assertEqual(r["concepto"], "hotel")
        self.assertIsNone(r["monto"])
        self.assertIn("sin recibo", r["descripcion"])

    def test_palabra_desconocida_va_a_otro(self):
        r = nl_ligero.interpretar_gasto("cohetes 9")
        self.assertEqual(r["concepto"], "otro")
        self.assertEqual(r["monto"], 9.0)

    def test_vacio_devuelve_none(self):
        self.assertIsNone(nl_ligero.interpretar_gasto(""))
        self.assertIsNone(nl_ligero.interpretar_gasto("   "))

    def test_miscelaneos(self):
        r = nl_ligero.interpretar_gasto("miscelaneos 4,5")
        self.assertEqual(r["concepto"], "miscelaneos")
        self.assertEqual(r["monto"], 4.5)

    def test_estacionamiento(self):
        r = nl_ligero.interpretar_gasto("parking 10 usd")
        self.assertEqual(r["concepto"], "estacionamiento")
        self.assertEqual(r["monto"], 10.0)


class InterpretarProductosTests(unittest.TestCase):
    def test_separa_lineas_con_cantidad(self):
        def buscar(texto):
            return [{"nombre": "TE TADIN", "id": 1}] if "tadin" in texto \
                else []
        lineas = nl_ligero.interpretar_productos("6 te tadin, 10 vitamin c",
                                                 buscar)
        self.assertEqual(len(lineas), 2)
        self.assertEqual(lineas[0]["cantidad"], 6)
        self.assertEqual(lineas[1]["cantidad"], 10)

    def test_sin_cantidad_queda_none(self):
        def buscar(texto):
            return []
        lineas = nl_ligero.interpretar_productos("te tadin", buscar)
        self.assertEqual(len(lineas), 1)
        self.assertIsNone(lineas[0]["cantidad"])


if __name__ == "__main__":
    unittest.main()
