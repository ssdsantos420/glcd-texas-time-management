"""fechas.py — cálculo de rangos de fecha, sin dependencias.

Vive fuera de app.py a propósito: así se puede probar sin ejecutar la UI.
En app.py `datetime` es la CLASE (``from datetime import datetime,
timedelta``), por eso estos cálculos usan ``timedelta`` directamente.
"""
from __future__ import annotations

from datetime import date, timedelta

ATAJOS = ("Esta semana", "Semana pasada", "Últimos 7 días", "Elegir fechas")


def calcular_rango(atajo: str, hoy: date) -> tuple[date, date]:
    """Devuelve (desde, hasta) para los atajos de período.

    - "Esta semana": del lunes de esta semana hasta hoy (inclusive).
    - "Semana pasada": del lunes al domingo de la semana anterior, completa.
    - Cualquier otro valor ("Últimos 7 días" o desconocido): los últimos
      siete días contando hoy.
    """
    if atajo == "Esta semana":
        return hoy - timedelta(days=hoy.weekday()), hoy
    if atajo == "Semana pasada":
        lunes = hoy - timedelta(days=hoy.weekday() + 7)
        return lunes, lunes + timedelta(days=6)
    return hoy - timedelta(days=6), hoy
