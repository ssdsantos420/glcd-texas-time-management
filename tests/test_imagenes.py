"""test_imagenes.py — pruebas de imagenes.ruta_absoluta (path traversal).

Media temporal: tests/__init__.py fija MERCH_MEDIA_DIR antes de importar
imagenes; nunca se usa la carpeta media/ real del proyecto.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (garantiza que tests/__init__.py fije el env primero)
import imagenes


class RutaAbsolutaTests(unittest.TestCase):
    def setUp(self):
        self.base = imagenes.MEDIA_DIR.resolve()

    # --- casos válidos -------------------------------------------------
    def test_ruta_valida_dentro_de_media(self):
        p = imagenes.ruta_absoluta("incidencias/foto.jpg")
        self.assertEqual(p, self.base / "incidencias" / "foto.jpg")

    def test_traversal_interno_que_no_sale_permitido(self):
        p = imagenes.ruta_absoluta("incidencias/../fotos/x.jpg")
        self.assertEqual(p, self.base / "fotos" / "x.jpg")

    # --- casos bloqueados ----------------------------------------------
    def test_cadena_vacia_bloqueada(self):
        self.assertIsNone(imagenes.ruta_absoluta(""))

    def test_punto_punto_barra(self):
        self.assertIsNone(imagenes.ruta_absoluta("../database.py"))

    def test_punto_punto_backslash(self):
        self.assertIsNone(imagenes.ruta_absoluta("..\\..\\database.py"))

    def test_solo_punto_punto_punto_punto(self):
        self.assertIsNone(imagenes.ruta_absoluta("..\\.."))

    def test_traversal_mixto_con_barra(self):
        self.assertIsNone(imagenes.ruta_absoluta("sub/../../secreto.txt"))

    def test_ruta_absoluta_externa_bloqueada(self):
        externa = os.environ.get("SystemRoot", r"C:\Windows")
        self.assertTrue(Path(externa).is_absolute())
        self.assertIsNone(imagenes.ruta_absoluta(externa))

    def test_otra_ruta_absoluta_externa_bloqueada(self):
        # gettempdir() es ANCESTRO de MEDIA_DIR, no hijo: debe bloquearse.
        externa = str(Path(tempfile.gettempdir()).resolve())
        self.assertIsNone(imagenes.ruta_absoluta(externa))


if __name__ == "__main__":
    unittest.main()
