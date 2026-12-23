"""test_embarques.py — espejo de embarques GLCD, comentarios y medidor."""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (entorno SQLite temporal)

import database as db
import glcd_track

HTML_EJEMPLO = (
    'const D={"zips": {}, "rows": ['
    '{"id": "4356", "tienda": "4356", "city": "Midland", "state": "TX", '
    '"zip": "79701", "street": "301 ANDREWS", "banner": "CVS y mas TX", '
    '"grupo": 1, "prio": "1st Shipment", "est": "Entregada", "nCajas": 7, '
    '"cajasConf": true, "ent": 7, "fUlt": "2026-10-17", "exc": [], '
    '"fEnvio": "2026-10-14", "fEntrega": "2026-10-17", '
    '"upsSt": "Delivered", "inv": "147227", "adicional": null, '
    '"cajas": [{"t": "1Z999AA10123456784"}]},'
    '{"id": "7207", "tienda": "7207", "city": "Kyle", "state": "TX", '
    '"zip": "78640", "est": "Excepci\\u00f3n UPS", "nCajas": 3, '
    '"cajasConf": false, "ent": 0, "exc": ["damaged"], "inv": "14890", '
    '"cajas": []}'
    '], "cvsSrc": "cvstx"};'
    'const fd=s=>"x";'
)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "Embarques", "emb_" + uuid4().hex[:8], "Admin", "Emb2026#")
        # Aislar cada prueba: la base es compartida entre pruebas del módulo.
        with db._conexion() as con:
            con.execute("DELETE FROM comentarios_embarque")
            con.execute("DELETE FROM embarques")
        db.guardar_embarques(glcd_track.extraer_filas(HTML_EJEMPLO),
                             "2026-12-22T10:00:00")


class ExtraccionTests(Base):
    def test_extrae_con_cola_js(self):
        filas = glcd_track.extraer_filas(HTML_EJEMPLO)
        self.assertEqual(len(filas), 2)
        self.assertEqual(filas[0]["inv"], "147227")
        self.assertEqual(filas[1]["est"], "Excepción UPS")

    def test_html_sin_d_rechazado(self):
        with self.assertRaises(ValueError):
            glcd_track.extraer_filas("<html>nada</html>")


class GuardadoTests(Base):
    def test_upsert_y_desactivacion(self):
        filas = glcd_track.extraer_filas(HTML_EJEMPLO)
        r = db.guardar_embarques(filas, "2026-12-22T11:00:00")
        self.assertEqual(r["agregados"], 0)
        self.assertEqual(r["actualizados"], 2)
        # ahora solo llega una orden: la otra queda inactiva
        solo_una = [f for f in filas if f["id"] == "4356"]
        r2 = db.guardar_embarques(solo_una, "2026-12-22T12:00:00")
        self.assertEqual(r2["desactivados"], 1)
        todas = db.listar_embarques(activo=False)
        inactiva = [e for e in todas if e["orden_id"] == "7207"]
        self.assertEqual(inactiva[0]["activo"], 0)

    def test_comentarios_sobreviven_a_resincronizar(self):
        db.crear_comentario_embarque("7207", self.uid, "cajas dañadas",
                                     tipo="incidencia")
        filas = glcd_track.extraer_filas(HTML_EJEMPLO)
        db.guardar_embarques([f for f in filas if f["id"] == "4356"],
                             "2026-12-22T13:00:00")
        comentarios = db.listar_comentarios_embarque("7207")
        self.assertEqual(len(comentarios), 1)


class ComentariosTests(Base):
    def test_crear_y_listar(self):
        cid = db.crear_comentario_embarque("4356", self.uid,
                                           "todo ok", tipo="comentario")
        comentarios = db.listar_comentarios_embarque("4356")
        self.assertEqual(len(comentarios), 1)
        self.assertEqual(comentarios[0]["tipo"], "comentario")

    def test_comentario_vacio_rechazado(self):
        with self.assertRaises(ValueError):
            db.crear_comentario_embarque("4356", self.uid, "  ")

    def test_orden_desconocida_rechazada(self):
        with self.assertRaises(ValueError):
            db.crear_comentario_embarque("99999", self.uid, "hola")

    def test_resolver_incidencia(self):
        cid = db.crear_comentario_embarque("7207", self.uid, "dañado",
                                           tipo="incidencia")
        db.marcar_comentario_resuelto(cid, True)
        c = db.listar_comentarios_embarque("7207")[0]
        self.assertEqual(c["resuelta"], 1)


class MedidorTests(Base):
    def test_medidor_cuenta_excepciones_e_incidencias(self):
        db.crear_comentario_embarque("7207", self.uid, "revisar",
                                     tipo="incidencia")
        m = db.medidor_embarques()
        self.assertEqual(m["total"], 2)
        self.assertEqual(m["con_excepcion"], 1)
        self.assertEqual(m["incidencias_abiertas"], 1)
        self.assertEqual(m["por_estatus"].get("Entregada"), 1)
        afectadas = m["tiendas_afectadas"]
        self.assertTrue(any(t["tienda"] == "7207" for t in afectadas))

    def test_sincronizar_url_invalida_no_rompe(self):
        with self.assertRaises(ConnectionError):
            glcd_track.sincronizar_embarques(url="esto-no-es-una-url")


if __name__ == "__main__":
    unittest.main()
