"""test_ui_smoke.py — prueba de humo de la UI con streamlit.testing.v1.

Si streamlit.testing.v1.AppTest no está disponible en el entorno, la
prueba se omite (skip) y queda documentado en este docstring.
"""
from __future__ import annotations

import gc
import unittest
import warnings
from pathlib import Path

import tests  # noqa: F401  (garantiza que tests/__init__.py fije el env primero)

try:
    from streamlit.testing.v1 import AppTest
    APPTEST_DISPONIBLE = True
except Exception:  # pragma: no cover
    APPTEST_DISPONIBLE = False

import database as db  # noqa: E402

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


@unittest.skipUnless(APPTEST_DISPONIBLE,
                     "streamlit.testing.v1.AppTest no disponible en este "
                     "entorno; prueba de humo de UI omitida")
class UiSmokeTests(unittest.TestCase):
    def test_app_arranca_sin_excepcion(self):
        db.init_db("AdminTest2026!")
        # Cierra las conexiones sqlite pendientes ANTES de que Streamlit
        # sustituya los filtros de warnings dentro de at.run(). database.py
        # abre con "with" (sin close) y Python las cierra en el GC con un
        # ResourceWarning conocido: se silencia solo aquí.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            gc.collect()
        at = AppTest.from_file(APP_PATH, default_timeout=60)
        at.run()
        self.assertEqual(at.exception, [], "La app lanzó una excepción")
        self.assertTrue(any("GLCD TEXAS TIME MANAGEMENT" in t.value for t in at.title),
                        "No se renderizó el título de la app")


if __name__ == "__main__":
    unittest.main()
