"""glcd_track.py — lectura del seguimiento de embarques de GLCD.

Solo lectura: la app de GLCD sirve una página con los datos incrustados en
``const D={...}`` (sin API JSON). Acá se baja, se parsea y se guarda en la
tabla ``embarques``. Nada se le envía de vuelta a GLCD.
"""
from __future__ import annotations

import json

import requests

import database as db

_USER_AGENT = ("Mozilla/5.0 (GLCD merch app; integración de solo lectura)")

# Estados que cuenta la página de GLCD (para filtros de la app).
ESTADOS_CONOCIDOS = ("Entregada", "Entrega parcial", "En camino",
                     "Excepción UPS", "Etiquetas listas", "Por enviar")


def extraer_filas(html: str) -> list[dict]:
    """Devuelve D.rows desde el HTML, tolerando cola JS en la línea."""
    for linea in html.splitlines():
        linea = linea.strip()
        if not linea.startswith("const D="):
            continue
        cuerpo = linea[len("const D="):].strip()
        if cuerpo.endswith(";"):
            cuerpo = cuerpo[:-1]
        try:
            datos = json.loads(cuerpo)
        except json.JSONDecodeError:
            corte = cuerpo.rfind("}")
            if corte < 0:
                raise
            datos = json.loads(cuerpo[:corte + 1])
        filas = datos.get("rows") or []
        return [f for f in filas if isinstance(f, dict)]
    raise ValueError("No se encontró 'const D=' en el HTML de GLCD.")


def sincronizar_embarques(url: str = None, timeout: int = 20) -> dict:
    """Baja la página, parsea y guarda. Devuelve el resumen del guardado.

    Levanta ValueError si falta la URL o no hay datos, y ConnectionError si
    la página no responde. Nunca rompe el resto de la app.
    """
    url = (url or db.configuracion("MERCH_GLCD_TRACK_URL") or "").strip()
    if not url:
        raise ValueError(
            "Falta MERCH_GLCD_TRACK_URL: configurala en .env.local o en los "
            "Secretos de Streamlit.")
    try:
        respuesta = requests.get(url, timeout=timeout,
                                 headers={"User-Agent": _USER_AGENT})
        respuesta.raise_for_status()
    except requests.RequestException as exc:
        raise ConnectionError(
            f"No se pudo leer la página de GLCD: {exc}") from exc
    # requests.text decodifica por el encabezado (ausente = Latin-1 y rompe
    # los acentos). La página es UTF-8: decodificar los bytes a mano.
    html = respuesta.content.decode("utf-8", errors="replace")
    filas = extraer_filas(html)
    if not filas:
        raise ValueError("La página de GLCD no trajo órdenes.")
    return db.guardar_embarques(filas, db.ahora().isoformat())
