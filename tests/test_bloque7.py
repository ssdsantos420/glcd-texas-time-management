"""test_bloque7.py — expediente de tienda y reporte automático (bloque 7).

Cubre las pruebas obligatorias de la especificación:
1. Crear producto y buscar sin acentos ni mayúsculas.
2. Producto no reconocido se guarda con producto_id nulo y aparece marcado.
3. Un alias hace que la próxima vez sí se reconozca.
4. Mapear un no reconocido lo convierte en alias.
5. El reporte del día incluye todas las tiendas visitadas y las canceladas.
6. Tienda sin POD aparece con "sin POD".
7. Los totales del reporte cuadran con los POD cargados.
8. Pendientes por regla y sin duplicados.
9. Generar el reporte no modifica datos.
10. Todo esto corre en SQLite (y en Postgres: tests/test_postgres.py).

Nota: cada prueba usa un sufijo único en los nombres de producto y en los
textos que busca. El catálogo es global y las pruebas comparten la base
temporal: sin sufijo, un texto "parecido" podría coincidir con productos
de otra prueba y la búsqueda parcial quedaría (legítimamente) ambigua.
"""
from __future__ import annotations

import unittest
from uuid import uuid4

import tests  # noqa: F401  (SQLite temporal, sin OSRM)

import database as db
import expediente

FECHA = "2026-12-14"
D1 = "100 First St"
D2 = "200 Second St"
D3 = "300 Third St"
D4 = "400 Fourth St"


class B7Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.sufijo = uuid4().hex[:8]
        self.uid = db.crear_usuario(
            "B7 Merch", "b7_" + self.sufijo, "Merchandiser", "Bloque7_2026#")
        self.admin = db.crear_usuario(
            "B7 Admin", "b7a_" + self.sufijo, "Admin", "Bloque7_2026#")
        self.ruta = db.asignar_ruta_estructurada(
            self.uid, FECHA,
            [{"numero": "#100", "direccion": D1, "accion": "Auditoría",
              "contacto": ""},
             {"numero": "#200", "direccion": D2, "accion": "", "contacto": ""},
             {"numero": "#300", "direccion": D3, "accion": "", "contacto": ""},
             {"numero": "#400", "direccion": D4, "accion": "", "contacto": ""}],
            admin_id=self.admin)
        # Productos con sufijo único: el catálogo es global entre pruebas.
        self.prod_camphor = db.crear_producto(f"Camphor{self.sufijo}")
        self.prod_manz = db.crear_producto(f"Manzanilla{self.sufijo}")

    def _u(self, base: str) -> str:
        """Texto único de esta prueba (para productos y no reconocidos)."""
        return f"{base}{self.sufijo}"

    def _visita(self, tienda, ini="09:00", fin="09:30", tipo="Auditoría",
                ruta=None):
        return db.registrar_visita(ruta or self.ruta, tienda, ini, fin, tipo,
                                   None)

    def _marcaje_in(self, hora="08:00:00"):
        with db._conexion() as con:
            con.execute(
                "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,lat,lon)"
                " VALUES (?,?,?,?,?,?)",
                (self.uid, "in", FECHA, f"{FECHA}T{hora}-06:00",
                 29.76, -95.36))


class CatalogoTests(B7Base):
    def test_crear_y_buscar_sin_acentos_ni_mayusculas(self):
        # Búsqueda parcial en minúsculas: "camphor<sufijo>" encuentra el
        # nombre canónico "Camphor<sufijo>".
        hallado = db.buscar_producto(self._u("camphor"))
        self.assertIsNotNone(hallado)
        self.assertEqual(hallado["id"], self.prod_camphor)
        # Mayúsculas, acentos y espacios de más: misma cosa.
        db.crear_producto(f"Té de Cúrcuma {self.sufijo}")
        for texto in (f"TE DE CURCUMA {self.sufijo}",
                      f"té de cúrcuma {self.sufijo}",
                      f"  Te   de  Curcuma {self.sufijo} "):
            self.assertIsNotNone(db.buscar_producto(texto), texto)
        # Exacto sin importar acentos ni mayúsculas.
        self.assertEqual(db.buscar_producto(self._u("MANZANILLA"))["id"],
                         self.prod_manz)

    def test_parcial_ambiguo_no_se_adivina(self):
        db.crear_producto(f"Manzanilla {self.sufijo} roja")
        db.crear_producto(f"Manzanilla {self.sufijo} verde")
        # "manzanilla<sufijo>" es exacto de uno → ese gana.
        self.assertEqual(db.buscar_producto(self._u("manzanilla"))["id"],
                         self.prod_manz)
        # "manzanilla <sufijo>" es prefijo de dos productos: no se resuelve.
        ambiguo = f"manzanilla {self.sufijo}"
        self.assertIsNone(db.buscar_producto(ambiguo))
        self.assertGreaterEqual(len(db.buscar_productos(ambiguo)), 2)

    def test_nombre_obligatorio_y_sin_duplicados(self):
        with self.assertRaises(ValueError):
            db.crear_producto("   ")
        with self.assertRaises(ValueError):
            db.crear_producto(self._u("camphor"))   # ya existe (sin acentos)

    def test_alias_exacto_gana(self):
        pid = db.crear_producto(f"Producto Alias {self.sufijo}")
        db.agregar_alias_producto(pid, self._u("Mutton"))
        self.assertEqual(db.buscar_producto(self._u("mutton"))["id"], pid)


class ProductosVisitaTests(B7Base):
    def test_reconocido_y_no_reconocido(self):
        vid = self._visita(D1)
        ok = db.registrar_producto_visita(vid, self._u("CAMPHOR"), 3,
                                          "trabajado")
        self.assertTrue(ok["reconocido"])
        self.assertEqual(ok["producto_id"], self.prod_camphor)
        self.assertEqual(ok["nombre"], f"Camphor{self.sufijo}")
        malo = db.registrar_producto_visita(vid, self._u("Mutton"), 16,
                                            "pedido")
        self.assertFalse(malo["reconocido"])
        self.assertIsNone(malo["producto_id"])
        self.assertEqual(malo["texto_original"], self._u("Mutton"))
        lineas = db.listar_productos_visita(vid)
        self.assertEqual(len(lineas), 2)
        self.assertTrue(lineas[0]["reconocido"])
        self.assertFalse(lineas[1]["reconocido"])
        # El texto original se guarda tal cual: no se corrige solo.
        self.assertEqual(lineas[1]["nombre"], self._u("Mutton"))
        # Queda en la lista de no reconocidos para mapear en el admin.
        textos = [n["texto_original"] for n in db.productos_no_reconocidos()]
        self.assertIn(self._u("Mutton"), textos)

    def test_alias_hace_reconocer_la_proxima_vez(self):
        vid1 = self._visita(D1, "09:00", "09:30")
        vid2 = self._visita(D2, "10:00", "10:30")
        primera = db.registrar_producto_visita(vid1, self._u("Under"), 4,
                                               "pedido")
        self.assertFalse(primera["reconocido"])
        db.agregar_alias_producto(self.prod_manz, self._u("Under"))
        segunda = db.registrar_producto_visita(vid2, self._u("Under"), 4,
                                               "pedido")
        self.assertTrue(segunda["reconocido"])
        self.assertEqual(segunda["producto_id"], self.prod_manz)

    def test_mapear_no_reconocido_lo_convierte_en_alias(self):
        vid = self._visita(D1)
        texto = self._u("Mutton")
        db.registrar_producto_visita(vid, texto, 16, "pedido")
        self.assertIn(texto, [n["texto_original"]
                              for n in db.productos_no_reconocidos()])
        res = db.mapear_producto_no_reconocido(texto,
                                               producto_id=self.prod_manz)
        self.assertEqual(res["producto_id"], self.prod_manz)
        self.assertIn(texto, res["alias"])
        self.assertGreaterEqual(res["lineas"], 1)
        # Las líneas ya existen con producto real.
        linea = db.listar_productos_visita(vid)[0]
        self.assertEqual(linea["producto_id"], self.prod_manz)
        self.assertTrue(linea["reconocido"])
        # Ya no queda pendiente de mapeo...
        self.assertNotIn(texto, [n["texto_original"]
                                 for n in db.productos_no_reconocidos()])
        # ...y la próxima vez se reconoce por el alias.
        self.assertTrue(db.registrar_producto_visita(vid, texto, 2,
                                                     "pedido")["reconocido"])

    def test_mapear_como_producto_nuevo(self):
        vid = self._visita(D1)
        texto = self._u("Rareza")
        db.registrar_producto_visita(vid, texto, 1, "trabajado")
        res = db.mapear_producto_no_reconocido(texto, nuevo_nombre=texto)
        producto = db.obtener_producto(res["producto_id"])
        self.assertEqual(producto["nombre"], texto)
        self.assertIn(texto, producto["alias"])
        self.assertTrue(db.listar_productos_visita(vid)[0]["reconocido"])

    def test_validaciones_de_linea(self):
        vid = self._visita(D1)
        with self.assertRaises(ValueError):
            db.registrar_producto_visita(vid, "  ", 1, "trabajado")
        with self.assertRaises(ValueError):
            db.registrar_producto_visita(vid, self._u("camphor"), 0,
                                         "trabajado")
        with self.assertRaises(ValueError):
            db.registrar_producto_visita(vid, self._u("camphor"), 1,
                                         "inventado")
        with self.assertRaises(ValueError):
            db.registrar_producto_visita(vid, self._u("camphor"), "muchas",
                                         "trabajado")


class AcuerdosTareasPodTests(B7Base):
    def test_acuerdos(self):
        vid = self._visita(D1)
        aid = db.registrar_acuerdo_visita(vid, "programa",
                                          "Programa de temporada",
                                          producto_id=self.prod_manz,
                                          cantidad=6)
        acuerdos = db.listar_acuerdos_visita(vid)
        self.assertEqual(len(acuerdos), 1)
        self.assertEqual(acuerdos[0]["texto"], "Programa de temporada")
        self.assertEqual(acuerdos[0]["nombre_producto"],
                         f"Manzanilla{self.sufijo}")
        db.eliminar_acuerdo_visita(aid)
        self.assertEqual(db.listar_acuerdos_visita(vid), [])
        with self.assertRaises(ValueError):
            db.registrar_acuerdo_visita(vid, "inventado", "x")
        with self.assertRaises(ValueError):
            db.registrar_acuerdo_visita(vid, "prueba", "  ")

    def test_checklist_sugerido_no_duplica(self):
        vid = self._visita(D1)
        nuevas = db.crear_tareas_sugeridas(vid)
        self.assertEqual(len(nuevas), len(db.TAREAS_SUGERIDAS))
        self.assertEqual(db.crear_tareas_sugeridas(vid), [])
        tareas = db.listar_tareas_visita(vid)
        self.assertEqual(len(tareas), len(db.TAREAS_SUGERIDAS))
        db.marcar_tarea(tareas[0]["id"], True)
        self.assertTrue(db.listar_tareas_visita(vid)[0]["hecha"])
        db.eliminar_tarea(tareas[0]["id"])
        self.assertEqual(len(db.listar_tareas_visita(vid)),
                         len(db.TAREAS_SUGERIDAS) - 1)

    def test_pod_upsert_y_validaciones(self):
        vid = self._visita(D1)
        pid = db.guardar_pod(vid, "F-1", "$1,250.50", 12, FECHA,
                             "2026-12-15", 2, 3)
        pod = db.obtener_pod(vid)
        self.assertEqual(pod["id"], pid)
        self.assertEqual(pod["numero_factura"], "F-1")
        self.assertEqual(pod["monto"], 1250.5)
        self.assertEqual(pod["unidades"], 12)
        self.assertEqual(pod["paginas"], 2)
        self.assertEqual(pod["paginas_factura"], 3)
        # Reemplaza, no duplica.
        db.guardar_pod(vid, "F-2", "10", 1)
        self.assertEqual(db.obtener_pod(vid)["numero_factura"], "F-2")
        with db._conexion() as con:
            n = con.execute("SELECT COUNT(*) AS n FROM pods WHERE visita_id=?",
                            (vid,)).fetchone()["n"]
        self.assertEqual(n, 1)
        with self.assertRaises(ValueError):
            db.guardar_pod(vid, fecha_factura="ayer")
        with self.assertRaises(ValueError):
            db.guardar_pod(vid, unidades="-1")
        # Todo vacío borra los datos.
        self.assertEqual(db.guardar_pod(vid), 0)
        self.assertIsNone(db.obtener_pod(vid))

    def test_incidencias_categoria(self):
        vid = self._visita(D1)
        iid = db.crear_incidencia(vid, "Otra", "SKU-9", 1, "powerwing",
                                  categoria="powerwing_ocupado")
        inc = db.listar_incidencias_de_visita(vid)[0]
        self.assertEqual(inc["categoria"], "powerwing_ocupado")
        db.actualizar_categoria_incidencia(iid, "gerente_no_disponible")
        self.assertEqual(
            db.listar_incidencias_de_visita(vid)[0]["categoria"],
            "gerente_no_disponible")
        # Sin categoría explícita queda "otro" (compatible con lo viejo).
        db.crear_incidencia(vid, "Dañada", "SKU-10", 1)
        self.assertEqual(db.listar_incidencias_de_visita(vid)[-1]["categoria"],
                         "otro")
        with self.assertRaises(ValueError):
            db.crear_incidencia(vid, "Otra", "SKU", 1, categoria="raro")
        with self.assertRaises(ValueError):
            db.actualizar_categoria_incidencia(iid, "raro")

    def test_solo_venta(self):
        vid = self._visita(D1)
        db.marcar_solo_venta(vid, True)
        self.assertTrue(db.obtener_visita(vid)["solo_venta"])
        db.marcar_solo_venta(vid, False)
        self.assertFalse(db.obtener_visita(vid)["solo_venta"])


class ReporteDiaTests(B7Base):
    """Un día completo: 3 visitas (1 con POD, 1 solo venta, 1 cancelada)
    y 1 tienda sin visita."""

    def _armar_dia(self):
        v1 = self._visita(D1, "09:50", "10:10")
        v2 = self._visita(D2, "10:33", "11:00")
        v3 = self._visita(D3, "12:00", "12:10", tipo="Cancelada")
        db.guardar_pod(v1, "F-123", "1250.50", 12, FECHA, "2026-12-15",
                       2, 3)
        db.guardar_pod(v2, "F-124", "300.25", 5)
        db.marcar_solo_venta(v2, True)
        db.registrar_producto_visita(v1, self._u("camphor"), 3, "trabajado")
        db.registrar_producto_visita(v1, self._u("Manzanilla"), 16, "pedido")
        db.registrar_producto_visita(v1, self._u("Mutton"), 16, "pedido")
        db.registrar_producto_visita(v2, self._u("manzanilla"), 4, "credito")
        db.registrar_producto_visita(v2, self._u("Manzanilla"), 6,
                                     "planograma")
        db.registrar_acuerdo_visita(v1, "programa", "Programa de temporada")
        db.registrar_acuerdo_visita(v2, "prueba", "Prueba de té")
        db.crear_tareas_sugeridas(v1)
        db.marcar_tarea(db.listar_tareas_visita(v1)[0]["id"], True)
        db.crear_incidencia(v1, "Otra", "SKU-1", 1, "powerwing",
                            categoria="powerwing_ocupado")
        db.crear_incidencia(v2, "Otra", "SKU-2", 1, "sin gerente",
                            categoria="gerente_no_disponible")
        db.crear_incidencia(v3, "Otra", "SKU-3", 1, "cerrada",
                            categoria="tienda_cancelada")
        db.crear_credito(self.uid, FECHA, D1, 12, motivo="vencido",
                         numero_recibo="R-1", monto="245.00",
                         estado="en_casa")
        self._marcaje_in()
        return v1, v2, v3

    def test_reporte_incluye_visitadas_y_canceladas(self):
        self._armar_dia()
        texto = expediente.generar_reporte_dia(self.uid, FECHA)
        for tienda in (D1, D2, D3, D4):
            self.assertIn(tienda, texto)
        # La cancelada se nombra explícitamente, no se omite.
        self.assertIn(f"── #300 {D3}", texto)
        self.assertIn("Tienda CANCELADA", texto)
        self.assertIn(f"· #300 {D3} — CANCELADA", texto)
        # La tienda sin visita también aparece.
        self.assertIn(f"── #400 {D4} ──", texto)
        self.assertIn("Sin visita registrada", texto)
        # Visitadas: 2 de 4 (v1 y v2; v3 cancelada y v4 sin visita).
        self.assertIn("Visitadas: 2 de 4", texto)
        self.assertIn("Canceladas: 1", texto)
        self.assertIn("Sin visita: 1", texto)

    def test_tienda_sin_pod_aparece_como_sin_pod(self):
        self._armar_dia()
        texto = expediente.generar_reporte_dia(self.uid, FECHA)
        self.assertIn(f"· #100 {D1} — Factura F-123", texto)
        self.assertIn(f"· #200 {D2} — Factura F-124", texto)
        # Una tienda visitada sin POD y sin "solo venta" dice "sin POD".
        self._visita(D4, "14:00", "14:20")
        texto = expediente.generar_reporte_dia(self.uid, FECHA)
        self.assertIn(f"· #400 {D4} — sin POD", texto)
        self.assertIn("confirmar si hubo entrega", texto)

    def test_totales_cuadran_con_los_pod(self):
        self._armar_dia()
        texto = expediente.generar_reporte_dia(self.uid, FECHA)
        self.assertIn("Total POD: $1,550.75 · 17 unidades", texto)
        self.assertIn("2 de 2 tiendas visitadas con POD", texto)

    def test_no_reconocido_marcado_en_el_reporte(self):
        self._armar_dia()
        texto = expediente.generar_reporte_dia(self.uid, FECHA)
        desconocido = self._u("Mutton")
        self.assertIn("Producto no reconocido", texto)
        self.assertIn(f'"{desconocido}" (16)', texto)
        self.assertIn(f"{desconocido} — 16", texto)
        # El texto original no se reemplazó por una corrección silenciosa.
        self.assertIn(f'"{desconocido}"', texto)

    def test_pendientes_por_regla_y_sin_duplicados(self):
        self._armar_dia()
        pendientes = expediente.pendientes_del_dia(self.uid, FECHA)
        texto = "\n".join(pendientes)
        self.assertIn("falta página del POD (2/3)", texto)
        self.assertIn("powerwing ocupado - reportar al Sr. Luis", texto)
        self.assertIn("gerente no disponible - revisita", texto)
        self.assertIn("Jornada abierta", texto)
        self.assertIn("llevar crédito en la próxima visita", texto)
        self.assertIn(f'Producto no reconocido: "{self._u("Mutton")}"', texto)
        self.assertIn("sin visita registrada", texto)
        # Sin duplicados y estable entre llamadas.
        self.assertEqual(len(pendientes), len(set(pendientes)))
        self.assertEqual(pendientes,
                         expediente.pendientes_del_dia(self.uid, FECHA))
        # "Solo venta" no genera "sin POD"; la cancelada tampoco.
        for pendiente in pendientes:
            if "sin POD" in pendiente:
                self.assertNotIn(D2, pendiente)
                self.assertNotIn(D3, pendiente)

    def test_pendientes_no_duplican_por_varias_incidencias(self):
        v1 = self._visita(D1, "09:00", "09:30")
        db.crear_incidencia(v1, "Otra", "SKU-1", 1, "uno",
                            categoria="powerwing_ocupado")
        db.crear_incidencia(v1, "Otra", "SKU-2", 1, "dos",
                            categoria="powerwing_ocupado")
        self._marcaje_in()
        pendientes = expediente.pendientes_del_dia(self.uid, FECHA)
        powerwing = [p for p in pendientes if "powerwing" in p]
        self.assertEqual(len(powerwing), 1)

    def test_generar_reporte_no_modifica_datos(self):
        self._armar_dia()
        con = db._conexion()
        try:
            def conteos():
                return {
                    t: con.execute(f"SELECT COUNT(*) AS n FROM {t}")
                    .fetchone()["n"]
                    for t in ("visitas", "productos", "visita_productos",
                              "visita_acuerdos", "visita_tareas", "pods",
                              "incidencias", "creditos", "marcajes",
                              "recibos_visita")
                }

            antes = conteos()
            primero = expediente.generar_reporte_dia(self.uid, FECHA)
            segundo = expediente.generar_reporte_dia(self.uid, FECHA)
            despues = conteos()
        finally:
            con.close()
        self.assertEqual(primero, segundo)
        self.assertEqual(antes, despues)

    def test_reporte_dia_sin_datos_no_rompe(self):
        otro = db.crear_usuario("Sin datos", "b7v_" + self.sufijo,
                                "Merchandiser", "Bloque7_2026#")
        texto = expediente.generar_reporte_dia(otro, FECHA)
        self.assertIn("Reporte del día", texto)
        self.assertIn("sin ruta asignada", texto)
        self.assertIn("Sin visitas registradas", texto)
        self.assertIn("Sin pendientes", texto)


if __name__ == "__main__":
    unittest.main()
