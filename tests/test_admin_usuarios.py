"""test_admin_usuarios.py — selector de activación de usuarios por nombre.

Cubre el cambio pedido por el titular: el panel de administración ya no
pide un ID numérico (que causó desactivar a juan por error), sino que
elige al usuario por nombre y muestra en el botón la acción exacta que
va a ejecutarse.

Los usuarios de estas pruebas llevan el prefijo ``qa_`` para no chocar con
los que crean otras pruebas de la suite (comparten la BD temporal).
"""
from __future__ import annotations

import gc
import unittest
import warnings
from pathlib import Path

import tests  # noqa: F401  (fija MERCH_DB_PATH/MERCH_MEDIA_DIR antes de importar)

try:
    from streamlit.testing.v1 import AppTest
    APPTEST_DISPONIBLE = True
except Exception:  # pragma: no cover
    APPTEST_DISPONIBLE = False

import database as db  # noqa: E402

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")
PW_ADMIN = "AdminTest2026!"
PW_MERCH = "MerchTest2026!"


def _limpiar_conexiones() -> None:
    """Fuerza el GC antes de que Streamlit sustituya los filtros de warnings."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ResourceWarning)
        gc.collect()


@unittest.skipUnless(APPTEST_DISPONIBLE,
                     "streamlit.testing.v1.AppTest no disponible; prueba "
                     "omitida")
class SelectorEstadoUsuarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db(PW_ADMIN)
        cls.admin_id = cls._usuario("QA Admin", "qa_padm", "Admin", PW_ADMIN)
        cls.merch_id = cls._usuario("QA Juan", "qa_juan", "Merchandiser",
                                    PW_MERCH)
        cls.otro_id = cls._usuario("QA Angel", "qa_angel", "Merchandiser",
                                   PW_MERCH)

    @staticmethod
    def _usuario(nombre: str, login: str, rol: str, pw: str) -> int:
        existente = next((u for u in db.listar_usuarios()
                          if u["usuario"] == login), None)
        if existente:
            db.set_activo(existente["id"], True)
            return existente["id"]
        return db.crear_usuario(nombre, login, rol, pw)

    def _abrir_admin(self) -> "AppTest":
        """AppTest con la sesión ya autenticada como administrador."""
        _limpiar_conexiones()
        at = AppTest.from_file(APP_PATH, default_timeout=90)
        at.session_state["usuario"] = {
            "id": self.admin_id, "nombre": "QA Admin",
            "usuario": "qa_padm", "rol": "Admin",
        }
        at.run()
        self.assertEqual(at.exception, [], "La app lanzó una excepción")
        return at

    @staticmethod
    def _selectbox_usuario(at):
        return next((s for s in at.selectbox if s.label == "Usuario"), None)

    def _seleccionar(self, at, fragmento: str):
        sel = self._selectbox_usuario(at)
        self.assertIsNotNone(sel, "No existe el selector 'Usuario'")
        idx = next(i for i, o in enumerate(sel.options) if fragmento in o)
        sel.select_index(idx)
        at.run()
        return at

    # -------------------------------------------------------------- pruebas
    def test_selector_muestra_nombre_login_y_estado(self):
        at = self._abrir_admin()
        sel = self._selectbox_usuario(at)
        self.assertIsNotNone(sel, "El panel no ofrece elegir usuario por nombre")
        texto = " | ".join(sel.options)
        self.assertIn("QA Juan", texto)
        self.assertIn("qa_juan", texto)
        # El estado tiene que verse en la propia opción, sin adivinar.
        self.assertRegex(texto, r"QA Juan .* (ACTIVO|INACTIVO)")

    def test_boton_dice_la_accion_y_el_usuario(self):
        at = self._abrir_admin()
        at = self._seleccionar(at, "QA Juan")
        etiquetas = [b.label for b in at.button]
        self.assertIn("Desactivar a QA Juan", etiquetas,
                      f"Botón ambiguo. Botones: {etiquetas}")

    def test_desactivar_y_reactivar_cambia_el_estado(self):
        at = self._abrir_admin()
        at = self._seleccionar(at, "QA Juan")
        self.assertTrue(db.autenticar("qa_juan", PW_MERCH),
                        "qa_juan debería estar activo antes de la prueba")

        next(b for b in at.button
             if b.label == "Desactivar a QA Juan").click()
        at.run()
        self.assertIsNone(db.autenticar("qa_juan", PW_MERCH),
                          "El usuario sigue pudiendo entrar tras desactivarlo")
        inactivo = next(u for u in db.listar_usuarios()
                        if u["usuario"] == "qa_juan")
        self.assertEqual(inactivo["activo"], 0)

        # Vuelta atrás: ahora el botón debe ofrecer "Activar".
        at = self._abrir_admin()
        at = self._seleccionar(at, "QA Juan")
        self.assertIn("Activar a QA Juan", [b.label for b in at.button])
        next(b for b in at.button
             if b.label == "Activar a QA Juan").click()
        at.run()
        self.assertTrue(db.autenticar("qa_juan", PW_MERCH),
                        "No se reactivó al usuario")

    def test_no_deja_cambiar_el_estado_propio(self):
        at = self._abrir_admin()
        at = self._seleccionar(at, "QA Admin")
        etiquetas = [b.label for b in at.button]
        self.assertNotIn("Desactivar a QA Admin", etiquetas,
                         "Permite que un admin se desactive a sí mismo")
        avisos = " ".join(w.value for w in at.warning)
        self.assertIn("tu propia cuenta", avisos)


if __name__ == "__main__":
    unittest.main()
