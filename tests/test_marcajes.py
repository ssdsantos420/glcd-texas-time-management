import unittest
from datetime import timedelta

import database as db


class TestMarcajes(unittest.TestCase):
    def setUp(self):
        db.init_db("AdminTest2026!")
        self.uid = db.crear_usuario("Clock User", f"clock_{id(self)}",
                                    "Merchandiser", "Clock-Xk9#123")

    def test_registrar_y_estado(self):
        self.assertEqual(db.estado_actual(self.uid), "out")
        db.registrar_marcaje(self.uid, "in", 29.7, -95.4)
        self.assertEqual(db.estado_actual(self.uid), "in")
        db.registrar_marcaje(self.uid, "out", 29.8, -95.5)
        self.assertEqual(db.estado_actual(self.uid), "out")

    def test_tipo_invalido_rechazado(self):
        with self.assertRaises(ValueError):
            db.registrar_marcaje(self.uid, "break")

    def test_listar_por_fecha(self):
        db.registrar_marcaje(self.uid, "in", 29.7, -95.4)
        filas = db.listar_marcajes(db.hoy())
        self.assertTrue(any(f["usuario_id"] == self.uid for f in filas))

    def test_horas_pares_in_out(self):
        hoy = db.hoy()
        t0 = db.ahora().replace(hour=9, minute=0, second=0, microsecond=0)
        t1 = t0.replace(hour=10, minute=30)
        with db._conexion() as con:
            con.execute("INSERT INTO marcajes (usuario_id,tipo,fecha,"
                        "momento) VALUES (?,?,?,?)",
                        (self.uid, "in", hoy, t0.isoformat()))
            con.execute("INSERT INTO marcajes (usuario_id,tipo,fecha,"
                        "momento) VALUES (?,?,?,?)",
                        (self.uid, "out", hoy, t1.isoformat()))
        self.assertEqual(db.horas_trabajadas(self.uid, hoy), 90.0)

    def test_horas_con_par_abierto_usa_ahora(self):
        # La entrada se pone 30 minutos atrás (no a una hora fija del día:
        # a las 00:xx una entrada de las 08:00 quedaría en el futuro y el
        # cálculo daría negativo).
        hoy = db.hoy()
        t0 = db.ahora() - timedelta(minutes=30)
        with db._conexion() as con:
            con.execute("INSERT INTO marcajes (usuario_id,tipo,fecha,"
                        "momento) VALUES (?,?,?,?)",
                        (self.uid, "in", hoy, t0.isoformat()))
        horas = db.horas_trabajadas(self.uid, hoy)
        self.assertGreater(horas, 0.0)


class TestRutaEstructurada(unittest.TestCase):
    def setUp(self):
        db.init_db("AdminTest2026!")
        self.uid = db.crear_usuario("Ruta User", f"ruta_{id(self)}",
                                    "Merchandiser", "Ruta-Xk9#123")

    def test_asignar_y_leer_detalle(self):
        tiendas = [
            {"numero": "10", "direccion": "Walmart Cypress",
             "accion": "Reacomodar endcap", "contacto": "Maria 555-1234"},
            {"numero": "22", "direccion": "HEB Austin",
             "accion": "Auditar anaquel", "contacto": ""},
        ]
        rid = db.asignar_ruta_estructurada(self.uid, db.hoy(), tiendas,
                                           admin_id=1)
        ruta = db.obtener_ruta_del_dia(self.uid, db.hoy())
        # Compatibilidad: nombres en rutas.tiendas
        self.assertEqual(ruta["tiendas"],
                         ["Walmart Cypress", "HEB Austin"])
        # Detalle estructurado
        self.assertEqual(len(ruta["tiendas_detalle"]), 2)
        self.assertEqual(ruta["tiendas_detalle"][0]["numero"], "10")
        self.assertEqual(ruta["tiendas_detalle"][0]["accion"],
                         "Reacomodar endcap")
        self.assertEqual(ruta["tiendas_detalle"][0]["contacto"],
                         "Maria 555-1234")
        # Upsert: no crea segunda ruta
        rid2 = db.asignar_ruta_estructurada(self.uid, db.hoy(),
                                            tiendas[:1], admin_id=1)
        self.assertEqual(rid, rid2)
        ruta2 = db.obtener_ruta_del_dia(self.uid, db.hoy())
        self.assertEqual(len(ruta2["tiendas_detalle"]), 1)

    def test_filas_vacias_se_descartan(self):
        tiendas = [{"numero": "", "direccion": "", "accion": "",
                    "contacto": ""},
                   {"numero": "5", "direccion": "Kroger", "accion": "",
                    "contacto": ""}]
        db.asignar_ruta_estructurada(self.uid, db.hoy(), tiendas)
        ruta = db.obtener_ruta_del_dia(self.uid, db.hoy())
        self.assertEqual(ruta["tiendas"], ["Kroger"])
        self.assertEqual(len(ruta["tiendas_detalle"]), 1)


if __name__ == "__main__":
    unittest.main()
