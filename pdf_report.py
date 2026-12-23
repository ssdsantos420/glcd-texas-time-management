"""pdf_report.py - reportes PDF con la marca GLCD (fpdf2).

Tres reportes, todos con la misma identidad visual:
  generar_reporte_dia(merch_id, fecha)          -> reporte del día
  generar_reporte_periodo(merch_id, desde, hasta) -> reporte del período
  generar_reporte_creditos(desde, hasta, estado=None, tienda=None)

El rediseño (bloque 6) NO cambia los datos: mismas cifras y totales que
antes. Cada visita se dibuja UNA sola vez (tarjeta con encabezado, notas,
estado y fotos) y nunca se parte entre dos páginas.
"""
from __future__ import annotations

import io
import re
from datetime import datetime

from fpdf import FPDF
from PIL import Image

import database as db
from imagenes import ruta_absoluta

# ------------------------------------------------------- identidad (B6)
PRIMARIO = (13, 71, 161)          # #0D47A1
VERDE = (27, 127, 59)             # #1B7F3B
GRIS = (107, 114, 128)            # #6B7280
FONDO_CLARO = (241, 237, 228)     # #F1EDE4
FONDO_TARJETA = (250, 247, 242)   # #FAF7F2
TEXTO = (35, 39, 46)              # #23272E
BLANCO = (255, 255, 255)

MARGEN_IZQ = 15
MARGEN_DER = 15
MARGEN_SUP = 18
MARGEN_INF = 20
ANCHO_UTIL = 210 - MARGEN_IZQ - MARGEN_DER        # 180 mm
ALTO_UTIL = 297 - MARGEN_SUP - MARGEN_INF

TITULO_PT = 18
SECCION_PT = 12.5
CUERPO_PT = 9.5
CHICO_PT = 8

ANCHO_FOTO_RECIBO = 78            # mm (máximo 80, dos por fila)
ALTO_MAX_FOTO = 90               # mm: una foto muy alta se achica
BORDE_TARJETA = 3                # mm, borde izquierdo azul
PADDING_TARJETA = 4              # mm


# ------------------------------------------------------------- helpers
def _texto_seguro(texto) -> str:
    """Deja solo lo que la fuente base (Helvetica) puede dibujar.

    Acentos, ñ, ¿ y · van bien (Latin-1). El guion largo, los emojis o las
    flechas no existen en la fuente: se reemplazan para que el PDF nunca
    falle por un carácter raro en las notas de un merchandiser.
    """
    texto = "" if texto is None else str(texto)
    reemplazos = {"\u2013": "-", "\u2014": "-", "\u2022": "\u00b7",
                  "\u2192": "->", "\u2019": "'", "\u201c": '"',
                  "\u201d": '"', "\u2026": "..."}
    salida = []
    for ch in texto:
        if ch in "\n\t":
            salida.append(" ")
        elif ord(ch) < 256:
            salida.append(ch)
        else:
            salida.append(reemplazos.get(ch, "?"))
    return "".join(salida)


def _hora_corta(momento) -> str:
    """'2026-12-08T15:10:20-06:00' -> '15:10'."""
    if not momento:
        return "--:--"
    return momento[11:16] if len(momento) >= 16 else momento


def _horas_minutos(minutos) -> str:
    """Minutos -> '7 h 52 min' (siempre en 'min', nunca 'm')."""
    total = int(round(minutos or 0))
    horas, resto = divmod(total, 60)
    return f"{horas} h {resto:02d} min"


def _fecha_hora_generacion() -> str:
    return db.ahora().strftime("%Y-%m-%d %H:%M")


class _Reporte(FPDF):
    """A4 con pie de marca en todas las páginas y numeración X de Y."""

    def __init__(self, generado_en: str):
        super().__init__(unit="mm", format="A4")
        self.generado_en = generado_en
        self.alias_nb_pages()
        self.set_margins(MARGEN_IZQ, MARGEN_SUP, MARGEN_DER)
        self.set_auto_page_break(auto=True, margin=MARGEN_INF)
        self.set_title("GLCD TEXAS TIME MANAGEMENT")
        self.set_author("GLCD TEXAS TIME MANAGEMENT")
        self.set_text_color(*TEXTO)
        self.set_draw_color(*GRIS)

    def footer(self) -> None:
        self.set_y(-MARGEN_INF + 7)
        self.set_font("helvetica", "", CHICO_PT)
        self.set_text_color(*GRIS)
        self.cell(0, 5,
                  "GLCD TEXAS TIME MANAGEMENT · Página "
                  f"{self.page_no()} de {{nb}} · generado el "
                  f"{self.generado_en}", align="C")
        self.set_text_color(*TEXTO)


# --------------------------------------------------------- primitivas
def _encabezado(pdf: _Reporte, titulo: str, contexto: str) -> None:
    """Banda de marca (una sola vez por PDF) + título + línea de datos."""
    pdf.set_fill_color(*PRIMARIO)
    pdf.rect(0, 0, pdf.w, 31, style="F")
    pdf.set_xy(MARGEN_IZQ, 5)
    pdf.set_font("helvetica", "B", TITULO_PT)
    pdf.set_text_color(*BLANCO)
    pdf.cell(0, 9, "GLCD TEXAS TIME MANAGEMENT", new_x="LMARGIN",
             new_y="NEXT")
    pdf.set_xy(MARGEN_IZQ, 16)
    pdf.set_font("helvetica", "", 10.5)
    pdf.cell(0, 6, _texto_seguro(titulo), new_x="LMARGIN", new_y="NEXT")
    pdf.set_xy(MARGEN_IZQ, 23)
    pdf.set_font("helvetica", "", 8.5)
    pdf.cell(0, 5, _texto_seguro(contexto), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*TEXTO)
    pdf.set_y(36)


def _seccion(pdf: _Reporte, titulo: str, alto_despues: float = 0.0) -> None:
    """Título de sección (12.5 pt) con línea de color debajo.

    ``alto_despues`` es el alto de lo que viene enseguida (p. ej. la
    primera tarjeta de visita): si no entra, el título se va a la página
    siguiente junto con su contenido, nada de títulos huérfanos.
    """
    alto_propio = 13.5
    if pdf.get_y() + alto_propio + alto_despues > pdf.h - MARGEN_INF:
        pdf.add_page()
    pdf.ln(3)
    pdf.set_font("helvetica", "B", SECCION_PT)
    pdf.set_text_color(*PRIMARIO)
    pdf.cell(0, 7, _texto_seguro(titulo), new_x="LMARGIN", new_y="NEXT")
    y = pdf.get_y() + 0.5
    pdf.set_draw_color(*PRIMARIO)
    pdf.set_line_width(0.5)
    pdf.line(MARGEN_IZQ, y, MARGEN_IZQ + ANCHO_UTIL, y)
    pdf.set_line_width(0.2)
    pdf.set_draw_color(*GRIS)
    pdf.set_text_color(*TEXTO)
    pdf.ln(2.5)


def _parrafo(pdf: _Reporte, texto: str, tam: float = CUERPO_PT,
             color=TEXTO, estilo: str = "", ancho: float = ANCHO_UTIL,
             lh: float = 5.0) -> None:
    pdf.set_font("helvetica", estilo, tam)
    pdf.set_text_color(*color)
    pdf.multi_cell(ancho, lh, _texto_seguro(texto), align="L",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*TEXTO)


def _nota(pdf: _Reporte, texto: str) -> None:
    _parrafo(pdf, texto, tam=CHICO_PT, color=GRIS, estilo="I", lh=4.5)


def _linea_valor(pdf: _Reporte, etiqueta: str, valor: str,
                 tam: float = CUERPO_PT, negrita_valor: bool = True) -> None:
    """Línea 'Etiqueta: valor' (etiqueta normal, valor en negrita)."""
    if pdf.get_y() + 5.5 > pdf.h - MARGEN_INF:
        pdf.add_page()
    y = pdf.get_y()
    pdf.set_font("helvetica", "", tam)
    pdf.set_text_color(*TEXTO)
    ancho_etiqueta = pdf.get_string_width(_texto_seguro(etiqueta + ": ")) + 1
    pdf.set_xy(MARGEN_IZQ, y)
    pdf.cell(ancho_etiqueta, 5.4, _texto_seguro(etiqueta + ": "))
    pdf.set_font("helvetica", "B" if negrita_valor else "", tam)
    pdf.cell(0, 5.4, _texto_seguro(valor))
    pdf.set_font("helvetica", "", tam)
    pdf.set_xy(MARGEN_IZQ, y + 5.4)


def _alto_texto(pdf: _Reporte, texto: str, ancho: float, tam: float,
                lh: float, estilo: str = "") -> float:
    """Alto en mm que ocuparía el texto (no dibuja nada)."""
    pdf.set_font("helvetica", estilo, tam)
    lineas = pdf.multi_cell(w=ancho, h=lh, text=_texto_seguro(texto),
                            dry_run=True, output="LINES", align="L") or []
    return max(1, len(lineas)) * lh


def _recortar(pdf: _Reporte, texto, ancho: float, tam: float = 8.5) -> str:
    """Recorta con '...' lo que no entra en `ancho` mm."""
    texto = _texto_seguro(texto)
    pdf.set_font("helvetica", "", tam)
    if pdf.get_string_width(texto) <= ancho - 2:
        return texto
    while texto and pdf.get_string_width(texto + "...") > ancho - 2:
        texto = texto[:-1]
    return texto.rstrip() + "..."


def _tarjetas(pdf: _Reporte, items: list, por_fila: int = 4) -> None:
    """Tarjetas con número grande (13 pt) y etiqueta chica (7.5 pt)."""
    ancho = (ANCHO_UTIL - 3 * (por_fila - 1)) / por_fila
    for inicio in range(0, len(items), por_fila):
        fila = items[inicio:inicio + por_fila]
        if pdf.get_y() + 17 > pdf.h - MARGEN_INF:
            pdf.add_page()
        y = pdf.get_y()
        for i, (valor, etiqueta) in enumerate(fila):
            x = MARGEN_IZQ + i * (ancho + 3)
            pdf.set_fill_color(*FONDO_TARJETA)
            pdf.set_draw_color(*FONDO_CLARO)
            pdf.rect(x, y, ancho, 16.5, style="FD")
            pdf.set_font("helvetica", "B", 13)
            pdf.set_text_color(*PRIMARIO)
            pdf.set_xy(x + 2.5, y + 1.5)
            pdf.cell(ancho - 5, 7, _texto_seguro(valor))
            pdf.set_font("helvetica", "", 7.5)
            pdf.set_text_color(*GRIS)
            pdf.set_xy(x + 2.5, y + 9.2)
            pdf.cell(ancho - 5, 5, _texto_seguro(etiqueta))
        pdf.set_xy(MARGEN_IZQ, y + 16.5 + 2.5)
        pdf.set_text_color(*TEXTO)
        pdf.set_draw_color(*GRIS)


def _tabla(pdf: _Reporte, titulos: list, filas: list, anchos: list,
           alinear: list = None) -> None:
    """Tabla de texto: encabezado en negrita y filas alternas.

    Si la tabla se corta por falta de página, el encabezado se repite.
    """
    alinear = alinear or ["L"] * len(anchos)
    ancho_total = sum(anchos)

    def _dibujar_fila(valores, negrita=False, fondo=None, tam=8.5):
        y = pdf.get_y()
        if fondo is not None:
            pdf.set_fill_color(*fondo)
        pdf.set_font("helvetica", "B" if negrita else "", tam)
        pdf.set_text_color(*TEXTO)
        x = MARGEN_IZQ
        for ancho, valor, alin in zip(anchos, valores, alinear):
            pdf.set_xy(x, y)
            pdf.cell(ancho, 6, _recortar(pdf, valor, ancho, tam),
                     align=alin, fill=fondo is not None)
            x += ancho
        pdf.set_xy(MARGEN_IZQ, y + 6)
        return y

    def _encabezado():
        y = _dibujar_fila(titulos, negrita=True)
        pdf.set_draw_color(*PRIMARIO)
        pdf.set_line_width(0.4)
        pdf.line(MARGEN_IZQ, y + 6.0, MARGEN_IZQ + ancho_total, y + 6.0)
        pdf.set_line_width(0.2)
        pdf.set_draw_color(*GRIS)
        # 0.6 mm de aire: así la fila que sigue (con su fondo) no tapa la
        # línea y no queda un piquito azul en el borde derecho.
        pdf.set_xy(MARGEN_IZQ, y + 6.6)

    _encabezado()
    for i, fila in enumerate(filas):
        if pdf.get_y() + 6 > pdf.h - MARGEN_INF:
            pdf.add_page()
            _encabezado()
        _dibujar_fila(fila, fondo=FONDO_TARJETA if i % 2 == 0 else None)
    pdf.set_text_color(*TEXTO)


def _usuario(merch_id: int) -> dict:
    with db._conexion() as con:
        fila = con.execute("SELECT * FROM usuarios WHERE id=?",
                           (merch_id,)).fetchone()
    if fila is None:
        return {"nombre": "Desconocido", "usuario": "?"}
    return dict(fila)


def _datos_jornada(merch_id: int, fecha: str) -> dict:
    """Entrada, salida y minutos del día (de los marcajes)."""
    with db._conexion() as con:
        filas = con.execute(
            "SELECT tipo, momento, lat, lon, precision_m FROM marcajes "
            "WHERE usuario_id=? AND fecha=? ORDER BY momento, id",
            (merch_id, fecha)).fetchall()
    entradas = [dict(f) for f in filas if f["tipo"] == "in"]
    salidas = [dict(f) for f in filas if f["tipo"] == "out"]
    return {
        "entrada": entradas[0] if entradas else None,
        "salida": salidas[-1] if salidas else None,
        "minutos": db.horas_trabajadas(merch_id, fecha),
        "abierta": bool(entradas) and not salidas,
        "hay": bool(filas),
    }


def _numeros_por_tienda(detalle) -> dict:
    """Mapa nombre/dirección de tienda -> número (#6742), si se conoce."""
    mapa = {}
    for t in detalle or []:
        numero = (t.get("numero") or "").strip()
        direccion = (t.get("direccion") or "").strip()
        if numero:
            mapa[numero] = numero
            if direccion:
                mapa[direccion] = numero
    return mapa


def _titulo_visita(visita: dict, numero: str = "") -> str:
    """'#8385 12381 W Bellfort Ave...' o el nombre si no hay número."""
    tienda = (visita.get("tienda") or "Tienda").strip()
    numero = (numero or "").strip()
    if numero and not tienda.startswith(numero):
        return f"{numero} {tienda}"
    return tienda


# --------------------------------------------------- recorrido (tabla)
def _tabla_recorrido(pdf: _Reporte, millas: dict) -> None:
    """Tabla Punto | Hora | Lugar | Tramo | Acumulado."""
    puntos = millas.get("puntos") or []
    tramos = millas.get("tramos") or []
    if not puntos:
        _parrafo(pdf, "Sin llegadas ni tramos registrados.", color=GRIS,
                 estilo="I")
        return
    filas = []
    llegada_n = 0
    for i, punto in enumerate(puntos):
        tipo = punto.get("tipo")
        if tipo == "llegada":
            llegada_n += 1
            nombre = f"Llegada {llegada_n}"
            if punto.get("fuera_de_orden"):
                nombre += " *"
            lugar = punto.get("tienda") or "Sin reporte"
            if punto.get("lat") is None:
                lugar += " (sin ubicación)"
        elif tipo == "clock in":
            nombre, lugar = "Entrada", "Entrada"
        else:
            nombre, lugar = "Salida", "Salida"
        tramo_txt = acum_txt = ""
        if i > 0 and i - 1 < len(tramos):
            tramo = tramos[i - 1]
            tramo_txt = f"{tramo['millas']:.1f} mi"
            if tramo.get("metodo") != db.METODO_CALLE:
                tramo_txt += "*"
            acum_txt = f"{tramo['acumulado']:.1f} mi"
        filas.append([nombre, _hora_corta(punto.get("momento")), lugar,
                      tramo_txt, acum_txt])
    _tabla(pdf, ["Punto", "Hora", "Lugar", "Tramo", "Acumulado"], filas,
           [30, 18, 78, 27, 27], ["L", "L", "L", "R", "R"])
    if any(t.get("metodo") != db.METODO_CALLE for t in tramos):
        _nota(pdf, "* tramo estimado con línea recta x1.3 (el servicio de "
                   "rutas no respondió ese día).")
    if any(p.get("fuera_de_orden") for p in puntos):
        _nota(pdf, "* llegada fuera del orden planificado: las millas se "
                   "cuentan por la hora real de llegada.")


# ---------------------------------------------- tarjetas de visita (B6)
def _es_lista_productos(notas: str) -> bool:
    """¿Las notas son una lista de productos ('Manzanilla 16', ...)?"""
    lineas = [l.strip() for l in (notas or "").splitlines() if l.strip()]
    if len(lineas) < 3:
        return False
    con_numero = sum(1 for l in lineas if re.search(r"\d+\s*$", l))
    return con_numero >= max(2, int(len(lineas) * 0.6))


def _preparar_fotos(recibos: list) -> list:
    """Carga los bytes de cada comprobante y calcula su tamaño en mm.

    Una foto que no se puede abrir queda como 'no disponible' (no rompe).
    """
    fotos = []
    for recibo in recibos:
        orden = recibo.get("orden", 1)
        datos = db.obtener_imagen_recibo(recibo["id"])
        imagen = (datos or {}).get("imagen")
        if not imagen:
            fotos.append({"orden": orden, "imagen": None, "w": 0, "h": 0})
            continue
        try:
            with Image.open(io.BytesIO(imagen)) as img:
                ancho_px, alto_px = img.size
        except Exception:
            fotos.append({"orden": orden, "imagen": None, "w": 0, "h": 0})
            continue
        ancho_mm = ANCHO_FOTO_RECIBO
        alto_mm = (ancho_mm * alto_px / ancho_px) if ancho_px else 0
        if alto_mm > ALTO_MAX_FOTO:
            ancho_mm = ancho_mm * ALTO_MAX_FOTO / alto_mm
            alto_mm = ALTO_MAX_FOTO
        fotos.append({"orden": orden, "imagen": imagen,
                      "w": ancho_mm, "h": alto_mm})
    return fotos


def _filas_fotos(fotos: list) -> list:
    """Agrupa las fotos de a dos por fila."""
    return [fotos[i:i + 2] for i in range(0, len(fotos), 2)]


def _tamano_foto(imagen, ancho_mm: float, alto_max: float):
    """(ancho, alto) en mm manteniendo proporción y con tope de alto."""
    if not imagen:
        return None
    try:
        with Image.open(io.BytesIO(imagen)) as img:
            ancho_px, alto_px = img.size
    except Exception:
        return None
    if not ancho_px:
        return None
    ancho = ancho_mm
    alto = ancho * alto_px / ancho_px
    if alto > alto_max:
        ancho = ancho * alto_max / alto
        alto = alto_max
    return (ancho, alto)


def _preparar_sucesos(sucesos) -> list[dict]:
    """Sucesos de una visita con sus fotos cargadas (chicas, 45 mm)."""
    salida = []
    for suceso in sucesos or []:
        fotos = []
        for foto in suceso.get("fotos") or []:
            datos = db.obtener_imagen_suceso(foto["id"])
            imagen = (datos or {}).get("imagen")
            tam = _tamano_foto(imagen, 45.0, 62.0)
            fotos.append({"orden": foto.get("orden", 1),
                          "imagen": imagen if tam else None,
                          "w": tam[0] if tam else 0,
                          "h": tam[1] if tam else 0})
        salida.append({"momento": suceso.get("momento") or "",
                       "autor": suceso.get("autor") or "Autor",
                       "texto": suceso.get("texto") or "",
                       "fotos": fotos})
    return salida


def _alto_sucesos(pdf: _Reporte, sucesos: list, ancho: float) -> float:
    """Alto del bloque de sucesos de una visita (0 si no hay)."""
    if not sucesos:
        return 0.0
    alto = 4.5                       # etiqueta "Sucesos"
    for suceso in sucesos:
        linea = (f"{_hora_corta(suceso['momento'])} · "
                 f"{suceso['autor']}: {suceso['texto']}")
        alto += _alto_texto(pdf, linea, ancho - 4, 8.5, 4.2) + 0.8
        for fila in _filas_fotos(suceso["fotos"]):
            alto += max(max(f["h"], 10) for f in fila) + 4.3 + 1.5
    return alto


def _dibujar_sucesos(pdf: _Reporte, sucesos: list, x: float, y: float,
                     ancho: float) -> float:
    """Dibuja el hilo de sucesos debajo de la visita y devuelve el alto."""
    if not sucesos:
        return 0.0
    pdf.set_xy(x, y)
    pdf.set_font("helvetica", "B", 8.5)
    pdf.set_text_color(*GRIS)
    pdf.cell(ancho, 4.5, "Sucesos")
    pdf.set_text_color(*TEXTO)
    y += 4.5
    for suceso in sucesos:
        linea = (f"{_hora_corta(suceso['momento'])} · "
                 f"{suceso['autor']}: {suceso['texto']}")
        pdf.set_xy(x + 2, y)
        pdf.set_font("helvetica", "", 8.5)
        pdf.set_text_color(*TEXTO)
        pdf.multi_cell(ancho - 4, 4.2, _texto_seguro(linea), align="L",
                       new_x="LMARGIN", new_y="NEXT")
        y = pdf.get_y() + 0.8
        for fila in _filas_fotos(suceso["fotos"]):
            alto_fila = max(max(f["h"], 10) for f in fila)
            fx = x + 2
            for foto in fila:
                if foto["imagen"] is None:
                    pdf.set_draw_color(*GRIS)
                    pdf.set_line_width(0.2)
                    pdf.rect(fx, y, 40, 10, style="D")
                    pdf.set_xy(fx + 1.5, y + 3)
                    pdf.set_font("helvetica", "I", 7.5)
                    pdf.set_text_color(*GRIS)
                    pdf.cell(37, 4, "foto no disponible")
                    pdf.set_text_color(*TEXTO)
                else:
                    pdf.set_draw_color(*GRIS)
                    pdf.set_line_width(0.2)
                    pdf.rect(fx - 0.8, y - 0.8, foto["w"] + 1.6,
                             foto["h"] + 1.6, style="D")
                    try:
                        pdf.image(io.BytesIO(foto["imagen"]), x=fx, y=y,
                                  w=foto["w"])
                    except Exception:
                        pdf.set_xy(fx + 1.5, y + 3)
                        pdf.set_font("helvetica", "I", 7.5)
                        pdf.set_text_color(*GRIS)
                        pdf.cell(37, 4, "foto no disponible")
                        pdf.set_text_color(*TEXTO)
                    pdf.set_xy(fx, y + foto["h"] + 1.0)
                    pdf.set_font("helvetica", "", 8)
                    pdf.set_text_color(*GRIS)
                    pdf.cell(foto["w"], 4,
                             _texto_seguro(f"Foto {foto['orden']}"))
                    pdf.set_text_color(*TEXTO)
                fx += 50
            y += alto_fila + 4.3 + 1.5
    return y


def _alto_notas(pdf: _Reporte, notas: str, ancho: float) -> float:
    """Alto de la caja de notas (0 si no hay notas)."""
    notas = (notas or "").strip()
    if not notas:
        return 0.0
    if _es_lista_productos(notas):
        lineas = [l.strip() for l in notas.splitlines() if l.strip()]
        alto = 0.0
        for linea in lineas:
            alto += _alto_texto(pdf, "· " + linea, ancho - 4, 9, 4.4)
        return alto + 4.5          # relleno de la caja
    return _alto_texto(pdf, notas, ancho - 4, 9, 4.6) + 4.5


def _dibujar_notas(pdf: _Reporte, notas: str, x: float, y: float,
                   ancho: float) -> float:
    """Caja de notas (fondo claro, texto normal) y devuelve su alto."""
    notas = (notas or "").strip()
    alto = _alto_notas(pdf, notas, ancho)
    if not alto:
        return 0.0
    pdf.set_fill_color(*FONDO_CLARO)
    pdf.set_draw_color(*FONDO_CLARO)
    pdf.rect(x, y, ancho, alto, style="F")
    pdf.set_xy(x + 2, y + 1.8)
    pdf.set_text_color(*TEXTO)
    if _es_lista_productos(notas):
        pdf.set_font("helvetica", "", 9)
        for linea in [l.strip() for l in notas.splitlines() if l.strip()]:
            pdf.set_x(x + 2)
            pdf.multi_cell(ancho - 4, 4.4, _texto_seguro("· " + linea),
                           align="L", new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font("helvetica", "", 9)
        pdf.set_x(x + 2)
        pdf.multi_cell(ancho - 4, 4.6, _texto_seguro(notas), align="L",
                       new_x="LMARGIN", new_y="NEXT")
    pdf.set_xy(MARGEN_IZQ, y + alto)
    return alto


def _medir_tarjeta(pdf: _Reporte, visita: dict, numero: str = "",
                   recibos: list = None, sucesos: list = None) -> dict:
    """Calcula las piezas y el alto de la tarjeta de una visita.

    Se mide antes de dibujar para saber si entra en lo que queda de
    página (nunca se parte una tarjeta entre dos páginas).
    """
    recibos = recibos or []
    sucesos = _preparar_sucesos(sucesos)
    notas = (visita.get("notas") or "").strip()
    fotos = _preparar_fotos(recibos)
    filas_fotos = _filas_fotos(fotos)
    ancho_int = ANCHO_UTIL - BORDE_TARJETA - 2 * PADDING_TARJETA
    titulo = _titulo_visita(visita, numero)
    alto_titulo = _alto_texto(pdf, titulo, ancho_int, 11, 5.4, "B")
    alto_sub = 4.8
    alto_notas = _alto_notas(pdf, notas, ancho_int) if notas else 0.0
    alto_estado = 5.4
    alto_fotos = 0.0
    for fila in filas_fotos:
        alto_fotos += max(max(f["h"], 12) for f in fila) + 6.5 + 2.5
    alto_sucesos = _alto_sucesos(pdf, sucesos, ancho_int)
    alto = (PADDING_TARJETA + alto_titulo + alto_sub + 1.5
            + (alto_notas + 2.0 if notas else 0.0) + alto_estado
            + alto_fotos + (alto_sucesos + 2.0 if sucesos else 0.0)
            + PADDING_TARJETA - 2)
    return {
        "titulo": titulo, "notas": notas, "fotos": fotos,
        "filas_fotos": filas_fotos, "alto": alto, "ancho_int": ancho_int,
        "confirmada": bool(recibos), "recibos": recibos,
        "sucesos": sucesos,
        "subtitulo": (f"{visita.get('hora_inicio', '--:--')}-"
                      f"{visita.get('hora_fin', '--:--')} · "
                      f"{db.minutos_visita(visita)} min · "
                      f"{visita.get('tipo', '')}"),
    }


def _tarjeta_visita(pdf: _Reporte, visita: dict, numero: str = "",
                    recibos: list = None, sucesos: list = None) -> bool:
    """Dibuja la tarjeta completa de una visita, UNA sola vez.

    Encabezado (número + dirección), línea de horario, notas en caja,
    estado del comprobante y fotos (máx. 80 mm, dos por fila). Si no
    entra en lo que queda de página, se pasa entera a la siguiente.
    Devuelve True si la visita está confirmada (tiene comprobantes).
    """
    datos = _medir_tarjeta(pdf, visita, numero, recibos, sucesos)
    titulo = datos["titulo"]
    subtitulo = datos["subtitulo"]
    notas = datos["notas"]
    confirmada = datos["confirmada"]
    recibos = datos["recibos"]
    filas_fotos = datos["filas_fotos"]
    sucesos = datos["sucesos"]
    ancho_int = datos["ancho_int"]
    alto_titulo = _alto_texto(pdf, titulo, ancho_int, 11, 5.4, "B")

    x_izq = MARGEN_IZQ
    x_txt = x_izq + BORDE_TARJETA + PADDING_TARJETA

    if pdf.get_y() + datos["alto"] > pdf.h - MARGEN_INF:
        pdf.add_page()
    y0 = pdf.get_y()

    # --- fondo y borde izquierdo --------------------------------------
    pdf.set_fill_color(*FONDO_TARJETA)
    pdf.rect(x_izq, y0, ANCHO_UTIL, datos["alto"], style="F")
    pdf.set_fill_color(*PRIMARIO)
    pdf.rect(x_izq, y0, BORDE_TARJETA, datos["alto"], style="F")
    pdf.set_text_color(*TEXTO)

    y = y0 + PADDING_TARJETA
    pdf.set_xy(x_txt, y)
    pdf.set_font("helvetica", "B", 11)
    pdf.multi_cell(ancho_int, 5.4, _texto_seguro(titulo), align="L",
                   new_x="LMARGIN", new_y="NEXT")
    y += alto_titulo
    pdf.set_xy(x_txt, y)
    pdf.set_font("helvetica", "", 8.5)
    pdf.set_text_color(*GRIS)
    pdf.cell(ancho_int, 4.8, _texto_seguro(subtitulo),
             new_x="LMARGIN", new_y="NEXT")
    y += 4.8 + 1.5

    if notas:
        y += _dibujar_notas(pdf, notas, x_txt, y, ancho_int) + 2.0

    # --- estado ---------------------------------------------------------
    pdf.set_xy(x_txt, y)
    pdf.set_font("helvetica", "B", 9)
    if confirmada:
        pdf.set_text_color(*VERDE)
        pdf.cell(pdf.get_string_width("CONFIRMADA") + 1, 5.4, "CONFIRMADA")
        pdf.set_text_color(*GRIS)
        pdf.set_font("helvetica", "", 8.5)
        pdf.cell(0, 5.4, f" · {len(recibos)} comprobante(s)")
    else:
        pdf.set_text_color(*GRIS)
        pdf.cell(0, 5.4, "SIN COMPROBANTE")
    pdf.set_text_color(*TEXTO)
    y += 5.4

    # --- fotos (dos por fila, dentro de la tarjeta) ---------------------
    for fila in filas_fotos:
        alto_fila = max(max(f["h"], 12) for f in fila)
        x = x_txt
        for foto in fila:
            if foto["imagen"] is None:
                pdf.set_draw_color(*GRIS)
                pdf.set_line_width(0.2)
                pdf.rect(x, y, 45, 12, style="D")
                pdf.set_xy(x + 2, y + 3.5)
                pdf.set_font("helvetica", "I", 8)
                pdf.set_text_color(*GRIS)
                pdf.cell(42, 5, "comprobante no disponible")
                pdf.set_text_color(*TEXTO)
            else:
                # marco fino alrededor de la foto
                pdf.set_draw_color(*GRIS)
                pdf.set_line_width(0.2)
                pdf.rect(x - 1, y - 1, foto["w"] + 2, foto["h"] + 2,
                         style="D")
                try:
                    pdf.image(io.BytesIO(foto["imagen"]), x=x, y=y,
                              w=foto["w"])
                except Exception:
                    pdf.set_xy(x + 2, y + 3.5)
                    pdf.set_font("helvetica", "I", 8)
                    pdf.set_text_color(*GRIS)
                    pdf.cell(42, 5, "comprobante no disponible")
                    pdf.set_text_color(*TEXTO)
                pdf.set_xy(x, y + foto["h"] + 1.5)
                pdf.set_font("helvetica", "", 8)
                pdf.set_text_color(*GRIS)
                pdf.cell(foto["w"], 4, _texto_seguro("Hoja "
                                                     f"{foto['orden']}"))
                pdf.set_text_color(*TEXTO)
            x += 85
        y += alto_fila + 6.5 + 2.5

    if sucesos:
        y += _dibujar_sucesos(pdf, sucesos, x_txt, y, ancho_int) + 2.0

    pdf.set_xy(MARGEN_IZQ, y0 + datos["alto"] + 3.0)
    pdf.set_text_color(*TEXTO)
    pdf.set_draw_color(*GRIS)
    return confirmada


# ------------------------------------------------------------ totales
def _totales_comprobantes(pdf: _Reporte, total: int, confirmadas: int) -> None:
    sin = max(0, total - confirmadas)
    _linea_valor(pdf, "Comprobantes de entrega",
                 f"{confirmadas} confirmadas · {sin} sin comprobante · "
                 f"{total} visitas")
    _nota(pdf, "Una visita cuenta como confirmada solo si tiene al menos "
               "un comprobante.")


def _totales_millas(pdf: _Reporte, millas: dict) -> None:
    """Las cifras de millas del día (mismas que el bloque 3.1)."""
    declaradas = millas.get("millas_declaradas")
    _linea_valor(pdf, "Millas declaradas (odómetro)",
                 f"{declaradas:.1f} mi" if declaradas is not None
                 else "sin declarar")
    _linea_valor(pdf, "Millas calculadas por calle",
                 f"{millas.get('millas_calle', 0.0):.1f} mi")
    _linea_valor(pdf, "Tramo recto (referencia)",
                 f"{millas.get('millas_recto', 0.0):.1f} mi")
    _linea_valor(pdf, "Tramos estimados",
                 f"{millas.get('tramos_estimados', 0)} de "
                 f"{millas.get('tramos_total', len(millas.get('tramos', [])))}"
                 f" ({millas.get('millas_estimadas', 0.0):.1f} mi con "
                 "respaldo)")
    _linea_valor(pdf, "Total oficial del día",
                 f"{millas.get('millas_oficiales', 0.0):.1f} mi")
    _nota(pdf, "Estimación de millas: las millas calculadas provienen de la "
               "ruta de calle entre los puntos registrados. No reemplazan al "
               "odómetro del vehículo.")
    for aviso in millas.get("avisos") or []:
        _nota(pdf, "· " + aviso)
    if millas.get("sin_visita"):
        _linea_valor(pdf, "Llegadas sin reporte",
                     str(len(millas["sin_visita"])))
        for llegada in millas["sin_visita"]:
            sin_gps = " (sin ubicación)" if llegada.get("lat") is None else ""
            _nota(pdf, f"  {_hora_corta(llegada.get('momento'))} - llegada "
                       f"{llegada.get('orden')}{sin_gps}")


# ---------------------------------------------------------- reportes
def _ruta_asignada(pdf: _Reporte, ruta: dict) -> None:
    """Ruta planificada del día, compacta: una tienda por línea + detalle."""
    detalle = ruta.get("tiendas_detalle") or []
    if detalle:
        for t in detalle:
            if pdf.get_y() + 12 > pdf.h - MARGEN_INF:
                pdf.add_page()
            titulo = t.get("direccion") or t.get("numero") or "Tienda"
            if t.get("numero") and t.get("numero") != titulo:
                titulo = f"{titulo} ({t['numero']})"
            pdf.set_font("helvetica", "B", CUERPO_PT)
            pdf.multi_cell(ANCHO_UTIL, 5, _texto_seguro(titulo), align="L",
                           new_x="LMARGIN", new_y="NEXT")
            extra = []
            if t.get("accion"):
                extra.append("Acción: " + t["accion"])
            if t.get("contacto"):
                extra.append("Contacto: " + t["contacto"])
            if extra:
                pdf.set_font("helvetica", "", CUERPO_PT - 0.5)
                pdf.set_text_color(*GRIS)
                pdf.multi_cell(ANCHO_UTIL, 4.6,
                               _texto_seguro(" · ".join(extra)),
                               align="L", new_x="LMARGIN", new_y="NEXT")
                pdf.set_text_color(*TEXTO)
            pdf.ln(0.8)
    else:
        for t in ruta.get("tiendas") or []:
            pdf.multi_cell(ANCHO_UTIL, 5, _texto_seguro("· " + t),
                           align="L", new_x="LMARGIN", new_y="NEXT")


def _incidencias_del_dia(pdf: _Reporte, incidencias: list) -> None:
    for inc in incidencias:
        if pdf.get_y() + 10 > pdf.h - MARGEN_INF:
            pdf.add_page()
        estado = "Resuelta" if inc.get("resuelta") else "Pendiente"
        pdf.set_font("helvetica", "B", CUERPO_PT)
        pdf.multi_cell(ANCHO_UTIL, 5,
                       _texto_seguro(f"{inc.get('sku', '')} · "
                                     f"{inc.get('tipo', '')} x"
                                     f"{inc.get('cantidad', 0)} · {estado}"),
                       align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", CUERPO_PT)
        if inc.get("descripcion"):
            pdf.multi_cell(ANCHO_UTIL, 4.8,
                           _texto_seguro(inc["descripcion"]), align="L",
                           new_x="LMARGIN", new_y="NEXT")
        foto = inc.get("foto")
        if foto:
            ruta = ruta_absoluta(foto)
            if ruta is not None and ruta.exists():
                try:
                    pdf.image(str(ruta), w=45)
                    pdf.ln(1.5)
                except Exception:
                    _nota(pdf, "foto no disponible")
        pdf.ln(1.2)


def generar_reporte_dia(merch_id: int, fecha: str) -> bytes:
    """PDF del día: tarjetas, recorrido, visitas, incidencias y totales."""
    usuario = _usuario(merch_id)
    generado = _fecha_hora_generacion()
    pdf = _Reporte(generado)
    pdf.add_page()
    _encabezado(
        pdf, "Reporte de actividad del día",
        f"Merchandiser: {usuario['nombre']} ({usuario['usuario']}) · "
        f"Fecha: {fecha} · Generado: {generado}")

    jornada = _datos_jornada(merch_id, fecha)
    millas = db.millas_del_dia(merch_id, fecha)
    ruta = db.obtener_ruta_del_dia(merch_id, fecha)
    visitas = db.listar_visitas(ruta["id"]) if ruta else []
    recibos = db.recibos_por_visita([v["id"] for v in visitas])
    sucesos = db.sucesos_por_visita([v["id"] for v in visitas])
    confirmadas = sum(1 for v in visitas if recibos.get(v["id"]))

    declaradas = millas.get("millas_declaradas")
    if declaradas is not None:
        tarjeta_millas = (f"{declaradas:.1f} mi", "Millas del odómetro")
    else:
        tarjeta_millas = (f"{millas.get('millas_calle', 0.0):.1f} mi",
                          "Millas por calle")
    _tarjetas(pdf, [
        (_hora_corta(jornada["entrada"]["momento"])
         if jornada["entrada"] else "--:--", "Entrada"),
        (_hora_corta(jornada["salida"]["momento"])
         if jornada["salida"] else "--:--", "Salida"),
        (_horas_minutos(jornada["minutos"]), "Horas trabajadas"),
        (str(len(visitas)), "Tiendas visitadas"),
        tarjeta_millas,
        (f"{millas.get('millas_estimadas', 0.0):.1f} mi", "Millas estimadas"),
        (f"{confirmadas} de {len(visitas)}", "Comprobantes confirmados"),
    ], por_fila=4)

    if jornada["hay"] and jornada["abierta"]:
        _nota(pdf, "Jornada abierta: falta el clock out.")
    for _punto, _etiqueta in ((jornada["entrada"], "Entrada"),
                              (jornada["salida"], "Salida")):
        if _punto and _punto.get("lat") is not None:
            precision = _punto.get("precision_m")
            texto = (f"{_etiqueta}: {_hora_corta(_punto['momento'])} · GPS "
                     f"{_punto['lat']:.5f}, {_punto['lon']:.5f}")
            if precision is not None:
                texto += f" · precisión {float(precision):.0f} m"
            _nota(pdf, texto)

    _seccion(pdf, "Recorrido del día")
    _tabla_recorrido(pdf, millas)

    if ruta is not None:
        _seccion(pdf, "Ruta asignada ("
                       f"{len(ruta.get('tiendas', []))} "
                       f"{'tienda' if len(ruta.get('tiendas', [])) == 1 else 'tiendas'})")
        _ruta_asignada(pdf, ruta)
    elif not millas.get("llegadas"):
        _nota(pdf, "Sin ruta asignada para este día.")

    mapa = _numeros_por_tienda(ruta.get("tiendas_detalle") if ruta else [])
    alto_primera = 0.0
    if visitas:
        primera = visitas[0]
        alto_primera = _medir_tarjeta(
            pdf, primera, mapa.get(primera.get("tienda"), ""),
            recibos.get(primera["id"], []),
            sucesos.get(primera["id"], []))["alto"]
    _seccion(pdf, f"Visitas y comprobantes ({len(visitas)})",
             alto_despues=alto_primera)
    if not visitas:
        _parrafo(pdf, "Sin visitas registradas ese día.", color=GRIS,
                 estilo="I")
    for v in visitas:
        _tarjeta_visita(pdf, v, mapa.get(v.get("tienda"), ""),
                        recibos.get(v["id"], []),
                        sucesos.get(v["id"], []))

    incidencias = []
    for v in visitas:
        incidencias.extend(db.listar_incidencias_de_visita(v["id"]))
    if incidencias:
        _seccion(pdf, f"Incidencias ({len(incidencias)})")
        _incidencias_del_dia(pdf, incidencias)

    gastos = db.listar_gastos(fecha, merch_id)
    if gastos:
        resumen_gastos = db.total_gastos(fecha, merch_id)
        _seccion(pdf, f"Gastos del día ({len(gastos)})")
        filas_gastos = []
        for g in gastos:
            monto = (f"${_texto_monto(g['monto'])}"
                     if g.get("monto") is not None else "pendiente")
            filas_gastos.append([g["concepto"], g.get("descripcion") or "",
                                 monto])
        _tabla(pdf, ["Concepto", "Detalle", "Monto"], filas_gastos,
               [42, 93, 40], ["L", "L", "R"])
        aviso_total = f"Total del día: ${_texto_monto(resumen_gastos['total'])}"
        if resumen_gastos["sin_monto"]:
            aviso_total += (f" · {resumen_gastos['sin_monto']} sin monto "
                            "(pendiente de confirmar)")
        _nota(pdf, aviso_total)

    eventos = db.listar_eventos_dia(fecha, merch_id)
    if eventos:
        _seccion(pdf, f"Eventos del día ({len(eventos)})")
        for e in eventos:
            texto = e["titulo"]
            if e.get("texto"):
                texto += f": {e['texto']}"
            _parrafo(pdf, texto)

    novedades = db.listar_novedades(fecha)
    if novedades:
        nombres = {u["id"]: u["nombre"] for u in db.listar_usuarios()}
        _seccion(pdf, f"Novedades del día ({len(novedades)})")
        for n in novedades:
            autor = nombres.get(n["usuario_id"], "?")
            tipo = ("Cambio de parada" if n["tipo"] == "cambio_parada"
                    else "Nota")
            linea = f"{tipo} ({autor})"
            if n.get("tienda"):
                linea += f" · {n['tienda']}"
            linea += f": {n['texto']}"
            _parrafo(pdf, linea)

    _seccion(pdf, "Totales", alto_despues=55)
    _totales_comprobantes(pdf, len(visitas), confirmadas)
    _totales_millas(pdf, millas)
    pendientes = db.contar_notas_pendientes(fecha, merch_id)
    if pendientes:
        _nota(pdf, f"Quedan {pendientes} nota(s) rápida(s) de ese día sin "
                   "clasificar.")
    _nota(pdf, "Generado automáticamente por el sistema de merchandising.")
    return bytes(pdf.output())


def resumen_periodo(merch_id: int, desde: str, hasta: str) -> list[dict]:
    """Un registro por día con actividad entre ``desde`` y ``hasta``.

    Devuelve dicts con: fecha, entrada, salida, minutos, visitas (lista),
    tiendas_detalle y abierta (True si hay entrada sin salida).
    """
    import datetime as _dt

    ini = _dt.date.fromisoformat(desde)
    fin = _dt.date.fromisoformat(hasta)
    if fin < ini:
        ini, fin = fin, ini
    filas = []
    fecha = ini
    while fecha <= fin:
        f = fecha.isoformat()
        with db._conexion() as con:
            marc = con.execute(
                "SELECT tipo, momento FROM marcajes WHERE usuario_id=? AND "
                "fecha=? ORDER BY momento", (merch_id, f)).fetchall()
        ruta = db.obtener_ruta_del_dia(merch_id, f)
        visitas = db.listar_visitas(ruta["id"]) if ruta else []
        entradas = [m["momento"] for m in marc if m["tipo"] == "in"]
        salidas = [m["momento"] for m in marc if m["tipo"] == "out"]
        if marc or visitas:
            filas.append({
                "fecha": f,
                "entrada": entradas[0] if entradas else None,
                "salida": salidas[-1] if salidas else None,
                "minutos": db.horas_trabajadas(merch_id, f),
                "visitas": visitas,
                "tiendas_detalle": (ruta or {}).get("tiendas_detalle") or [],
                "abierta": bool(entradas) and not salidas,
            })
        fecha += _dt.timedelta(days=1)
    return filas


def generar_reporte_periodo(merch_id: int, desde: str, hasta: str) -> bytes:
    """PDF del período: tarjetas, tabla por día, recorrido y visitas."""
    usuario = _usuario(merch_id)
    generado = _fecha_hora_generacion()
    filas = resumen_periodo(merch_id, desde, hasta)

    pdf = _Reporte(generado)
    pdf.add_page()
    _encabezado(
        pdf, "Reportería del período",
        f"Merchandiser: {usuario['nombre']} ({usuario['usuario']}) · "
        f"Período: {desde} a {hasta} · Generado: {generado}")

    if not filas:
        _parrafo(pdf, "Sin actividad registrada en este período.",
                 color=GRIS, estilo="I")
        return bytes(pdf.output())

    dias = []
    total_min = total_visitas = total_confirmadas = 0
    for fila in filas:
        millas = db.millas_del_dia(merch_id, fila["fecha"])
        recibos = db.recibos_por_visita([v["id"] for v in fila["visitas"]])
        sucesos = db.sucesos_por_visita([v["id"] for v in fila["visitas"]])
        confirmadas = sum(1 for v in fila["visitas"]
                          if recibos.get(v["id"]))
        dias.append({"fila": fila, "millas": millas, "recibos": recibos,
                     "sucesos": sucesos, "confirmadas": confirmadas})
        total_min += fila["minutos"]
        total_visitas += len(fila["visitas"])
        total_confirmadas += confirmadas

    _tarjetas(pdf, [
        (str(len(filas)), "Días con actividad"),
        (_horas_minutos(total_min), "Horas del período"),
        (str(total_visitas), "Tiendas visitadas"),
        (f"{total_confirmadas} de {total_visitas}",
         "Comprobantes confirmados"),
    ], por_fila=4)

    _seccion(pdf, "Resumen por día")
    tabla = []
    for d in dias:
        f = d["fila"]
        tabla.append([
            f["fecha"], _hora_corta(f["entrada"]),
            _hora_corta(f["salida"]) + (" *" if f["abierta"] else ""),
            _horas_minutos(f["minutos"]), str(len(f["visitas"])),
        ])
    _tabla(pdf, ["Día", "Entrada", "Salida", "Horas", "Tiendas"], tabla,
           [40, 30, 30, 45, 35], ["L", "L", "L", "L", "R"])
    _linea_valor(pdf, "Total del período",
                 f"{_horas_minutos(total_min)} · {total_visitas} tiendas "
                 f"visitadas · {len(filas)} "
                 f"{'día' if len(filas) == 1 else 'días'} con actividad")
    if any(f["abierta"] for f in filas):
        _nota(pdf, "* jornada sin clock out registrado")

    for d in dias:
        fila = d["fila"]
        if not fila["visitas"] and not d["millas"].get("llegadas"):
            continue
        mapa = _numeros_por_tienda(fila.get("tiendas_detalle"))
        alto_despues = 20.0
        if fila["visitas"]:
            primera = fila["visitas"][0]
            alto_despues += _medir_tarjeta(
                pdf, primera, mapa.get(primera.get("tienda"), ""),
                d["recibos"].get(primera["id"], []),
                d["sucesos"].get(primera["id"], []))["alto"]
        _seccion(pdf, fila["fecha"], alto_despues=alto_despues)
        _tabla_recorrido(pdf, d["millas"])
        if fila["visitas"]:
            pdf.ln(1.5)
            for v in fila["visitas"]:
                _tarjeta_visita(pdf, v, mapa.get(v.get("tienda"), ""),
                                d["recibos"].get(v["id"], []),
                                d["sucesos"].get(v["id"], []))
        else:
            _nota(pdf, "Día con actividad pero sin visitas registradas.")

    _seccion(pdf, "Totales", alto_despues=30)
    _totales_comprobantes(pdf, total_visitas, total_confirmadas)
    _nota(pdf, "Las millas calculadas de cada día provienen de la ruta de "
               "calle entre los puntos registrados. No reemplazan al "
               "odómetro del vehículo.")
    _nota(pdf, "Generado automáticamente por el sistema de merchandising.")
    return bytes(pdf.output())


# ------------------------------------------------ créditos de tienda
def _texto_monto(monto) -> str:
    """'$1,250.00' o '' cuando el recibo no trae monto."""
    if monto is None:
        return ""
    return f"${monto:,.2f}"


def _etiqueta_estado(estado: str) -> str:
    return db.ETIQUETAS_ESTADO_CREDITO.get(estado, estado)


def creditos_a_csv(creditos: list[dict]) -> bytes:
    """CSV del listado filtrado (UTF-8 con BOM: Excel muestra bien acentos)."""
    import csv

    salida = io.StringIO()
    campos = ["Fecha", "Tienda", "Recibo", "Motivo", "Cajas", "Monto",
              "Estado", "Descripcion", "Notas"]
    escritor = csv.DictWriter(salida, fieldnames=campos,
                              lineterminator="\r\n")
    escritor.writeheader()
    for c in creditos:
        escritor.writerow({
            "Fecha": c["fecha"],
            "Tienda": c["tienda"],
            "Recibo": c.get("numero_recibo") or "",
            "Motivo": c["motivo"],
            "Cajas": c["cajas"],
            "Monto": ("" if c.get("monto") is None
                      else f"{c['monto']:.2f}"),
            "Estado": _etiqueta_estado(c["estado"]),
            "Descripcion": c.get("descripcion") or "",
            "Notas": c.get("notas") or "",
        })
    return b"\xef\xbb\xbf" + salida.getvalue().encode("utf-8")


def generar_reporte_creditos(desde: str, hasta: str, estado: str = None,
                             tienda: str = None) -> bytes:
    """PDF de créditos del período: totales en tarjetas, tabla y fotos.

    El monto es opcional: si ningún recibo del período trae monto, no se
    muestra la columna ni el total en dinero (solo cajas).
    """
    creditos = db.listar_creditos(estado=estado, tienda=tienda,
                                  desde=desde, hasta=hasta)
    totales = db.totales_creditos(estado=estado, tienda=tienda,
                                  desde=desde, hasta=hasta)
    ordenados = sorted(creditos, key=lambda c: (c["fecha"], c["id"]))
    generado = _fecha_hora_generacion()

    pdf = _Reporte(generado)
    pdf.add_page()
    filtros = []
    if estado:
        filtros.append("estado: " + _etiqueta_estado(estado))
    if tienda:
        filtros.append("tienda: " + tienda)
    contexto = f"Período: {desde} a {hasta}"
    if filtros:
        contexto += " · " + " · ".join(filtros)
    contexto += f" · Generado: {generado}"
    _encabezado(pdf, "Reporte de créditos de tienda", contexto)

    tarjetas = [
        (str(totales["por_estado"].get("en_casa", 0)), "Cajas en casa"),
        (str(totales["por_estado"].get("entregado_glcd", 0)),
         "Entregadas a GLCD"),
        (str(totales["por_estado"].get("acreditado", 0)), "Acreditadas"),
        (str(totales["cajas_total"]), "Total de cajas"),
    ]
    if totales["hay_montos"]:
        tarjetas.append((_texto_monto(totales["monto_total"]),
                         "Total en dinero"))
    _tarjetas(pdf, tarjetas, por_fila=5 if len(tarjetas) == 5 else 4)
    if not totales["hay_montos"]:
        _nota(pdf, "Los recibos de este período no traen monto cargado: se "
                   "informan solo cajas.")

    n_creditos = len(ordenados)
    detalle_titulo = ("Detalle (1 crédito)" if n_creditos == 1
                      else f"Detalle ({n_creditos} créditos)")
    _seccion(pdf, detalle_titulo)
    if not ordenados:
        _parrafo(pdf, "Sin créditos en el período.", color=GRIS, estilo="I")
        return bytes(pdf.output())

    hay_montos = any(c.get("monto") is not None for c in ordenados)
    filas = []
    for c in ordenados:
        fila = [
            c["fecha"], c["tienda"], c.get("numero_recibo") or "-",
            c["motivo"], str(c["cajas"]),
        ]
        if hay_montos:
            fila.append(_texto_monto(c.get("monto")))
        filas.append(fila)
    titulos = ["Fecha", "Tienda", "Recibo", "Motivo", "Cajas"]
    anchos = [24, 62, 30, 24, 16]
    alinear = ["L", "L", "L", "L", "R"]
    if hay_montos:
        titulos.append("Monto")
        anchos.append(24)
        alinear.append("R")
    _tabla(pdf, titulos, filas, anchos, alinear)

    fotos_por_credito = db.fotos_por_credito([c["id"] for c in ordenados])
    if any(fotos_por_credito.get(c["id"]) for c in ordenados):
        _seccion(pdf, "Fotos de los recibos")
        for c in ordenados:
            lista = fotos_por_credito.get(c["id"]) or []
            if not lista:
                continue
            datos = _preparar_fotos_credito(lista)
            filas_fotos = _filas_fotos(datos)
            x_txt = MARGEN_IZQ
            ancho_int = ANCHO_UTIL
            alto = 6.5 + sum(max(max(f["h"], 12) for f in fila) + 6.5 + 2.5
                             for fila in filas_fotos)
            if pdf.get_y() + alto > pdf.h - MARGEN_INF:
                pdf.add_page()
            y0 = pdf.get_y()
            pdf.set_fill_color(*FONDO_TARJETA)
            pdf.rect(MARGEN_IZQ, y0, ANCHO_UTIL, alto, style="F")
            pdf.set_fill_color(*PRIMARIO)
            pdf.rect(MARGEN_IZQ, y0, BORDE_TARJETA, alto, style="F")
            pdf.set_xy(x_txt + 4, y0 + 1.5)
            pdf.set_font("helvetica", "B", 10)
            pdf.set_text_color(*TEXTO)
            pdf.cell(ancho_int - 8, 5.5,
                     _texto_seguro(f"{c['fecha']} · {c['tienda']} · "
                                   f"{c['cajas']} cajas"),
                     new_x="LMARGIN", new_y="NEXT")
            y = y0 + 7.5
            for fila in filas_fotos:
                alto_fila = max(max(f["h"], 12) for f in fila)
                x = x_txt + 5
                for foto in fila:
                    if foto["imagen"] is None:
                        pdf.set_draw_color(*GRIS)
                        pdf.rect(x, y, 45, 12, style="D")
                        pdf.set_xy(x + 2, y + 3.5)
                        pdf.set_font("helvetica", "I", 8)
                        pdf.set_text_color(*GRIS)
                        pdf.cell(42, 5, "foto no disponible")
                        pdf.set_text_color(*TEXTO)
                    else:
                        pdf.set_draw_color(*GRIS)
                        pdf.set_line_width(0.2)
                        pdf.rect(x - 1, y - 1, foto["w"] + 2, foto["h"] + 2,
                                 style="D")
                        try:
                            pdf.image(io.BytesIO(foto["imagen"]), x=x, y=y,
                                      w=foto["w"])
                        except Exception:
                            pdf.set_xy(x + 2, y + 3.5)
                            pdf.set_font("helvetica", "I", 8)
                            pdf.set_text_color(*GRIS)
                            pdf.cell(42, 5, "foto no disponible")
                            pdf.set_text_color(*TEXTO)
                        pdf.set_xy(x, y + foto["h"] + 1.5)
                        pdf.set_font("helvetica", "", 8)
                        pdf.set_text_color(*GRIS)
                        pdf.cell(foto["w"], 4,
                                 _texto_seguro(f"Foto {foto['orden']}"))
                        pdf.set_text_color(*TEXTO)
                    x += 85
                y += alto_fila + 6.5 + 2.5
            pdf.set_xy(MARGEN_IZQ, y0 + alto + 3.0)

    _seccion(pdf, "Totales", alto_despues=30)
    _linea_valor(pdf, "Total de cajas", str(totales["cajas_total"]))
    if totales["hay_montos"]:
        _linea_valor(pdf, "Total en dinero",
                     f"{_texto_monto(totales['monto_total'])} "
                     f"({totales['con_monto']} recibo(s) con monto)")
    _nota(pdf, "El monto es el que figura en el recibo de la tienda; puede "
               "faltar. Los totales suman cajas, no filas.")
    _nota(pdf, "Generado automáticamente por el sistema de merchandising.")
    return bytes(pdf.output())


def _preparar_fotos_credito(fotos: list) -> list:
    """Igual que _preparar_fotos pero para las fotos de crédito."""
    resultado = []
    for foto in fotos:
        orden = foto.get("orden", 1)
        datos = db.obtener_imagen_credito(foto["id"])
        imagen = (datos or {}).get("imagen")
        if not imagen:
            resultado.append({"orden": orden, "imagen": None, "w": 0,
                              "h": 0})
            continue
        try:
            with Image.open(io.BytesIO(imagen)) as img:
                ancho_px, alto_px = img.size
        except Exception:
            resultado.append({"orden": orden, "imagen": None, "w": 0,
                              "h": 0})
            continue
        ancho_mm = ANCHO_FOTO_RECIBO
        alto_mm = (ancho_mm * alto_px / ancho_px) if ancho_px else 0
        if alto_mm > ALTO_MAX_FOTO:
            ancho_mm = ancho_mm * ALTO_MAX_FOTO / alto_mm
            alto_mm = ALTO_MAX_FOTO
        resultado.append({"orden": orden, "imagen": imagen, "w": ancho_mm,
                          "h": alto_mm})
    return resultado
