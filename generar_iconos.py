"""Genera el ícono de la app para el teléfono y el manifiesto PWA.

El ícono usa el emblema GL sobre el azul de la marca, para que en la pantalla
de inicio se reconozca de un vistazo. Se generan los tamaños que piden Android
(192 y 512) y Apple (180). El manifiesto permite instalarla como aplicación.
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
AZUL = (13, 71, 161)          # color primario de la marca
AZUL_OSCURO = (9, 48, 110)
BLANCO = (255, 255, 255)


def _fuente(px: int):
    """Busca una fuente del sistema lo bastante grande; si no, usa la básica."""
    for nombre in ("arialbd.ttf", "arial.ttf", "segoeuib.ttf", "calibrib.ttf"):
        try:
            return ImageFont.truetype(nombre, px)
        except Exception:
            continue
    return ImageFont.load_default()


def dibujar_icono(lado: int, margen_seguro: bool = False) -> Image.Image:
    """Emblema GL sobre fondo azul con esquinas redondeadas."""
    escala = 4
    img = Image.new("RGBA", (lado * escala, lado * escala), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # esquinas redondeadas
    radio = int(lado * escala * 0.22)
    d.rounded_rectangle(
        [0, 0, lado * escala - 1, lado * escala - 1],
        radius=radio, fill=AZUL)
    # banda inferior más oscura para dar profundidad
    d.rounded_rectangle(
        [0, lado * escala * 0.72, lado * escala, lado * escala],
        radius=radio, fill=AZUL_OSCURO)
    d.rectangle(
        [0, lado * escala * 0.72, lado * escala, lado * escala * 0.86],
        fill=AZUL_OSCURO)

    texto = "GL"
    # si el ícono es "maskable", el contenido va más adentro
    factor = 0.40 if margen_seguro else 0.52
    px = int(lado * escala * factor)
    fuente = _fuente(px)
    caja = d.textbbox((0, 0), texto, font=fuente)
    ancho, alto = caja[2] - caja[0], caja[3] - caja[1]
    caixa_alta = int(lado * escala * (0.42 if margen_seguro else 0.44))
    x = (lado * escala - ancho) / 2 - caja[0]
    y = caixa_alta - alto / 2 - caja[1]
    d.text((x, y), texto, font=fuente, fill=BLANCO)

    # leyenda TEXAS
    fuente2 = _fuente(int(lado * escala * 0.085))
    caja2 = d.textbbox((0, 0), "TEXAS", font=fuente2)
    d.text(((lado * escala - (caja2[2] - caja2[0])) / 2 - caja2[0],
            lado * escala * 0.62), "TEXAS", font=fuente2,
           fill=(207, 216, 227))

    return img.resize((lado, lado), Image.LANCZOS)


def main() -> None:
    STATIC.mkdir(exist_ok=True)
    for lado, nombre in ((192, "icon-192.png"), (512, "icon-512.png"),
                         (180, "apple-touch-icon.png")):
        icono = dibujar_icono(lado)
        icono.save(STATIC / nombre, "PNG")
        print(f"  {nombre}: {lado}x{lado} px")
    # variante con margen de seguridad para Android (maskable)
    dibujar_icono(512, margen_seguro=True).save(STATIC / "icon-512-maskable.png",
                                                "PNG")
    print("  icon-512-maskable.png: 512x512 px")

    manifiesto = {
        "name": "GLCD TEXAS TIME MANAGEMENT",
        "short_name": "GLCD Texas",
        "description": "Control de jornada, rutas y comprobantes de entrega.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#FAF7F2",
        "theme_color": "#0D47A1",
        "lang": "es",
        "icons": [
            {"src": "app/static/icon-192.png", "sizes": "192x192",
             "type": "image/png", "purpose": "any"},
            {"src": "app/static/icon-512.png", "sizes": "512x512",
             "type": "image/png", "purpose": "any"},
            {"src": "app/static/icon-512-maskable.png", "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
        ],
    }
    (STATIC / "manifest.json").write_text(
        json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")
    print("  manifest.json escrito")


if __name__ == "__main__":
    main()
