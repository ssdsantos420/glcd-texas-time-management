"""pdf_report.py - reporte diario en PDF (fpdf2).

generar_reporte_dia(merch_id, fecha) -> bytes PDF con tiendas, visitas,
minutos, incidencias (con fotos embebidas) y resumen del día.
"""
from __future__ import annotations

import io

from fpdf import FPDF

import database as db
from imagenes import ruta_absoluta

# Ancho (mm) de la foto del comprobante: media página de ancho útil.
ANCHO_FOTO_RECIBO = 80
VERDE_CONFIRMADA = (21, 128, 61)
GRIS_SIN_COMPROBANTE = (107, 114, 128)


def _hora_corta(momento: str | None) -> str:
    """'2026-12-08T15:10:20-06:00' -> '15:10'."""
    if not momento:
        return "--:--"
    return momento[11:16] if len(momento) >= 16 else momento


def _bloque_jornada(pdf: FPDF, merch_id: int, fecha: str) -> None:
    """Jornada del día según los marcajes de clock in/out (con GPS)."""
    with db._conexion() as con:
        filas = con.execute(
            "SELECT tipo, momento FROM marcajes WHERE usuario_id=? AND "
            "fecha=? ORDER BY momento", (merch_id, fecha)).fetchall()
    entradas = [f["momento"] for f in filas if f["tipo"] == "in"]
    salidas = [f["momento"] for f in filas if f["tipo"] == "out"]
    minutos = db.horas_trabajadas(merch_id, fecha)

    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, "Jornada", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    if not filas:
        pdf.cell(0, 7, "  Sin marcajes de entrada/salida registrados.",
                 new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        return

    pdf.cell(0, 7,
             f"  Entrada: {_hora_corta(entradas[0] if entradas else None)}"
             f"   |   Salida: {_hora_corta(salidas[-1] if salidas else None)}",
             new_x="LMARGIN", new_y="NEXT")
    horas, resto = divmod(int(round(minutos)), 60)
    pdf.cell(0, 7, f"  Horas trabajadas: {horas} h {resto:02d} min",
             new_x="LMARGIN", new_y="NEXT")
    if entradas and not salidas:
        pdf.set_font("helvetica", "I", 9)
        pdf.cell(0, 6, "  (jornada abierta: falta el clock out)",
                 new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)


def _bloque_recorrido(pdf: FPDF, millas: dict,
                      titulo: str = "Recorrido del dia") -> None:
    """Llegadas, tramos medidos por calle y las tres cifras del dia.

    El odometro declarado, si existe, es la cifra oficial; el calculado se
    muestra al lado. Nunca se presenta como odometro del vehiculo.
    """
    pdf.ln(2)
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, titulo, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    if not millas["tramos"]:
        pdf.cell(0, 6, "  Sin llegadas ni tramos para calcular.",
                 new_x="LMARGIN", new_y="NEXT")
        return
    pdf.set_font("helvetica", "", 9)
    for tramo in millas["tramos"]:
        etiqueta = db.ETIQUETAS_METODO.get(tramo["metodo"], "")
        aviso = "" if tramo["confiable"] else "  (poco confiable)"
        pdf.cell(0, 6,
                 f"  {tramo['hasta']}: {tramo['millas']:.1f} mi "
                 f"[{etiqueta}] -> acumulado {tramo['acumulado']:.1f} mi"
                 f"{aviso}", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("helvetica", "B", 10)
    pdf.cell(0, 7, "Cifras del dia:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    if millas.get("millas_declaradas") is not None:
        pdf.cell(0, 6,
                 f"  Millas declaradas (odometro): "
                 f"{millas['millas_declaradas']:.1f} mi  <- cifra oficial",
                 new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.cell(0, 6, "  Millas declaradas (odometro): sin declarar",
                 new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6,
             f"  Millas calculadas por calle: "
             f"{millas.get('millas_calle', 0.0):.1f} mi",
             new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6,
             f"  Tramo recto (referencia): "
             f"{millas.get('millas_recto', 0.0):.1f} mi",
             new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6,
             f"  Tramos estimados: {millas.get('tramos_estimados', 0)} "
             f"de {millas.get('tramos_total', len(millas['tramos']))} "
             f"({millas.get('millas_estimadas', 0.0):.1f} mi con respaldo)",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "B", 10)
    pdf.cell(0, 7,
             f"  Total oficial del dia: "
             f"{millas.get('millas_oficiales', 0.0):.1f} mi",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "I", 8)
    pdf.cell(0, 5, "Las millas calculadas provienen de la ruta de calle "
                   "entre los puntos registrados. No reemplazan al "
                   "odometro del vehiculo.", new_x="LMARGIN",
             new_y="NEXT")
    for aviso in millas["avisos"]:
        pdf.cell(0, 5, "  * " + aviso, new_x="LMARGIN", new_y="NEXT")
    if millas["sin_visita"]:
        pdf.set_font("helvetica", "B", 9)
        pdf.cell(0, 6, "Llegadas sin reporte:", new_x="LMARGIN",
                 new_y="NEXT")
        pdf.set_font("helvetica", "", 9)
        for llegada in millas["sin_visita"]:
            sin_gps = " (sin ubicacion)" if llegada["lat"] is None else ""
            pdf.cell(0, 5,
                     f"  {_hora_corta(llegada['momento'])} - llegada "
                     f"{llegada['orden']}{sin_gps}", new_x="LMARGIN",
                     new_y="NEXT")
    pdf.set_font("helvetica", "", 10)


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


def _texto_aviso(pdf: FPDF, texto: str) -> None:
    pdf.set_font("helvetica", "I", 9)
    pdf.cell(0, 6, "  " + texto, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)


def _bloque_recibos(pdf: FPDF, visita: dict, recibos: list[dict],
                    numero: str = "") -> bool:
    """Dibuja el comprobante de entrega de una visita.

    Devuelve True si la visita queda confirmada (tiene al menos un
    comprobante). Si una imagen no se puede leer, escribe "comprobante no
    disponible" y sigue: el PDF nunca falla por una foto rota.
    """
    tienda = visita.get("tienda") or "Tienda"
    numero_txt = f" ({numero})" if numero else ""
    hora = _hora_corta(visita.get("hora_inicio"))
    pdf.ln(1)
    pdf.set_font("helvetica", "B", 10)
    pdf.cell(0, 6, f"Comprobante de entrega - {tienda}{numero_txt} - "
                   f"check-in {hora}", new_x="LMARGIN", new_y="NEXT")
    confirmada = bool(recibos)
    if confirmada:
        pdf.set_text_color(*VERDE_CONFIRMADA)
        etiqueta = f"CONFIRMADA - {len(recibos)} comprobante(s)"
    else:
        pdf.set_text_color(*GRIS_SIN_COMPROBANTE)
        etiqueta = "SIN COMPROBANTE"
    pdf.cell(0, 6, etiqueta, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    for recibo in recibos:
        datos = db.obtener_imagen_recibo(recibo["id"])
        if not datos or not datos.get("imagen"):
            _texto_aviso(pdf, "comprobante no disponible")
            continue
        pdf.set_font("helvetica", "", 9)
        pdf.cell(0, 5, f"  Hoja {recibo.get('orden', 1)}",
                 new_x="LMARGIN", new_y="NEXT")
        try:
            pdf.image(io.BytesIO(datos["imagen"]), w=ANCHO_FOTO_RECIBO)
            pdf.ln(2)
        except Exception:
            # Imagen corrupta o formato que el PDF no entiende.
            _texto_aviso(pdf, "comprobante no disponible")
    return confirmada


def _resumen_recibos(pdf: FPDF, total: int, confirmadas: int) -> None:
    """Resumen final: visitas, confirmadas y sin comprobante."""
    sin_comprobante = max(0, total - confirmadas)
    pdf.ln(2)
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(0, 7, f"Comprobantes de entrega: {confirmadas} confirmadas | "
                   f"{sin_comprobante} sin comprobante | "
                   f"{total} visitas", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "I", 8)
    pdf.cell(0, 5, "Una visita cuenta como confirmada solo si tiene al "
                   "menos un comprobante.", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)


def resumen_periodo(merch_id: int, desde: str, hasta: str) -> list[dict]:
    """Un registro por día con actividad entre ``desde`` y ``hasta``.

    Devuelve dicts con: fecha, entrada, salida, minutos, tiendas (lista de
    visitas) y abierta (True si hay entrada sin salida). Es el origen único
    de la tabla en pantalla y del PDF del período.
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


def _tabla_periodo(pdf: FPDF, filas: list[dict]) -> None:
    """Tabla compacta: fecha, entrada, salida, horas, tiendas."""
    pdf.set_font("helvetica", "B", 10)
    anchos = (32, 22, 22, 22, 20)
    for ancho, titulo in zip(anchos, ("Dia", "Entrada", "Salida", "Horas",
                                      "Tiendas")):
        pdf.cell(ancho, 7, titulo, border="B")
    pdf.ln(7)
    pdf.set_font("helvetica", "", 10)
    for fila in filas:
        horas, resto = divmod(int(round(fila["minutos"])), 60)
        valores = (
            fila["fecha"],
            _hora_corta(fila["entrada"]),
            _hora_corta(fila["salida"]) + (" *" if fila["abierta"] else ""),
            f"{horas} h {resto:02d} m",
            str(len(fila["visitas"])),
        )
        for ancho, valor in zip(anchos, valores):
            pdf.cell(ancho, 6, valor)
        pdf.ln(6)


def generar_reporte_periodo(merch_id: int, desde: str, hasta: str) -> bytes:
    """PDF de actividad por rango de fechas (una fila por día con actividad).

    Incluye totales del período y el detalle de visitas de cada día.
    """
    with db._conexion() as con:
        usuario = con.execute(
            "SELECT * FROM usuarios WHERE id=?", (merch_id,)).fetchone()
    if usuario is None:
        usuario = {"nombre": "Desconocido", "usuario": "?"}
    filas = resumen_periodo(merch_id, desde, hasta)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 15)
    pdf.cell(0, 10, "Reporte de actividad", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 7, f"Merchandiser: {usuario['nombre']} "
                   f"({usuario['usuario']})", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 7, f"Periodo: {desde} a {hasta}", new_x="LMARGIN",
             new_y="NEXT")
    pdf.ln(3)

    if not filas:
        pdf.set_font("helvetica", "", 11)
        pdf.cell(0, 7, "Sin actividad registrada en este periodo.",
                 new_x="LMARGIN", new_y="NEXT")
        return bytes(pdf.output())

    total_min = sum(f["minutos"] for f in filas)
    total_tiendas = sum(len(f["visitas"]) for f in filas)
    horas, resto = divmod(int(round(total_min)), 60)

    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, "Resumen del periodo", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    _tabla_periodo(pdf, filas)
    pdf.ln(2)
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(0, 7, f"Total del periodo: {horas} h {resto:02d} min  |  "
                   f"{total_tiendas} tiendas visitadas  |  "
                   f"{len(filas)} dias con actividad",
             new_x="LMARGIN", new_y="NEXT")
    if any(f["abierta"] for f in filas):
        pdf.set_font("helvetica", "I", 9)
        pdf.cell(0, 6, "* jornada sin clock out registrado",
                 new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # Detalle de visitas por día
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, "Detalle de visitas", new_x="LMARGIN", new_y="NEXT")
    total_visitas = 0
    total_confirmadas = 0
    for fila in filas:
        if not fila["visitas"]:
            continue
        pdf.set_font("helvetica", "B", 10)
        pdf.cell(0, 7, f"{fila['fecha']}", new_x="LMARGIN", new_y="NEXT")
        millas_dia = db.millas_del_dia(merch_id, fila["fecha"])
        if millas_dia["tramos"] or millas_dia["llegadas"]:
            _bloque_recorrido(pdf, millas_dia,
                              f"Recorrido del {fila['fecha']}")
            pdf.ln(1)
        pdf.set_font("helvetica", "", 10)
        mapa = _numeros_por_tienda(fila.get("tiendas_detalle"))
        recibos = db.recibos_por_visita([v["id"] for v in fila["visitas"]])
        for v in fila["visitas"]:
            pdf.cell(0, 6,
                     f"  {v['tienda']} | {v['hora_inicio']}-{v['hora_fin']} "
                     f"({db.minutos_visita(v)} min) | {v['tipo']}",
                     new_x="LMARGIN", new_y="NEXT")
            if v["notas"]:
                pdf.multi_cell(0, 6, f"    Notas: {v['notas']}")
            total_visitas += 1
            if _bloque_recibos(pdf, v, recibos.get(v["id"], []),
                               mapa.get(v["tienda"], "")):
                total_confirmadas += 1
        pdf.ln(1)

    _resumen_recibos(pdf, total_visitas, total_confirmadas)

    pdf.ln(2)
    pdf.set_font("helvetica", "I", 9)
    pdf.cell(0, 6, "Generado automaticamente por el sistema de "
                   "merchandising.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def generar_reporte_dia(merch_id: int, fecha: str) -> bytes:
    with db._conexion() as con:
        usuario = con.execute(
            "SELECT * FROM usuarios WHERE id=?", (merch_id,)).fetchone()
    if usuario is None:
        usuario = {"nombre": "Desconocido", "usuario": "?"}
    ruta = db.obtener_ruta_del_dia(merch_id, fecha)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 15)
    pdf.cell(0, 10, "Reporte de merchandising", new_x="LMARGIN",
             new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 7, f"Merchandiser: {usuario['nombre']} "
                   f"({usuario['usuario']})", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 7, f"Fecha: {fecha}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Va antes del corte por "sin ruta": la jornada se registra igual.
    _bloque_jornada(pdf, merch_id, fecha)

    if ruta is None:
        pdf.cell(0, 7, "Sin ruta asignada para este día.",
                 new_x="LMARGIN", new_y="NEXT")
        return bytes(pdf.output())

    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, f"Ruta ({len(ruta['tiendas'])} tiendas):",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    detalle = ruta.get("tiendas_detalle") or []
    if detalle:
        for t in detalle:
            pdf.cell(0, 7,
                     f"  - {t['direccion'] or t['numero'] or 'Tienda'}",
                     new_x="LMARGIN", new_y="NEXT")
            if t["numero"]:
                pdf.cell(0, 6, f"      Numero: {t['numero']}",
                         new_x="LMARGIN", new_y="NEXT")
            if t["accion"]:
                pdf.multi_cell(0, 6, f"      Accion: {t['accion']}")
            if t["contacto"]:
                pdf.cell(0, 6, f"      Contacto: {t['contacto']}",
                         new_x="LMARGIN", new_y="NEXT")
    else:
        for t in ruta["tiendas"]:
            pdf.cell(0, 7, f"  - {t}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Recorrido del día (llegadas + millas estimadas)
    _bloque_recorrido(pdf, db.millas_del_dia(merch_id, fecha))
    pdf.ln(2)

    # Visitas
    visitas = db.listar_visitas(ruta["id"])
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, f"Visitas registradas: {len(visitas)}",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    mapa_numeros = _numeros_por_tienda(detalle)
    recibos = db.recibos_por_visita([v["id"] for v in visitas])
    confirmadas = 0
    for v in visitas:
        pdf.cell(0, 6,
                 f"  {v['tienda']} | {v['hora_inicio']}-{v['hora_fin']} "
                 f"({db.minutos_visita(v)} min) | {v['tipo']}",
                 new_x="LMARGIN", new_y="NEXT")
        if v["notas"]:
            pdf.multi_cell(0, 6, f"    Notas: {v['notas']}")
        if _bloque_recibos(pdf, v, recibos.get(v["id"], []),
                           mapa_numeros.get(v["tienda"], "")):
            confirmadas += 1
    pdf.ln(3)

    # Incidencias con fotos
    incidencias = []
    for v in visitas:
        incidencias.extend(db.listar_incidencias_de_visita(v["id"]))
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, f"Incidencias: {len(incidencias)}",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    for i in incidencias:
        estado = "Resuelta" if i["resuelta"] else "Pendiente"
        pdf.cell(0, 6,
                 f"  {i['sku']} | {i['tipo']} x{i['cantidad']} | {estado}",
                 new_x="LMARGIN", new_y="NEXT")
        if i["descripcion"]:
            pdf.multi_cell(0, 6, f"    {i['descripcion']}")
        if i["foto"]:
            p = ruta_absoluta(i["foto"])
            if p is not None and p.exists():
                pdf.image(str(p), w=45)
                pdf.ln(2)

    _resumen_recibos(pdf, len(visitas), confirmadas)

    pdf.ln(3)
    pdf.set_font("helvetica", "I", 9)
    pdf.cell(0, 6, "Generado automaticamente por el sistema de "
                   "merchandising.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


# ------------------------------------------------ créditos de tienda
def _texto_monto(monto) -> str:
    """'$1,250.00' o '' cuando el recibo no trae monto."""
    if monto is None:
        return ""
    return f"${monto:,.2f}"


def _etiqueta_estado(estado: str) -> str:
    return db.ETIQUETAS_ESTADO_CREDITO.get(estado, estado)


def _recortar(texto, largo: int) -> str:
    texto = str(texto or "")
    return texto if len(texto) <= largo else texto[:largo - 1] + "."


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


def _tabla_creditos(pdf: FPDF, creditos: list[dict]) -> None:
    """Tabla: fecha, tienda, recibo, motivo, cajas y monto (si hay)."""
    hay_montos = any(c.get("monto") is not None for c in creditos)
    anchos = [22, 48, 30, 24, 14]
    titulos = ["Fecha", "Tienda", "Recibo", "Motivo", "Cajas"]
    if hay_montos:
        anchos.append(22)
        titulos.append("Monto")
    pdf.set_font("helvetica", "B", 9)
    for ancho, titulo in zip(anchos, titulos):
        pdf.cell(ancho, 6, titulo)
    pdf.ln(6)
    pdf.set_font("helvetica", "", 9)
    for c in creditos:
        valores = [_recortar(c["fecha"], 10), _recortar(c["tienda"], 30),
                   _recortar(c.get("numero_recibo") or "-", 20),
                   _recortar(c["motivo"], 14), str(c["cajas"])]
        if hay_montos:
            valores.append(_texto_monto(c.get("monto")))
        for ancho, valor in zip(anchos, valores):
            pdf.cell(ancho, 6, valor)
        pdf.ln(6)


def generar_reporte_creditos(desde: str, hasta: str, estado: str = None,
                             tienda: str = None) -> bytes:
    """PDF de créditos del período: totales, tabla y fotos de los recibos.

    El monto es opcional: si ningún recibo del período trae monto, no se
    muestra la columna ni el total en dinero (solo cajas).
    """
    creditos = db.listar_creditos(estado=estado, tienda=tienda,
                                  desde=desde, hasta=hasta)
    totales = db.totales_creditos(estado=estado, tienda=tienda,
                                  desde=desde, hasta=hasta)
    ordenados = sorted(creditos, key=lambda c: (c["fecha"], c["id"]))

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 15)
    pdf.cell(0, 10, "Creditos de tienda", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 7, f"Periodo: {desde} a {hasta}", new_x="LMARGIN",
             new_y="NEXT")
    filtros = []
    if estado:
        filtros.append("estado: " + _etiqueta_estado(estado))
    if tienda:
        filtros.append("tienda: " + tienda)
    if filtros:
        pdf.cell(0, 7, "Filtros: " + " | ".join(filtros), new_x="LMARGIN",
                 new_y="NEXT")
    pdf.ln(2)

    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, "Totales por estado", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    for clave in db.ESTADOS_CREDITO:
        pdf.cell(0, 6,
                 f"  {_etiqueta_estado(clave)}: "
                 f"{totales['por_estado'].get(clave, 0)} cajas",
                 new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "B", 10)
    pdf.cell(0, 7, f"Total de cajas: {totales['cajas_total']}",
             new_x="LMARGIN", new_y="NEXT")
    if totales["hay_montos"]:
        pdf.cell(0, 7,
                 f"Total en dinero: {_texto_monto(totales['monto_total'])} "
                 f"({totales['con_monto']} recibo(s) con monto)",
                 new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font("helvetica", "I", 9)
        pdf.cell(0, 6, "Los recibos de este periodo no traen monto cargado: "
                       "se informan solo cajas.", new_x="LMARGIN",
                 new_y="NEXT")
    pdf.ln(3)

    if not ordenados:
        pdf.set_font("helvetica", "", 11)
        pdf.cell(0, 7, "Sin creditos en el periodo.", new_x="LMARGIN",
                 new_y="NEXT")
        return bytes(pdf.output())

    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, f"Detalle ({len(ordenados)} creditos)",
             new_x="LMARGIN", new_y="NEXT")
    _tabla_creditos(pdf, ordenados)
    pdf.ln(2)

    fotos = db.fotos_por_credito([c["id"] for c in ordenados])
    if any(fotos.get(c["id"]) for c in ordenados):
        pdf.set_font("helvetica", "B", 12)
        pdf.cell(0, 8, "Fotos de los recibos", new_x="LMARGIN",
                 new_y="NEXT")
        for c in ordenados:
            lista = fotos.get(c["id"]) or []
            if not lista:
                continue
            pdf.set_font("helvetica", "B", 10)
            pdf.cell(0, 6,
                     f"{c['fecha']} - {c['tienda']} ({c['cajas']} cajas)",
                     new_x="LMARGIN", new_y="NEXT")
            for foto in lista:
                datos = db.obtener_imagen_credito(foto["id"])
                if not datos or not datos.get("imagen"):
                    _texto_aviso(pdf, "foto no disponible")
                    continue
                pdf.set_font("helvetica", "", 9)
                pdf.cell(0, 5, f"  Foto {foto.get('orden', 1)}",
                         new_x="LMARGIN", new_y="NEXT")
                try:
                    pdf.image(io.BytesIO(datos["imagen"]),
                              w=ANCHO_FOTO_RECIBO)
                    pdf.ln(2)
                except Exception:
                    _texto_aviso(pdf, "foto no disponible")
        pdf.set_font("helvetica", "", 10)

    pdf.ln(2)
    pdf.set_font("helvetica", "B", 11)
    pie = f"Total de cajas: {totales['cajas_total']}"
    if totales["hay_montos"]:
        pie += f"  |  Total en dinero: {_texto_monto(totales['monto_total'])}"
    pdf.cell(0, 7, pie, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "I", 8)
    pdf.cell(0, 5, "El monto es el que figura en el recibo de la tienda; "
                   "puede faltar.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
