"""nl_ligero.py — intérprete liviano de texto natural (Nivel 1).

Sin IA externa: reglas + catálogo. Convierte frases como
"gasolina 30 dolares en la I-35" en campos estructurados para precargar el
formulario. NUNCA guarda nada: solo propone, y la app pide confirmación.

Es deliberadamente conservador: si no entiende, devuelve None y la app
pide al usuario que complete a mano. Mejor no proponer que proponer mal.
"""
from __future__ import annotations

import re

_CONCEPTOS = {
    "gasolina": ("gasolina", "gas", "gasolina", "fuel", "nafta", "combustible"),
    "peaje": ("peaje", "toll", "toll road"),
    "comida": ("comida", "almuerzo", "cena", "desayuno", "lunch", "food",
               "comida", "restaurante", "restaurant", "desayuno"),
    "estacionamiento": ("estacionamiento", "parking", "parqueadero",
                        "parqueo", "valet"),
    "hotel": ("hotel", "motel", "alojamiento", "hospedaje", "airbnb"),
    "materiales": ("materiales", "material", "cajas", "empaque", "etiquetas",
                   "supplies", "insumos"),
    "miscelaneos": ("miscelaneos", "miscelaneo", "misc", "varios", "otros",
                    "otro", "other", "sundries"),
}

_MONTO = re.compile(
    r"\$?\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    r"\s*(?:dolares|dólares|dollars|usd|\bdlrs?\b|us\b)?",
    re.IGNORECASE)


def _normalizar(texto: str) -> str:
    t = texto.lower()
    t = t.replace("dólares", "dolares")
    return " ".join(t.split())


def _leer_monto(texto: str):
    """Devuelve (monto_float, texto_sin_el_monto) o (None, texto)."""
    m = _MONTO.search(texto)
    if not m:
        return None, texto
    crudo = m.group(1)
    if "," in crudo and "." in crudo:
        # 1.234,56: el último separador es decimal
        entero, decimal = crudo.rsplit(",", 1) if crudo.count(",") == 1 \
            else (crudo.replace(".", "").rsplit(",", 1)[0],
                  crudo.rsplit(",", 1)[1])
        entero = entero.replace(".", "").replace(",", "")
        try:
            valor = float(entero) + float("0." + decimal)
        except ValueError:
            return None, texto
    elif "," in crudo:
        partes = crudo.split(",")
        if len(partes) == 2 and len(partes[1]) in (1, 2):
            valor = float(partes[0]) + float("0." + partes[1])
        else:
            valor = float(crudo.replace(",", ""))
    else:
        valor = float(crudo)
    if valor <= 0:
        return None, texto
    limpio = texto[:m.start()] + " " + texto[m.end():]
    return round(valor, 2), " ".join(limpio.split())


def interpretar_gasto(texto: str):
    """Convierte una frase en {concepto, monto, descripcion} o None.

    Ejemplos que entiende:
      "gasolina 30 dolares en la I-35" -> gasolina, 30.0, "en la I-35"
      "peaje 3,75" -> peaje, 3.75, None
      "almuerzo con el gerente 12" -> comida, 12.0, "con el gerente"
    """
    if not texto or not texto.strip():
        return None
    normalizado = _normalizar(texto)
    concepto = None
    for candidato, palabras in _CONCEPTOS.items():
        for p in palabras:
            if re.search(rf"\b{p}\b", normalizado):
                concepto = candidato
                break
        if concepto:
            break
    monto, resto = _leer_monto(texto)
    # sacar las palabras del concepto y del monto para dejar la descripción
    resto_n = _normalizar(resto)
    if concepto:
        for p in _CONCEPTOS[concepto]:
            resto_n = re.sub(rf"\b{p}\b", " ", resto_n)
    resto_n = re.sub(r"\b(por|de|en|para|pago|gasto|gas|usd)\b", " ",
                     resto_n)
    resto_n = " ".join(resto_n.split())
    descripcion = resto_n or None
    if concepto is None and monto is None and not descripcion:
        return None
    if concepto is None:
        concepto = "otro"
    return {"concepto": concepto, "monto": monto, "descripcion": descripcion}


def interpretar_productos(texto: str, buscar):
    """Separa "6 te tadin, 10 vitamin c" en líneas {cantidad, texto}.

    ``buscar`` es una función (texto -> list[dict]) que devuelve las
    coincidencias del catálogo; este módulo no toca la base de datos.
    """
    if not texto or not texto.strip():
        return []
    lineas = []
    for parte in re.split(r"[,;]|\by\b|\be\b", texto):
        parte = parte.strip()
        if not parte:
            continue
        m = re.match(r"^(\d+)\s+(.+)$", parte)
        cantidad, nombre = (int(m.group(1)), m.group(2).strip()) if m \
            else (None, parte)
        lineas.append({"cantidad": cantidad, "texto": nombre,
                       "coincidencias": buscar(nombre)})
    return lineas
