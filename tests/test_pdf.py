"""test_pdf.py — reportes PDF rediseñados (bloque 6).

Lo que se comprueba acá:
- Una visita se dibuja UNA sola vez (tarjeta con encabezado, notas, estado y
  fotos), en el reporte del día y en el del período.
- Los acentos se dibujan de verdad (Helvetica los admite; no el guion largo).
- El pie de página está en todas las páginas y dice "Página X de Y".
- Las fotos nunca quedan solas en una página sin su tienda.
- Los tres reportes se abren con un lector PDF real (pypdfium2).

Para leer el texto del PDF se usa pypdfium2 (es lo que se instaló en el
venv para ver las páginas renderizadas).
"""
from __future__ import annotations

import io
import unittest
from uuid import uuid4

import tests  # noqa: F401  (fuerza SQLite temporal y MERCH_SIN_OSRM)

import database as db
import pdf_report

FECHA = "2026-12-14"
TIENDA_1 = "Calle Falsa 123, Spring, TX 77379"
TIENDA_2 = "Av. Siempre Viva 742, Katy, TX 77450"
TITULO_1 = "#8385 Calle Falsa 123, Spring, TX 77379"


def _jpeg(tam=(300, 400)):
    from PIL import Image

    img = Image.new("RGB", tam, (250, 248, 240))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=60)
    return buf.getvalue()


def _paginas(pdf_bytes: bytes) -> list[str]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        textos = []
        for page in doc:
            textos.append(page.get_textpage().get_text_range())
        return textos
    finally:
        doc.close()


def _texto(pdf_bytes: bytes) -> str:
    return "\n".join(_paginas(pdf_bytes))


class PdfBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db("AdminTest2026!")

    def setUp(self):
        self.uid = db.crear_usuario(
            "PDF User", "pdf_" + uuid4().hex[:10], "Merchandiser",
            "Pdf2026#")
        self.ruta = db.asignar_ruta_estructurada(
            self.uid, FECHA,
            [{"numero": "#8385", "direccion": TIENDA_1,
              "accion": "Auditoría", "contacto": "Manager: Luis"},
             {"numero": "#5121", "direccion": TIENDA_2,
              "accion": "", "contacto": ""}], admin_id=None)
        with db._conexion() as con:
            for tipo, hora in (("in", "08:58:00"), ("out", "16:50:00")):
                con.execute(
                    "INSERT INTO marcajes (usuario_id,tipo,fecha,momento,"
                    "lat,lon) VALUES (?,?,?,?,?,?)",
                    (self.uid, tipo, FECHA, f"{FECHA}T{hora}-06:00",
                     29.76, -95.36))

    def _dia_simple(self):
        """Dos visitas: una con comprobante y una sin comprobante."""
        v1 = db.registrar_visita(
            self.ruta, TIENDA_1, "09:50", "10:10", "Auditoría",
            "Orden de té Tadín\nManzanilla 16\nManzanilla y menta 6\n"
            "Té de cúrcuma 4")
        db.crear_recibo(v1, _jpeg())
        v2 = db.registrar_visita(self.ruta, TIENDA_2, "10:33", "11:00",
                                 "Revisión", "Sin novedades; revisión "
                                 "completa del exhibidor.")
        return v1, v2

    def _dia_largo(self):
        """Seis visitas con comprobantes: el reporte ocupa varias páginas."""
        visitas = []
        for i in range(6):
            v = db.registrar_visita(
                self.ruta, TIENDA_1, f"{9 + i}:00", f"{9 + i}:30",
                "Auditoría",
                "Orden de té\nManzanilla 16\nAnís 4\nTé de cúrcuma 6")
            db.crear_recibo(v, _jpeg())
            db.crear_recibo(v, _jpeg((320, 260)))
            visitas.append(v)
        return visitas


class VisitaUnaSolaVezTests(PdfBase):
    def test_dia_visita_una_sola_vez(self):
        self._dia_simple()
        texto = _texto(pdf_report.generar_reporte_dia(self.uid, FECHA))
        self.assertEqual(texto.count(TITULO_1), 1)
        self.assertEqual(texto.count("CONFIRMADA"), 1)
        self.assertEqual(texto.count("SIN COMPROBANTE"), 1)

    def test_periodo_visita_una_sola_vez(self):
        self._dia_simple()
        texto = _texto(pdf_report.generar_reporte_periodo(
            self.uid, FECHA, FECHA))
        self.assertEqual(texto.count(TITULO_1), 1)
        self.assertEqual(texto.count("CONFIRMADA"), 1)
        self.assertEqual(texto.count("SIN COMPROBANTE"), 1)

    def test_periodo_varias_visitas_una_cada_una(self):
        self._dia_largo()
        texto = _texto(pdf_report.generar_reporte_periodo(
            self.uid, FECHA, FECHA))
        # 6 visitas, todas con comprobante: 6 etiquetas y 6 tarjetas.
        self.assertEqual(texto.count(TITULO_1), 6)
        self.assertEqual(texto.count("CONFIRMADA"), 6)
        self.assertEqual(texto.count("SIN COMPROBANTE"), 0)


class IdiomaTests(PdfBase):
    def test_acentos_en_el_dia(self):
        self._dia_simple()
        texto = _texto(pdf_report.generar_reporte_dia(self.uid, FECHA))
        for palabra in ("día", "Estimación", "odómetro", "vehículo",
                        "línea"):
            self.assertIn(palabra, texto)
        self.assertNotIn("Estimacion", texto)
        self.assertNotIn("vehiculo", texto)

    def test_periodo_con_acento_y_singular(self):
        self._dia_simple()
        texto = _texto(pdf_report.generar_reporte_periodo(
            self.uid, FECHA, FECHA))
        self.assertIn("Reportería del período", texto)
        self.assertIn("1 día", texto)
        self.assertNotIn("1 dias", texto)
        self.assertNotIn("Periodo", texto)

    def test_horas_siempre_en_min(self):
        self._dia_simple()
        texto = _texto(pdf_report.generar_reporte_dia(self.uid, FECHA))
        self.assertIn("min", texto)
        # no quedó ninguna forma "7 h 52 m" sin "min"
        self.assertNotRegex(texto, r"\d+ h \d{2} m(?![i])")


class PieDePaginaTests(PdfBase):
    def test_pie_en_todas_las_paginas(self):
        self._dia_largo()
        paginas = _paginas(pdf_report.generar_reporte_dia(self.uid, FECHA))
        total = len(paginas)
        self.assertGreaterEqual(total, 2)
        for i, texto in enumerate(paginas, start=1):
            self.assertIn("GLCD TEXAS TIME MANAGEMENT · Página", texto)
            self.assertIn(f"Página {i} de {total}", texto)
            self.assertIn("generado el", texto)

    def test_pie_en_el_periodo_y_en_creditos(self):
        self._dia_simple()
        for pdf in (
                pdf_report.generar_reporte_periodo(self.uid, FECHA, FECHA),
                pdf_report.generar_reporte_creditos(FECHA, FECHA)):
            paginas = _paginas(pdf)
            for i, texto in enumerate(paginas, start=1):
                self.assertIn(f"Página {i} de {len(paginas)}", texto)


class FotosEnSuTarjetaTests(PdfBase):
    def test_ninguna_foto_sola_en_otra_pagina(self):
        self._dia_largo()
        paginas = _paginas(pdf_report.generar_reporte_dia(self.uid, FECHA))
        paginas_con_fotos = 0
        for texto in paginas:
            if "Hoja " in texto:
                paginas_con_fotos += 1
                # la foto está en la página de su tarjeta
                self.assertIn("CONFIRMADA", texto)
                self.assertIn(TITULO_1, texto)
        self.assertGreaterEqual(paginas_con_fotos, 1)


class ReportesSeAbrenTests(PdfBase):
    def test_los_tres_reportes(self):
        import pypdfium2 as pdfium

        # Fecha propia para el crédito: el reporte de créditos es del período
        # completo y otras pruebas también crean créditos en FECHA; si el
        # conteo dependiera del orden de la suite, este test se volvería
        # intermitente.
        fecha_credito = "2030-02-15"

        self._dia_simple()
        c = db.crear_credito(self.uid, fecha_credito, TIENDA_1, 5,
                             monto="10.00")
        db.crear_foto_credito(c, _jpeg())
        dia = pdf_report.generar_reporte_dia(self.uid, FECHA)
        periodo = pdf_report.generar_reporte_periodo(self.uid, FECHA, FECHA)
        creditos = pdf_report.generar_reporte_creditos(fecha_credito,
                                                       fecha_credito)
        for nombre, pdf in (("día", dia), ("período", periodo),
                            ("créditos", creditos)):
            self.assertEqual(pdf[:4], b"%PDF", nombre)
            doc = pdfium.PdfDocument(pdf)
            self.assertGreaterEqual(len(doc), 1, nombre)
            doc.close()
        texto_dia = _texto(dia)
        self.assertIn("Reporte de actividad del día", texto_dia)
        self.assertIn("GLCD TEXAS TIME MANAGEMENT", texto_dia)
        self.assertIn("Recorrido del día", texto_dia)
        self.assertIn("Visitas y comprobantes", texto_dia)
        texto_periodo = _texto(periodo)
        self.assertIn("Resumen por día", texto_periodo)
        texto_creditos = _texto(creditos)
        self.assertIn("Total de cajas", texto_creditos)
        self.assertIn("Detalle (1 crédito)", texto_creditos)

    def test_dia_sin_datos_no_rompe(self):
        otro = db.crear_usuario("Vacío", "vacio_" + uuid4().hex[:8],
                                "Merchandiser", "Vacio2026#")
        pdf = pdf_report.generar_reporte_dia(otro, FECHA)
        self.assertEqual(pdf[:4], b"%PDF")
        texto = _texto(pdf)
        self.assertIn("GLCD TEXAS TIME MANAGEMENT", texto)
        self.assertIn("Página 1 de", texto)

    def test_periodo_sin_actividad(self):
        otro = db.crear_usuario("Vacío", "vacio_" + uuid4().hex[:8],
                                "Merchandiser", "Vacio2026#")
        pdf = pdf_report.generar_reporte_periodo(otro, "2020-01-01",
                                                 "2020-01-02")
        self.assertEqual(pdf[:4], b"%PDF")
        self.assertIn("Sin actividad registrada en este período",
                      _texto(pdf))


if __name__ == "__main__":
    unittest.main()
