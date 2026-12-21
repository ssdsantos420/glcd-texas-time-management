"""Componente de dictado por voz para Streamlit.

Usa la API de reconocimiento de voz del navegador (Chrome/Edge en Android,
Safari en iOS 14.1+). No manda audio a ningún servidor nuestro: lo procesa
el navegador y nos devuelve el texto transcrito.
"""

import os

import streamlit.components.v1 as components

_component = components.declare_component(
    "microfono",
    path=os.path.join(os.path.dirname(os.path.abspath(__file__))),
)


def transcribir_voz(idioma: str = "es-ES", key: str = None):
    """Devuelve {'texto': ...} o {'error': ...}, o None si no se usó."""
    return _component(idioma=idioma, key=key, default=None)
