"""test_periodo.py — cálculo de rangos de fecha del reporte por período.

Cubre el error del 10/12/2026: en app.py `datetime` es la CLASE
(``from datetime import datetime, timedelta``), así que usar
``datetime.timedelta`` lanzaba AttributeError al abrir "Tu reporte y tus
tiempos".

La lógica vive en `fechas.py` (sin Streamlit) justamente para poder
probarla sin ejecutar la UI: importar `app` en una prueba arrastra la
ejecución completa de la app y rompe las pruebas de interfaz.
"""
from __future__ import annotations

import ast
import unittest
from datetime import date
from pathlib import Path

from fechas import ATAJOS, calcular_rango


class CalcularRangoTests(unittest.TestCase):
    JUEVES = date(2026, 12, 10)   # weekday() == 3
    LUNES = date(2026, 12, 7)     # weekday() == 0
    DOMINGO = date(2026, 12, 13)  # weekday() == 6

    def test_esta_semana_va_del_lunes_a_hoy(self):
        desde, hasta = calcular_rango("Esta semana", self.JUEVES)
        self.assertEqual(desde, date(2026, 12, 7))
        self.assertEqual(hasta, self.JUEVES)

    def test_esta_semana_un_lunes_devuelve_un_solo_dia(self):
        desde, hasta = calcular_rango("Esta semana", self.LUNES)
        self.assertEqual(desde, self.LUNES)
        self.assertEqual(hasta, self.LUNES)

    def test_esta_semana_un_domingo_arranca_el_lunes(self):
        desde, hasta = calcular_rango("Esta semana", self.DOMINGO)
        self.assertEqual(desde, date(2026, 12, 7))
        self.assertEqual(hasta, self.DOMINGO)

    def test_semana_pasada_es_lunes_a_domingo_completos(self):
        desde, hasta = calcular_rango("Semana pasada", self.JUEVES)
        self.assertEqual(desde, date(2026, 11, 30))
        self.assertEqual(hasta, date(2026, 12, 6))
        self.assertEqual(desde.weekday(), 0, "debe empezar un lunes")
        self.assertEqual(hasta.weekday(), 6, "debe terminar un domingo")

    def test_ultimos_siete_dias_inclusive_hoy(self):
        desde, hasta = calcular_rango("Últimos 7 días", self.JUEVES)
        self.assertEqual(hasta, self.JUEVES)
        self.assertEqual((hasta - desde).days, 6)

    def test_cualquier_atajo_desconocido_cae_en_ultimos_siete(self):
        desde, hasta = calcular_rango("lo que sea", self.JUEVES)
        self.assertEqual(hasta, self.JUEVES)
        self.assertEqual((hasta - desde).days, 6)

    def test_rango_siempre_ordenado(self):
        for atajo in ATAJOS:
            with self.subTest(atajo=atajo):
                desde, hasta = calcular_rango(atajo, self.JUEVES)
                self.assertLessEqual(desde, hasta)


class CodigoSinConfundirModuloYClaseTests(unittest.TestCase):
    """Guarda contra el bug original, leyendo app.py como AST (no import).

    `datetime` en app.py es la clase: `datetime.timedelta` y `datetime.date`
    revientan en ejecución. Se analiza el árbol, así los comentarios y los
    docstrings no dan falsos positivos.
    """

    APP = Path(__file__).resolve().parent.parent / "app.py"

    def test_app_no_usa_atributos_del_modulo_datetime(self):
        arbol = ast.parse(self.APP.read_text(encoding="utf-8"))
        culpables = []
        for nodo in ast.walk(arbol):
            if (isinstance(nodo, ast.Attribute)
                    and isinstance(nodo.value, ast.Name)
                    and nodo.value.id == "datetime"
                    and nodo.attr in {"timedelta", "date", "datetime", "time"}):
                culpables.append(f"línea {nodo.lineno}: datetime.{nodo.attr}")
        self.assertEqual(culpables, [],
                         "app.py usa atributos del módulo datetime: "
                         + "; ".join(culpables))


if __name__ == "__main__":
    unittest.main()
