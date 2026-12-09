"""Por dónde va cada versión mientras se lee: `cola`, `texto`, `troceando` y `vectores` (con hechos y total).

Vive en la memoria del proceso que indexa (el bucle de fondo corre dentro de la API): el chat lo pide con la versión y
lo enseña en vez de un «leyéndolo…» mudo. Si la API se reinicia, el trabajo vuelve a empezar y el avance con él; si
indexa la orden `magister indexar` (otro proceso), la API no lo ve y el chat dice lo de siempre. Lo tocan el bucle y
los hilos de `embeber`, de ahí el candado."""

import threading
import time
from typing import Literal

Etapa = Literal["cola", "texto", "troceando", "vectores"]

_avance: dict[int, dict] = {}
_candado = threading.Lock()


def marcar(version_id: int, etapa: Etapa, hechos: int | None = None, total: int | None = None) -> None:
    """Los segundos cuentan desde que empezó la etapa: avanzar dentro de ella no los reinicia (el ritmo sale de ahí)."""
    with _candado:
        previo = _avance.get(version_id)
        desde = previo["desde"] if previo and previo["etapa"] == etapa else time.monotonic()
        _avance[version_id] = {"etapa": etapa, "hechos": hechos, "total": total, "desde": desde}


def leer(version_id: int) -> dict | None:
    with _candado:
        a = _avance.get(version_id)
    if a is None:
        return None
    return {"etapa": a["etapa"], "hechos": a["hechos"], "total": a["total"],
            "segundos": round(time.monotonic() - a["desde"], 1)}


def quitar(version_id: int) -> None:
    with _candado:
        _avance.pop(version_id, None)
