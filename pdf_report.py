"""pdf_report.py — reporte diario en PDF (fpdf2).

generar_reporte_dia(merch_id, fecha) -> bytes PDF con tiendas, visitas,
minutos, incidencias (con fotos embebidas) y resumen del día.
"""
from __future__ import annotations

from fpdf import FPDF

import database as db
from imagenes import ruta_absoluta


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
    for fila in filas:
        if not fila["visitas"]:
            continue
        pdf.set_font("helvetica", "B", 10)
        pdf.cell(0, 7, f"{fila['fecha']}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)
        for v in fila["visitas"]:
            pdf.cell(0, 6,
                     f"  {v['tienda']} | {v['hora_inicio']}-{v['hora_fin']} "
                     f"({db.minutos_visita(v)} min) | {v['tipo']}",
                     new_x="LMARGIN", new_y="NEXT")
            if v["notas"]:
                pdf.multi_cell(0, 6, f"    Notas: {v['notas']}")
        pdf.ln(1)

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

    # Visitas
    visitas = db.listar_visitas(ruta["id"])
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, f"Visitas registradas: {len(visitas)}",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    for v in visitas:
        pdf.cell(0, 6,
                 f"  {v['tienda']} | {v['hora_inicio']}-{v['hora_fin']} "
                 f"({db.minutos_visita(v)} min) | {v['tipo']}",
                 new_x="LMARGIN", new_y="NEXT")
        if v["notas"]:
            pdf.multi_cell(0, 6, f"    Notas: {v['notas']}")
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

    pdf.ln(3)
    pdf.set_font("helvetica", "I", 9)
    pdf.cell(0, 6, "Generado automaticamente por el sistema de "
                   "merchandising.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
