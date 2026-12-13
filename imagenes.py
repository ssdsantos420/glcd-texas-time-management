"""imagenes.py — fotos: EXIF, compresión y protección de rutas.

  guardar_foto(bytes, subcarpeta) -> ruta relativa
  ruta_absoluta(rel) -> Path absoluto SOLO si queda dentro de MEDIA_DIR;
                       None si hay intento de path traversal.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps

import database as db

MEDIA_DIR = Path(os.environ.get("MERCH_MEDIA_DIR",
                                db.BASE_DIR / "media"))


def ruta_absoluta(rel: str):
    """Resuelve una ruta relativa DENTRO de media; bloquea traversal."""
    if not rel:
        return None
    base = MEDIA_DIR.resolve()
    p = (base / rel).resolve()
    if p != base and base not in p.parents:
        return None
    return p


def guardar_foto(datos: bytes, subcarpeta: str) -> str:
    """Endereza según EXIF, reduce a máx. 1600×1200 y comprime JPEG."""
    img = Image.open(io.BytesIO(datos))
    img = ImageOps.exif_transpose(img)
    img.thumbnail((1600, 1200))
    if img.mode != "RGB":
        img = img.convert("RGB")
    destino = MEDIA_DIR / subcarpeta
    destino.mkdir(parents=True, exist_ok=True)
    nombre = uuid4().hex + ".jpg"
    img.save(destino / nombre, "JPEG", quality=78, optimize=True)
    return f"{subcarpeta}/{nombre}"


# Comprobantes de entrega: viven dentro de la base, así que pesan.
ANCHO_RECIBO = 1000
CALIDAD_RECIBO = 75


def comprimir_recibo(datos: bytes, ancho_max: int = ANCHO_RECIBO,
                     calidad: int = CALIDAD_RECIBO) -> bytes:
    """Comprime el comprobante (JPEG) para guardarlo en la base.

    Ancho máximo 1000 px y calidad 75: la foto del teléfono pesa 3-5 MB y
    sin comprimir arruinaría la base y el PDF. Queda legible en pantalla y
    al imprimir (~60-120 KB por hoja). Si llega HEIC, Pillow necesita
    pillow-heif; sin él se levanta el error para avisar en pantalla.
    """
    img = Image.open(io.BytesIO(datos))
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    if img.width > ancho_max:
        alto = max(1, round(img.height * ancho_max / img.width))
        img = img.resize((ancho_max, alto), Image.LANCZOS)
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=calidad, optimize=True)
    return salida.getvalue()
