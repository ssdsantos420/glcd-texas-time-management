"""test_estilos.py — el CSS de la app debe estar dentro de etiquetas <style>.

El 10/12/2026 el rediseño reemplazó el contenido de CSS_MOVIL y CSS_OSCURO
y perdió los envoltorios <style>: Streamlit imprimió el CSS como texto
visible en pantalla. Estas pruebas leen app.py como texto (no lo importan,
para no ejecutar la UI) y verifican el contrato de esos bloques.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app.py"
FUENTE = APP.read_text(encoding="utf-8")


def bloque(nombre: str) -> str:
    m = re.search(nombre + r' = """(.*?)"""', FUENTE, re.S)
    if m is None:
        raise AssertionError(f"No existe el bloque {nombre} en app.py")
    return m.group(1)


class EstilosTests(unittest.TestCase):
    def test_los_dos_bloques_llevan_etiquetas_style(self):
        for nombre in ("CSS_MOVIL", "CSS_OSCURO"):
            with self.subTest(bloque=nombre):
                css = bloque(nombre)
                self.assertIn("<style>", css,
                              f"{nombre} sin <style>: Streamlit lo imprime "
                              f"como texto en pantalla")
                self.assertIn("</style>", css, f"{nombre} sin </style>")

    def test_etiquetas_bien_ubicadas(self):
        for nombre in ("CSS_MOVIL", "CSS_OSCURO"):
            with self.subTest(bloque=nombre):
                css = bloque(nombre).strip()
                self.assertTrue(css.startswith("<style>"),
                                f"{nombre} debe abrir con <style>")
                self.assertTrue(css.endswith("</style>"),
                                f"{nombre} debe cerrar con </style>")

    def test_llaves_balanceadas(self):
        for nombre in ("CSS_MOVIL", "CSS_OSCURO"):
            with self.subTest(bloque=nombre):
                css = bloque(nombre)
                self.assertEqual(css.count("{"), css.count("}"),
                                 f"{nombre} tiene llaves desbalanceadas")

    def test_tokens_de_identidad_presentes(self):
        css = bloque("CSS_MOVIL")
        for token in ("--mt-fondo", "--mt-navy", "--mt-cobre", "--mt-texto",
                      "--mt-borde", "--mt-radio"):
            with self.subTest(token=token):
                self.assertIn(token, css, f"Falta el token {token}")

    def test_el_tema_oscuro_redefine_los_tokens(self):
        oscuro = bloque("CSS_OSCURO")
        self.assertIn(":root", oscuro,
                      "El tema oscuro no redefine los tokens en :root")
        self.assertIn("--mt-fondo", oscuro)

    def test_no_hay_marcadores_de_plantilla_sin_resolver(self):
        # Ojo: no buscar la palabra "TODO" — en un comentario en español
        # ("color sobre TODO span") es texto legítimo, no un marcador.
        for nombre in ("CSS_MOVIL", "CSS_OSCURO"):
            with self.subTest(bloque=nombre):
                css = bloque(nombre)
                for resto in ("{{", "}}", "__PLACEHOLDER__", "__CSS__"):
                    self.assertNotIn(resto, css,
                                     f"{nombre} conserva '{resto}'")


if __name__ == "__main__":
    unittest.main()
