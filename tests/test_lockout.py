import unittest

import database as db


class TestLockout(unittest.TestCase):
    def setUp(self):
        db.init_db("AdminTest2026!")
        self.usuario = f"lock_{id(self)}"
        db.crear_usuario("Lock User", self.usuario, "Merchandiser",
                         "Lock-Xk9#123")

    def test_bloqueo_tras_intentos_fallidos(self):
        for _ in range(db.MAX_INTENTOS_FALLIDOS):
            self.assertIsNone(db.autenticar(self.usuario, "mala"))
        # Bloqueado: ni siquiera la contraseña correcta entra
        self.assertIsNone(db.autenticar(self.usuario, "Lock-Xk9#123"))
        self.assertIsNotNone(db.estado_bloqueo(self.usuario))

    def test_exito_resetea_contador(self):
        for _ in range(3):
            db.autenticar(self.usuario, "mala")
        self.assertIsNotNone(db.autenticar(self.usuario, "Lock-Xk9#123"))
        self.assertIsNone(db.estado_bloqueo(self.usuario))

    def test_bloqueo_inexistente_sin_estado(self):
        self.assertIsNone(db.estado_bloqueo("no_existe_nadie"))

    def test_politica_contrasenas(self):
        with self.assertRaises(ValueError):
            db.crear_usuario("X", "corta", "Merchandiser", "corta")
        with self.assertRaises(ValueError):
            db.crear_usuario("X", "defecto", "Merchandiser", "Juan2026!")


if __name__ == "__main__":
    unittest.main()
