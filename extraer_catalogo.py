"""Extrae el catálogo GLCD del PDF de CVS Texas a un CSV semilla.

El PDF es una grilla de tarjetas por columna: en cada tarjeta, el nombre del
producto, su línea SKU y la presentación van en líneas separadas, con el
encabezado de categoría arriba de cada página. pypdfium2 da las cajas de cada
carácter, así que se agrupa por posición (bandas verticales y columnas) en vez
de por el texto plano, que sale desordenado.

Salida: catalogo_glcd.csv con columnas sku,nombre,presentacion,categoria.
"""
import re
import sys
from pathlib import Path

import pypdfium2 as pdfium

PDF = Path(r"D:\MisArchivos\Descargas\CVS Texas Catalogo.pdf")
SALIDA = Path(__file__).resolve().parent / "catalogo_glcd.csv"

CATEGORIAS = [
    "BABY CARE", "VITAMINS", "COLD REMEDIES", "DIGESTIVE HEALTH",
    "FIRST AID", "CHILDREN REMEDIES", "FOOT CARE", "DEODORANTS",
    "FACIAL CARE", "EXTERNAL PAIN", "PERSONAL CLEANSING", "HAND & BODY",
    "HAIR COLOR", "SHAVING NEEDS", "GROCERY", "FRAGRANCES", "HOUSEHOLDS",
]
CAT_NORM = {re.sub(r"[^A-Z]", "", c): c for c in CATEGORIAS}

TAMANO = re.compile(
    r"^\d+(\.\d+)?\s*(CAPSULES|TABLETS|TABS|FL\s?OZ|OZ|GUMMIES|COUNT|CT|"
    r"PACKS?|ML|G)$", re.IGNORECASE)
SKU = re.compile(r"^SKU[: ]*\d{6}$|^\d{6}$")
# nombres que en realidad son una presentación perdida ("4x3.1 OZ")
TAMANO_COMO_NOMBRE = re.compile(
    r"^\d+(\.\d+)?\s*(x\s*\d+(\.\d+)?\s*)?"
    r"(FL\s?OZ|OZ|CAPSULES|TABLETS|TABS|GUMMIES|COUNT|CT|ML|G|PACKS?)$",
    re.IGNORECASE)

DISCARDADOS: list[dict] = []


def lineas_de_pagina(pagina):
    tp = pagina.get_textpage()
    n = tp.count_chars()
    caracteres = []
    for i in range(n):
        b = tp.get_charbox(i)
        t = tp.get_text_range(index=i, count=1)
        if t and t.strip():
            caracteres.append((b, t))
    # agrupar por centro vertical (bandas de 3 unidades)
    lineas = []
    for b, t in caracteres:
        yc = (b[1] + b[3]) / 2
        for linea in lineas:
            if abs(linea[0] - yc) <= 3.0:
                linea[1].append((b[0], b[2], t))
                break
        else:
            lineas.append([yc, [(b[0], b[2], t)]])
    # partir cada línea en columnas (hueco mayor a 20 unidades) y meter espacios
    filas = []
    for yc, items in lineas:
        items.sort(key=lambda it: it[0])
        celdas = []
        celda = []
        anterior_x1 = None
        for x0, x1, t in items:
            if anterior_x1 is not None and x0 - anterior_x1 > 20:
                celdas.append(celda)
                celda = []
            elif anterior_x1 is not None and x0 - anterior_x1 > 2.5:
                celda.append((" ", 0, 0))
            celda.append((t, x0, x1))
            anterior_x1 = x1
        if celda:
            celdas.append(celda)
        for celda in celdas:
            texto = "".join(c[0] for c in celda).strip()
            if texto:
                filas.append((yc, celda[0][1], texto))
    filas.sort(key=lambda r: -r[0])
    return filas


def procesar_pagina(pagina, categoria):
    filas = lineas_de_pagina(pagina)
    # encabezado de categoría
    for _, _, texto in filas:
        norm = re.sub(r"[^A-Z]", "", texto).upper()
        if norm in CAT_NORM:
            categoria = CAT_NORM[norm]
            break
    # columnas: agrupar las filas por su x de inicio
    columnas = {0: [], 1: [], 2: []}
    for yc, x0, texto in filas:
        norm = re.sub(r"[^A-Z]", "", texto).upper()
        if norm in CAT_NORM:
            continue
        col = 0 if x0 < 180 else (1 if x0 < 350 else 2)
        columnas[col].append((yc, texto))

    productos = []
    for col, filas_col in columnas.items():
        filas_col.sort(key=lambda r: -r[0])
        i = 0
        while i < len(filas_col):
            yc, _ = filas_col[i]
            # una tarjeta: la fila actual más las que estén a <=90 unidades abajo
            grupo = [filas_col[i]]
            j = i + 1
            while j < len(filas_col) and abs(filas_col[j][0] - yc) <= 90:
                grupo.append(filas_col[j])
                j += 1
            sku, tam = None, None
            partes_nombre = []
            for _, texto in grupo:
                if SKU.match(texto):
                    sku = texto.replace("SKU", "").replace(":", "").strip()
                elif TAMANO.match(texto):
                    tam = texto
                else:
                    partes_nombre.append(texto)
            nombre = " ".join(partes_nombre).strip()
            # descartar tarjetas donde el "nombre" es en realidad un tamaño
            # perdido (p. ej. "4x3.1 OZ") o no hay nombre real
            if nombre and TAMANO_COMO_NOMBRE.match(nombre):
                DISCARDADOS.append({
                    "sku": sku or "", "texto": nombre,
                    "categoria": categoria or ""})
                nombre = ""
            if nombre or sku:
                productos.append({
                    "sku": sku or "",
                    "nombre": nombre,
                    "presentacion": tam or "",
                    "categoria": categoria or "",
                })
            i = j
    return productos, categoria


def main() -> int:
    pdf = pdfium.PdfDocument(str(PDF))
    todos = []
    categoria = ""
    for n in range(1, len(pdf)):  # saltear la tapa
        texto_crudo = (pdf[n].get_textpage().get_text_range() or "")
        if "Table of Contents" in texto_crudo:
            continue
        nuevos, categoria = procesar_pagina(pdf[n], categoria)
        todos.extend(nuevos)
        print(f"página {n + 1}: {len(nuevos)} productos | categoría: {categoria}")

    # deduplicar por sku conservando el primero (o por nombre si no hay sku)
    vistos = set()
    unicos = []
    for p in todos:
        clave = p["sku"] if p["sku"] else p["nombre"].lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        unicos.append(p)

    with open(SALIDA, "w", encoding="utf-8", newline="") as fh:
        import csv
        w = csv.writer(fh)
        w.writerow(["sku", "nombre", "presentacion", "categoria"])
        for p in unicos:
            w.writerow([p["sku"], p["nombre"], p["presentacion"], p["categoria"]])

    print(f"\ntotal extraídos: {len(todos)} | únicos: {len(unicos)}")
    print(f"CSV: {SALIDA}")
    print(f"\ndescartados (nombre era un tamaño): {len(DISCARDADOS)}")
    for d in DISCARDADOS[:10]:
        print("  ", d)
    sin_nombre = [p for p in unicos if not p["nombre"]]
    print(f"sin nombre (solo SKU): {len(sin_nombre)}")
    for p in sin_nombre[:10]:
        print("  ", p)
    print("\nmuestra:")
    for p in unicos[:12]:
        print("  ", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
