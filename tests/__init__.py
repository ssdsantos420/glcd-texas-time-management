"""tests/__init__.py

Configura una BD y una carpeta media TEMPORALES en os.environ ANTES de
que ningún módulo de la app (database.py / imagenes.py) se importe,
igual que hace smoke_test.py. La BD real data/merchandising.db y la
carpeta media/ del proyecto nunca se tocan.

Notas de entorno:
- database.py abre conexiones con ``with _conexion()`` (commit, sin close
  explícito); Python las cierra al recolectar el GC y emite un
  ResourceWarning por conexión. Es ruido conocido del código bajo prueba
  (no de estas pruebas), así que se filtra para mantener la salida limpia.
- El sandbox redirige tempfile al workspace (OneDrive) y mantiene un
  handle sobre la carpeta temporal hasta que el proceso termina, por lo
  que el borrado de la carpeta en atexit puede fallar dejándola vacía.
  Por eso cada ejecución elimina al ARRANQUE las carpetas merch_tests_*
  obsoletas de ejecuciones anteriores (umbral de 60 s para no tocar una
  ejecución concurrente).
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings(
    "ignore", category=ResourceWarning, message=r"unclosed database .*")

_PROYECTO = Path(__file__).resolve().parent.parent
_UMBRAL_SEG = 60

# --- limpia restos de ejecuciones anteriores de ESTA suite ---------------
for _d in _PROYECTO.glob("merch_tests_*"):
    try:
        if _d.is_dir() and (time.time() - _d.stat().st_mtime) > _UMBRAL_SEG:
            shutil.rmtree(_d, ignore_errors=True)
    except OSError:
        pass

_TMP = Path(tempfile.mkdtemp(prefix="merch_tests_"))
os.environ["MERCH_DB_PATH"] = str(_TMP / "test.db")
os.environ["MERCH_MEDIA_DIR"] = str(_TMP / "media")
os.environ.setdefault("APP_TZ", "America/Chicago")

# La suite corre SIEMPRE con SQLite, aunque en la máquina haya un
# DATABASE_URL en el entorno o en .env.local: estas pruebas escriben y
# borran datos y jamás deben tocar la base compartida de Supabase.
# El DATABASE_URL original se guarda para tests/test_postgres.py, que lo
# restaura y trabaja en un esquema temporal aparte.
_DATABASE_URL_ORIGINAL = os.environ.pop("DATABASE_URL", None)
os.environ["MERCH_FORZAR_SQLITE"] = "1"
# La suite NUNCA llama a OSRM: cada tramo usa el respaldo recto x1.3, así
# los tests son deterministas y no dependen de internet. Las pruebas del
# bloque 3.1 simulan el servicio con monkeypatch.
os.environ["MERCH_SIN_OSRM"] = "1"


def momento_relativo(delta_minutos: int = 0) -> str:
    """Un momento ISO de HOY, relativo a ``database.ahora()``.

    Las pruebas que mezclan marcajes insertados a mano con
    ``registrar_llegada``/``registrar_marcaje`` (que sellan el momento con
    ``ahora()``) NO pueden usar horas fijas tipo "08:00:00": si la suite se
    corre a las 00:05, ese clock in queda en el futuro y la llegada no
    encuentra punto anterior (el tramo sale ``sin_calcular`` y la suite que
    de día está verde falla de noche).

    ``delta_minutos`` negativo = antes de ahora (clock in), positivo =
    después (clock out). Se recorta al día de hoy: restar nunca cae en ayer
    (se usa 00:00:01) y sumar nunca cae en mañana (se usa 23:59:59), así
    los puntos siguen perteneciendo al día que la prueba pide.
    """
    from datetime import timedelta

    import database as _db

    ahora = _db.ahora()
    inicio = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    fin = ahora.replace(hour=23, minute=59, second=59, microsecond=999999)
    momento = ahora + timedelta(minutes=delta_minutos)
    momento = max(inicio + timedelta(seconds=1), min(momento, fin))
    return momento.isoformat()


def _limpiar() -> None:
    """Borra la carpeta temporal al salir (mejor esfuerzo).

    Primero fuerza gc.collect() para cerrar las conexiones sqlite que
    database.py deja abiertas y desbloquear test.db/-wal; el borrado de
    la propia carpeta puede fallar por el handle del sandbox y queda
    vacía, pero la próxima ejecución la elimina al arrancar.
    """
    import gc

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ResourceWarning)
        gc.collect()
    for _ in range(3):
        shutil.rmtree(_TMP, ignore_errors=True)
        if not _TMP.exists():
            return
        time.sleep(1)


atexit.register(_limpiar)
