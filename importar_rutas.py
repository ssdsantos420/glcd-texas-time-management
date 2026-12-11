"""importar_rutas.py — de un mensaje de ruta pegado a filas de tienda.

El Sr. Luis manda la ruta del día por WhatsApp como texto libre y
alguien la copiaba a mano. Este módulo la convierte en filas con las
claves que consume ``database.asignar_ruta_estructurada`` (numero,
direccion, accion, contacto). No guarda nada: la app precarga la
cuadrícula del admin y él revisa antes de guardar.

API pública
-----------
parsear_ruta(texto)           -> list[dict]        (sólo las tiendas)
parsear_ruta_completa(texto)  -> (list[dict], list[str])
                               (tiendas + líneas no reconocidas)

``parsear_ruta`` no inventa tiendas: la línea que no entiende la
descarta. ``parsear_ruta_completa`` devuelve además esas líneas crudas
(ya normalizadas) para que la app se las muestre al admin en un
``st.warning`` y él decida si las carga a mano.

Reglas de interpretación
------------------------
- Encabezados ("Ruta de Santiago (actualizada)"), líneas de adorno y
  líneas de comida/almuerzo se ignoran sin avisar: no son tiendas.
  Una línea SIN "#" que mencione comida o almuerzo se toma como pausa
  aunque parezca una tienda: en estas rutas la tienda siempre viene
  con numeral.
- Viñetas ("-", "•", "*"), numeración ("1.", "1)", "1\t", "2 -") y
  emojis iniciales se quitan antes de leer el resto de la línea.
- TIENDA EN DOS LÍNEAS: si una línea trae "#numero" pero todavía no
  trae dirección, se le pega la línea siguiente (y las siguientes) con
  una coma; el pegado se corta al encontrar la dirección, al tocar
  otra línea con "#numero" o al próximo ítem numerado.
- El número de tienda se reconoce sólo al principio y se guarda tal
  como viene, con numeral ("#6742"); un "#3693" nombrado a mitad de
  frase no convierte la línea en una tienda.
- DOS ÓRDENES DISTINTOS:
    "#6742 Negocio, 814 Sheldon Rd: tarea"  -> la dirección va antes
    "#7106 Negocio: 814 Sheldon Rd. tarea"  -> la dirección va después
  En el segundo caso, si lo que sigue a los dos puntos arranca con
  número de casa + calle + sufijo (St, Rd, Ave, Blvd, Hwy…) eso es la
  dirección y el resto de la oración es la acción.
- El nombre del negocio nunca queda como dirección: el primer tramo de
  la ubicación (pegado al número de tienda) es el nombre del local y
  se descarta; los tramos siguientes que no son dirección (la ciudad)
  se conservan, y las notas ("del lado de The Woodlands") pasan a la
  acción.
- Se quitan los rellenos iniciales "queda en", "está en", "en",
  "ubicada en", "localizada en" cuando encabezan la dirección.
- La acción es el texto que sigue a los dos puntos, sin el punto final
  que cierra la oración del mensaje.
- Una línea se acepta si tiene número de tienda o una dirección con
  número de calle; si no, va a "no reconocidas".
"""
from __future__ import annotations

import re

# Claves exactas que espera database.asignar_ruta_estructurada.
COLUMNAS = ("numero", "direccion", "accion", "contacto")

_ESPACIOS = re.compile(r"\s+")

# Emojis y símbolos decorativos que llegan pegados desde el celular.
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U0001F1E6-\U0001F1FF"
    "\u2190-\u21FF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF"
    "\uFE0F\u200D\u20E3]"
)
# Marcas de lista al principio de la línea: viñetas y numeración.
_MARCA_LISTA = re.compile(r"^(?:[-*•·–—]+\s*|\d{1,3}\s*[.)]\s*)+")
# "1\t#6742": numeración sin punto, separada por espacio.
_ORDEN_SIN_PUNTO = re.compile(r"^\d{1,3}\s+(?=#)")
# "2 - #6742": numeración separada por guion.
_ORDEN_CON_GUION = re.compile(r"^\d{1,3}\s*[-–—]\s*(?=#)")
# Línea de adorno: "-----", "====", "....".
_ADORNO = re.compile(r"^[-=*_~•·.\s]+$")
# Encabezados del mensaje: no son tiendas.
_ENCABEZADO = re.compile(
    r"^(?:rutas?|ruta\s+del\s+d[ií]a|tiendas|paradas|recorrido|"
    r"lista\s+de\s+(?:tiendas|paradas))\b", re.IGNORECASE)
# Palabras e íconos de comida: esas líneas no son tiendas.
_COMIDA = re.compile(
    r"\b(?:almuerzo|comida|comidas|desayuno|cena|refrigerio|snack|"
    r"break|descanso|pausa|comer|comemos)\b"
    r"|[\U0001F37D\U0001F374\U0001F96A\U0001F354\U0001F32E\U0001F355"
    r"\u2615\U0001F964\U0001F371\U0001F957]",
    re.IGNORECASE)
# Número de tienda: "#6742" al principio de la línea.
_NUMERO_TIENDA = re.compile(r"^#\s*(\d{1,6})(?!\d)")
# Separador entre la ubicación y la tarea a realizar.
_DOS_PUNTOS = re.compile(r"[:：]")
# Segmento que sólo trae el número de tienda: "#6742".
_SOLO_NUMERO = re.compile(r"^#\s*\d{1,6}$")
# Dirección: número de casa + calle.
_CASA_Y_CALLE = re.compile(r"^(\d{1,6})[A-Za-z]?\s+(\S.*)$")
# Primer número de casa dentro de un texto más largo.
_CASA_EN_TEXTO = re.compile(r"\d{1,6}[A-Za-z]?\s+\S.*")
# Fin de oración: ". " seguido de mayúscula, sin cortar abreviaturas
# como "110 E. Richey Road".
_FIN_ORACION = re.compile(r"(?<![A-Za-z])\.\s*(?=[A-ZÁÉÍÓÚÑ¿¡(])")
# Estado + código postal: cierra el bloque de dirección.
_ESTADO_ZIP = re.compile(r"^[A-Z]{2}\s+\d{5}(?:-\d{4})?$")
# Rellenos que encabezan la dirección: "queda en 9884 Highway 242".
_RELLENO = re.compile(
    r"^(?:(?:queda(?:n|ndo)?|est[aá](?:n)?|ubicad[oa]s?|localizad[oa]s?"
    r"|se\s+encuentra(?:n)?)\s+(?:en\s+|ubicad[oa]s?\s+en\s+)?"
    r"|en\s+(?=\d))",
    re.IGNORECASE)
# Sufijos de vía de EE. UU.: confirman que un tramo es la calle.
_SUFIJOS = frozenset({
    "st", "street", "rd", "road", "ave", "avenue", "blvd", "boulevard",
    "dr", "drive", "ln", "lane", "pkwy", "parkway", "hwy", "highway",
    "fwy", "freeway", "expy", "expressway", "way", "ct", "court", "pl",
    "place", "plz", "plaza", "cir", "circle", "trl", "trail", "loop",
    "sq", "square", "pass", "pike", "run", "bnd", "bend", "xing",
    "crossing", "ter", "terrace", "pt", "point", "tkpe", "tpke",
    "turnpike", "aly", "alley", "row",
})
# Cadenas y negocios típicos de estas rutas. Si el tramo las nombra es
# el nombre del local, no la dirección ni la ciudad.
_CADENAS = (
    "cvs", "walgreens", "walmart", "wal-mart", "sam's club", "sams club",
    "costco", "target", "kroger", "h-e-b", "heb", "fiesta", "randalls",
    "tom thumb", "dollar general", "dollar tree", "family dollar", "aldi",
    "trader joe", "trader joe's", "sprouts", "la michoacana", "michoacana",
    "food town", "foodtown", "supermercado", "supermarket", "supercenter",
    "market", "mercado", "farmacia", "pharmacy", "gas", "gasolinera",
    "shell", "chevron", "exxon", "valero", "circle k", "stripes",
    "7-eleven", "7 eleven", "buc-ee", "bucees", "kfc", "mcdonald",
    "burger king", "wendy", "subway", "starbucks", "dunkin",
    "panda express", "taco bell", "whataburger", "sonic",
    "jack in the box", "church's", "popeyes", "domino", "pizza hut",
    "little caesars", "cafe", "café", "restaurant", "restaurante",
    "taqueria", "panaderia", "panadería", "carniceria", "carnicería",
    "liquor", "liquors", "grill", "discount", "warehouse",
    "element", "elemnt", "holiday inn", "best western", "la quinta",
    "marriott", "hilton", "hampton inn", "motel", "suites",
)
_PATRON_CADENA = re.compile(
    r"(?<![a-záéíóúñü])(" + "|".join(
        re.escape(c) for c in sorted(_CADENAS, key=len, reverse=True))
    + r")(?![a-záéíóúñü])",
    re.IGNORECASE,
)
# Un tramo que arranca con estas palabras es una nota, no la ciudad.
_NOTA_INICIAL = frozenset({
    "de", "del", "al", "a", "cerca", "lado", "junto", "frente", "antes",
    "después", "despues", "si", "no", "y", "con", "sin", "para", "favor",
    "nota", "llamar", "revisar", "pedir", "entregar", "hablar", "ir",
    "queda", "está", "esta", "son", "hay", "entre", "por", "en",
})
# Palabras de tarea: si un tramo las trae, no es la ciudad.
_PALABRAS_ACCION = frozenset({
    "revisar", "revisión", "revision", "llamar", "check", "merchandising",
    "surtir", "pedir", "entregar", "reportar", "buscar", "retirar",
    "procesar", "visita", "faltantes", "orden", "crédito", "credito",
    "temprano", "tarde", "mediodía", "mediodia",
})


# ---------------------------------------------------------- helpers
def _normalizar(linea: str) -> str:
    """Espacios raros (NBSP, tabuladores) a un solo espacio."""
    return _ESPACIOS.sub(" ", linea.replace("\u00a0", " ")
                        .replace("\t", " ")).strip()


def _es_encabezado(linea: str) -> bool:
    return bool(_ENCABEZADO.match(linea))


def _es_linea_comida(payload: str) -> bool:
    return bool(_COMIDA.search(payload))


def _tiene_marca(linea: str) -> bool:
    """¿La línea arranca con viñeta o numeración de lista?"""
    t = _EMOJI.sub("", linea).strip()
    return bool(_MARCA_LISTA.match(t) or _ORDEN_SIN_PUNTO.match(t)
                or _ORDEN_CON_GUION.match(t))


def _quitar_marca(linea: str) -> str:
    """Quita emojis, viñetas y numeración de lista del principio."""
    t = _EMOJI.sub("", linea).strip()
    t = _MARCA_LISTA.sub("", t).strip()
    t = _ORDEN_SIN_PUNTO.sub("", t).strip()
    t = _ORDEN_CON_GUION.sub("", t).strip()
    return t


def _limpiar_tramo(tramo: str) -> str:
    """Normaliza un tramo separado por comas."""
    return _ESPACIOS.sub(" ", tramo).strip(" .;:()[]")


def _quitar_relleno(texto: str) -> str:
    """Quita "queda en", "está en", "en"… cuando encabezan la calle."""
    t = texto.strip()
    while True:
        nuevo = _RELLENO.sub("", t).strip(" ,;:–—")
        if nuevo == t:
            return t
        t = nuevo


def _extraer_numero(payload: str) -> tuple[str, str]:
    """Separa el número de tienda del resto de la línea."""
    m = _NUMERO_TIENDA.match(payload)
    if not m:
        return "", payload
    resto = payload[m.end():].lstrip(" ,;:-–—")
    return "#" + m.group(1), resto


def _separar_accion(resto: str) -> tuple[str, str]:
    """Corta por el primer dos puntos: ubicación | tarea."""
    m = _DOS_PUNTOS.search(resto)
    if not m:
        return resto, ""
    return resto[:m.start()], resto[m.end():]


def _es_direccion(segmento: str) -> bool:
    """True si el segmento empieza con número de casa y trae calle."""
    m = _CASA_Y_CALLE.match(segmento)
    if not m:
        return False
    calle = m.group(2).split()
    if not calle:
        return False
    if len(calle) >= 2:
        return True
    return calle[0].strip(".,").lower() in _SUFIJOS


def _tiene_sufijo_via(segmento: str) -> bool:
    """True si el segmento nombra un sufijo de vía (St, Rd, Hwy…)."""
    for palabra in segmento.split():
        if palabra.strip(".,").lower() in _SUFIJOS:
            return True
    return False


def _es_tramo_ciudad(tramo: str) -> bool:
    """True si el tramo parece la ciudad del bloque de dirección."""
    if not tramo or any(caracter.isdigit() for caracter in tramo):
        return False
    palabras = tramo.split()
    if not palabras or len(palabras) > 4:
        return False
    if not palabras[0][:1].isupper():
        return False
    if palabras[0].lower() in _NOTA_INICIAL:
        return False
    if _PATRON_CADENA.search(tramo):
        return False
    for palabra in palabras:
        if palabra.lower().strip(".,") in _PALABRAS_ACCION:
            return False
    return True


def _sin_primer_tramo(texto: str) -> str:
    """Descarta el nombre del negocio (primer tramo de la ubicación)."""
    tramos = [_limpiar_tramo(t) for t in texto.split(",")]
    tramos = [t for t in tramos if t]
    return ", ".join(tramos[1:])


def _unir(primero: str, segundo: str) -> str:
    """Une dos textos con coma, sin dejar signos repetidos."""
    a, b = primero.strip(), segundo.strip()
    if not a:
        return b
    if not b:
        return a
    return a.rstrip(" .,;") + ", " + b


def _limpiar_accion(parte: str) -> str:
    """Normaliza los espacios y quita el punto final del mensaje."""
    t = _ESPACIOS.sub(" ", parte).strip(" ,;–—")
    if t.endswith(".") and not t.endswith(".."):
        t = t[:-1].rstrip()
    return t


# ------------------------------------------------- dirección en texto
def _partir_direccion(texto: str, exigir_sufijo: bool = False
                      ) -> tuple[str, str, bool]:
    """Separa el bloque de dirección y devuelve (dir, sobrante, tiene).

    - La dirección es el tramo con número de casa + calle, más la
      ciudad y el estado+ZIP que vienen después.
    - Lo que sigue después de la dirección (una nota) es el sobrante.
    - Los tramos que vienen ANTES de la dirección se descartan salvo
      el primero, que es el nombre del negocio: los demás son la
      ciudad cuando la escriben antes de la calle.
    - ``exigir_sufijo`` se usa cuando la dirección aparece después de
      los dos puntos: así "2 cajas de té" no se confunde con una calle.
    """
    original = texto.strip()
    cabeza = _quitar_relleno(original)
    resto_oracion = ""
    fin = _FIN_ORACION.search(cabeza)
    if fin:
        resto_oracion = cabeza[fin.end():].strip()
        cabeza = cabeza[:fin.start()].strip()

    tramos = [_limpiar_tramo(t) for t in cabeza.split(",")]
    tramos = [t for t in tramos if t]
    indice = None
    for i, tramo in enumerate(tramos):
        if _es_direccion(tramo) and (not exigir_sufijo
                                     or _tiene_sufijo_via(tramo)):
            indice = i
            break
    if indice is None:
        # "CVS y Más 814 Sheldon Rd": la calle pegada al negocio.
        for i, tramo in enumerate(tramos):
            dentro = _CASA_EN_TEXTO.search(tramo)
            if dentro and _es_direccion(dentro.group(0)) and (
                    not exigir_sufijo or _tiene_sufijo_via(dentro.group(0))):
                tramos[i] = dentro.group(0).strip(" .;")
                indice = i
                break
    if indice is None:
        return "", original, False

    previos = tramos[:indice]
    if len(previos) > 1:
        previos = previos[1:]        # el primer tramo es el negocio
    else:
        previos = []
    aceptados = list(previos) + [tramos[indice]]
    sobrantes: list[str] = []
    for j in range(indice + 1, len(tramos)):
        tramo = tramos[j]
        if _ESTADO_ZIP.match(tramo):
            aceptados.append(tramo)
            sobrantes = tramos[j + 1:]
            break
        if _es_tramo_ciudad(tramo):
            aceptados.append(tramo)
            continue
        sobrantes = tramos[j:]
        break
    sobrante = _unir(", ".join(sobrantes), resto_oracion)
    return ", ".join(aceptados), sobrante, True


def _tiene_direccion_ya(item: str) -> bool:
    """¿El ítem acumulado ya trae una dirección? (corta el pegado)."""
    numero, resto = _extraer_numero(item)
    ubicacion, cola = _separar_accion(resto)
    if _partir_direccion(ubicacion)[2]:
        return True
    return _partir_direccion(cola, exigir_sufijo=True)[2]


# ------------------------------------------------- agrupar líneas
def _separador(item: str) -> str:
    """Con qué se pega la línea siguiente al ítem en construcción."""
    if item.rstrip().endswith(":"):
        return " "
    if _tiene_direccion_ya(item):
        return " "
    return ", "


def _agrupar_items(texto: str) -> list[str]:
    """Junta las líneas que pertenecen a la misma tienda.

    Una tienda partida en dos líneas ("#10638 Elemnt" y abajo
    "9410 Fuqua St: …") se une con una coma mientras no aparezca la
    dirección. El pegado se corta al encontrar la dirección, al tocar
    otra línea con "#numero" o al próximo ítem numerado.
    """
    items: list[str] = []
    actual: str | None = None
    for cruda in (texto or "").splitlines():
        linea = _normalizar(cruda)
        if not linea:
            if actual is not None:
                items.append(actual)
                actual = None
            continue
        if _ADORNO.match(linea) or _es_encabezado(linea):
            continue
        marcada = _tiene_marca(linea)
        payload = _quitar_marca(linea)
        if not payload:
            continue
        if not payload.startswith("#") and _es_linea_comida(payload):
            if actual is not None:
                items.append(actual)
                actual = None
            items.append(payload)
            continue
        continua = (
            actual is not None
            and bool(_NUMERO_TIENDA.match(actual))
            and not payload.startswith("#")
            and not _tiene_direccion_ya(actual)
            and (not marcada or _es_direccion(payload))
        )
        if continua:
            actual = actual.rstrip() + _separador(actual) + payload
            continue
        if actual is not None:
            items.append(actual)
        actual = payload
    if actual is not None:
        items.append(actual)
    return items


# ------------------------------------------------------- un ítem
def _analizar_item(payload: str) -> dict | None:
    """Convierte un ítem (ya unido) en fila; None si no es una tienda."""
    numero, resto = _extraer_numero(payload)
    ubicacion, cola = _separar_accion(resto)
    direccion, sobrante, tiene_ubicacion = _partir_direccion(ubicacion)
    tiene_cola = False
    sobrante_cola = ""
    if not tiene_ubicacion:
        # "…Negocio: 814 Sheldon Rd. tarea": la calle va después.
        direccion, sobrante_cola, tiene_cola = _partir_direccion(
            cola, exigir_sufijo=True)
    if tiene_ubicacion:
        accion = _unir(sobrante, cola)
    elif tiene_cola:
        accion = sobrante_cola
    else:
        direccion = ""
        accion = _unir(_sin_primer_tramo(ubicacion), cola)
    if not (numero or tiene_ubicacion or tiene_cola):
        return None
    return {
        "numero": numero,
        "direccion": direccion,
        "accion": _limpiar_accion(accion),
        "contacto": "",
    }


# ------------------------------------------------------------- API
def parsear_ruta_completa(texto: str) -> tuple[list[dict], list[str]]:
    """Devuelve (tiendas, líneas no reconocidas).

    Cada tienda es un dict con las claves numero / direccion / accion /
    contacto. Lo que no se puede interpretar no se inventa: se devuelve
    aparte, normalizado, para avisarle al admin.
    """
    tiendas: list[dict] = []
    no_reconocidas: list[str] = []
    for item in _agrupar_items(texto):
        if not _NUMERO_TIENDA.match(item) and _es_linea_comida(item):
            continue
        fila = _analizar_item(item)
        if fila is None:
            no_reconocidas.append(item)
        else:
            tiendas.append(fila)
    return tiendas, no_reconocidas


def parsear_ruta(texto: str) -> list[dict]:
    """Filas de tienda listas para asignar_ruta_estructurada.

    Las líneas que no se entienden se descartan en silencio; para verlas
    hay que usar ``parsear_ruta_completa``.
    """
    return parsear_ruta_completa(texto)[0]
