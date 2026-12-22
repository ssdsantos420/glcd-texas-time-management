"""test_database.py — pruebas unitarias de database.py (unittest).

BD temporal: tests/__init__.py fija MERCH_DB_PATH/MERCH_MEDIA_DIR antes
de importar database, así que aquí nunca se toca data/merchandising.db.
Se usa UNA sola BD temporal para todo el proceso (sin borrar archivos:
OneDrive bloquea brevemente los ficheros recién creados) y cada prueba
trabaja con usuarios/fechas únicos para no interferir entre sí.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import tests  # noqa: F401  (garantiza que tests/__init__.py fije el env primero)
import database as db

db.init_db("AdminTest2026!")


class AislamientoBDTests(unittest.TestCase):
    """La suite no debe tocar la BD real del proyecto."""

    def test_usa_bd_temporal_no_la_real(self):
        real = (Path(__file__).resolve().parent.parent
                / "data" / "merchandising.db")
        self.assertNotEqual(db.DB_PATH.resolve(), real.resolve())
        self.assertIn("merch_tests_", str(db.DB_PATH))


class MinutosVisitaTests(unittest.TestCase):
    """minutos_visita: normal, pasar medianoche y formato inválido."""

    def test_normal(self):
        v = {"hora_inicio": "09:00", "hora_fin": "10:30"}
        self.assertEqual(db.minutos_visita(v), 90)

    def test_pasa_medianoche(self):
        v = {"hora_inicio": "23:30", "hora_fin": "00:45"}
        self.assertEqual(db.minutos_visita(v), 75)

    def test_formato_invalido_devuelve_cero(self):
        v = {"hora_inicio": "no-es-hora", "hora_fin": "tampoco"}
        self.assertEqual(db.minutos_visita(v), 0)

    def test_mismo_instante(self):
        v = {"hora_inicio": "09:00", "hora_fin": "09:00"}
        self.assertEqual(db.minutos_visita(v), 0)

    def test_minuto_exacto_en_medianoche(self):
        v = {"hora_inicio": "23:59", "hora_fin": "00:01"}
        self.assertEqual(db.minutos_visita(v), 2)


class AutenticarTests(unittest.TestCase):
    def test_login_correcto(self):
        db.crear_usuario("Ana Ok", "ana_ok", "Merchandiser", "Ana2026!")
        datos = db.autenticar("ana_ok", "Ana2026!")
        self.assertIsNotNone(datos)
        self.assertEqual(datos["usuario"], "ana_ok")

    def test_password_incorrecta_rechazada(self):
        db.crear_usuario("Ana Pw", "ana_pw", "Merchandiser", "Ana2026!")
        self.assertIsNone(db.autenticar("ana_pw", "mala-clave"))

    def test_usuario_desactivado_rechazado(self):
        uid = db.crear_usuario("Ana Off", "ana_off", "Merchandiser",
                               "Ana2026!")
        db.set_activo(uid, False)
        self.assertIsNone(db.autenticar("ana_off", "Ana2026!"))

    def test_usuario_reactivado_vuelve_a_entrar(self):
        uid = db.crear_usuario("Ana On", "ana_on", "Merchandiser",
                               "Ana2026!")
        db.set_activo(uid, False)
        self.assertIsNone(db.autenticar("ana_on", "Ana2026!"))
        db.set_activo(uid, True)
        self.assertIsNotNone(db.autenticar("ana_on", "Ana2026!"))

    def test_usuario_inexistente_rechazado(self):
        self.assertIsNone(db.autenticar("nadie_999", "x"))


class ActualizarFotoIncidenciaTests(unittest.TestCase):
    def _incidencia(self, usuario: str, fecha: str, iid_out: list) -> None:
        uid = db.crear_usuario(usuario, usuario, "Merchandiser",
                               "Beta2026!")
        rid = db.asignar_ruta(uid, fecha, "Tienda A", admin_id=1)
        vid = db.registrar_visita(rid, "Tienda A", "10:00", "10:20",
                                  "Regular", None, None, None)
        iid = db.crear_incidencia(vid, "Dañada", "sku-9", 1, "sin foto",
                                  None)
        iid_out.append((vid, iid))

    def test_actualizar_foto_persiste(self):
        estado = []
        self._incidencia("beta_1", "2026-06-01", estado)
        vid, iid = estado[0]
        db.actualizar_foto_incidencia(iid, "incidencias/foto_x.jpg")
        incs = db.listar_incidencias_de_visita(vid)
        self.assertEqual(len(incs), 1)
        self.assertEqual(incs[0]["foto"], "incidencias/foto_x.jpg")

    def test_actualizar_foto_sobrescribe_anterior(self):
        estado = []
        self._incidencia("beta_2", "2026-06-02", estado)
        vid, iid = estado[0]
        db.actualizar_foto_incidencia(iid, "incidencias/vieja.jpg")
        db.actualizar_foto_incidencia(iid, "incidencias/nueva.jpg")
        incs = db.listar_incidencias(fecha="2026-06-02")
        self.assertEqual(len(incs), 1)
        self.assertEqual(incs[0]["foto"], "incidencias/nueva.jpg")

    def test_no_afecta_otras_incidencias(self):
        estado = []
        self._incidencia("beta_3", "2026-06-03", estado)
        vid, iid = estado[0]
        otro = db.crear_incidencia(vid, "Movida", "sku-8", 2, "otra", None)
        db.actualizar_foto_incidencia(iid, "incidencias/solo_esta.jpg")
        fotos = {i["id"]: i["foto"]
                 for i in db.listar_incidencias_de_visita(vid)}
        self.assertEqual(fotos[iid], "incidencias/solo_esta.jpg")
        self.assertIsNone(fotos[otro])


class AsignarRutaVaciaTests(unittest.TestCase):
    _contador = 0

    def setUp(self):
        type(self)._contador += 1
        self.uid = db.crear_usuario("Gamma Tres", f"gamma_{type(self)._contador}",
                                    "Merchandiser", "Gamma2026!")

    def test_texto_vacio_no_crea_tiendas_vacias(self):
        rid = db.asignar_ruta(self.uid, "2026-06-11", "", admin_id=1)
        ruta = db.obtener_ruta_del_dia(self.uid, "2026-06-11")
        self.assertIsNotNone(ruta)
        self.assertEqual(ruta["id"], rid)
        self.assertEqual(ruta["tiendas"], [])
        self.assertNotIn("", ruta["tiendas"])

    def test_solo_espacios_comas_y_saltos_no_crea_tiendas(self):
        db.asignar_ruta(self.uid, "2026-06-12", "  \n , \n,,  ", admin_id=1)
        ruta = db.obtener_ruta_del_dia(self.uid, "2026-06-12")
        self.assertEqual(ruta["tiendas"], [])

    def test_tiendas_validas_siguen_funcionando(self):
        db.asignar_ruta(self.uid, "2026-06-13",
                        "HEB Austin, HEB Austin\nWalmart", admin_id=1)
        ruta = db.obtener_ruta_del_dia(self.uid, "2026-06-13")
        self.assertEqual(ruta["tiendas"], ["HEB Austin", "Walmart"])


class KpisAdminTests(unittest.TestCase):
    _contador = 0

    def setUp(self):
        type(self)._contador += 1
        self.fecha = f"2026-07-{type(self)._contador:02d}"
        self.uid = db.crear_usuario(f"delta_{type(self)._contador}",
                                    f"delta_{type(self)._contador}",
                                    "Merchandiser", "Delta2026!")
        self.rid = db.asignar_ruta(self.uid, self.fecha, "Tienda K",
                                   admin_id=1)
        self.vid = db.registrar_visita(self.rid, "Tienda K", "09:00",
                                       "09:30", "Regular", None, None, None)
        self.i1 = db.crear_incidencia(self.vid, "Dañada", "sku-1", 1,
                                      None, None)
        self.i2 = db.crear_incidencia(self.vid, "Movida", "sku-2", 2,
                                      None, None)
        self.i3 = db.crear_incidencia(self.vid, "Faltante", "sku-3", 3,
                                      None, None)

    def test_pendientes_cuenta_solo_resuelta_cero(self):
        db.resolver_incidencia(self.i1, True)
        k = db.kpis_admin(self.fecha)
        self.assertEqual(k["visitas"], 1)
        self.assertEqual(k["incidencias"], 3)
        self.assertEqual(k["pendientes"], 2)

    def test_reabrir_incidencia_suma_pendientes(self):
        db.resolver_incidencia(self.i2, True)
        self.assertEqual(db.kpis_admin(self.fecha)["pendientes"], 2)
        db.resolver_incidencia(self.i2, False)
        self.assertEqual(db.kpis_admin(self.fecha)["pendientes"], 3)

    def test_otras_fechas_no_contaminan_kpis(self):
        otro = db.crear_usuario("epsilon", "epsilon", "Merchandiser",
                                "Epsilon2026!")
        rid2 = db.asignar_ruta(otro, "2099-01-01", "Otra", admin_id=1)
        vid2 = db.registrar_visita(rid2, "Otra", "10:00", "10:15",
                                   "Regular", None, None, None)
        db.crear_incidencia(vid2, "Vencida", "sku-9", 1, None, None)
        k = db.kpis_admin(self.fecha)
        self.assertEqual(k["visitas"], 1)
        self.assertEqual(k["incidencias"], 3)
        self.assertEqual(k["pendientes"], 3)


if __name__ == "__main__":
    unittest.main()
