"""Componente de cookie de sesión para "Recordar este dispositivo".

La cookie se llama ``glcd_sesion``. Acciones: leer (devuelve el token),
escribir (guarda el token con expiración en días) y borrar.
"""

import os

import streamlit.components.v1 as components

_component = components.declare_component(
    "cookies",
    path=os.path.join(os.path.dirname(os.path.abspath(__file__))),
)


def cookie_accion(accion: str, valor: str = None, dias: int = 30,
                  key: str = None):
    """Devuelve {'token': ...} al leer, o {'ok': True} al escribir/borrar."""
    return _component(accion=accion, valor=valor, dias=dias, key=key,
                      default=None)
