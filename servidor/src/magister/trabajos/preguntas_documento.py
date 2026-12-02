"""El trabajo «preguntas_documento»: una pregunta con su respuesta de referencia por idea de un documento (ADR-0024).

Se pide la primera vez que se abre un documento en modo foco. Corta el texto en ideas (`fuentes/ideas.py`), pide al modelo
las preguntas en lotes (`material/foco_documento.py`) y las va guardando por lotes (`datos/preguntas_documento.py`): si
el trabajo se repite, solo hace las ideas que aún no tienen. Idempotente.
"""

import logging

from sqlalchemy import select

from magister.config import ajustes
from magister.datos import preguntas_documento as dp
from magister.datos.material import Trabajo
from magister.datos.sesion import nueva_sesion
from magister.fuentes.ideas import cortar_en_ideas
from magister.material import foco_documento as mat
from magister.material.generador import Cancelado
from magister.trabajos import cola

registro = logging.getLogger("magister.foco_documento")
TIPO = "preguntas_documento"


def clave(version_id: int) -> str:
    return cola.clave_idempotencia(tipo=TIPO, version=version_id)


async def pedir(version_id: int) -> int:
    """Pone el trabajo en la cola (si ya está, devuelve el mismo). Un trabajo fallido se vuelve a poner en cola, así que
    quien llama a esto en cada petición debe mirar antes `estado` (ver `api/rutas_foco_documento.py`)."""
    tid, _ = await cola.encolar(TIPO, None, None, {"version_id": version_id}, clave(version_id))
    return tid


async def estado(version_id: int) -> str | None:
    """El estado del trabajo de esta versión (pendiente, en_curso, hecho, fallido, cancelado) o None si nunca se pidió."""
    async with nueva_sesion() as s:
        return await s.scalar(select(Trabajo.estado).where(Trabajo.clave == clave(version_id)))


def ideas_con_pregunta(texto: str, titulo: str, etiqueta: str = "Parte") -> list:
    """Las ideas que llevan pregunta: las primeras `foco_preguntas_max`."""
    return cortar_en_ideas(texto, titulo, ajustes.foco_pagina, etiqueta)[: max(0, ajustes.foco_preguntas_max)]


async def idioma_de(texto: str) -> str:
    from magister.flujo import comun

    try:
        p = await comun.preferencias_tutor() or {}
    except Exception:  # noqa: BLE001  (sin preferencias, el español de partida)
        p = {}
    return comun.idioma_efectivo(p, texto[:1500])


async def ejecutar(trabajo_id: int, parametros: dict) -> None:
    vid = int(parametros["version_id"])
    v = await dp.version_de_documento(vid)
    if v is None:
        return  # el documento se borró mientras esperaba
    titulo, texto, _ = v
    idioma = await idioma_de(texto)
    ideas = ideas_con_pregunta(texto, titulo, "Part" if idioma == "en" else "Parte")
    hechas = set(await dp.de_version(vid))
    pendientes = [{"clave": i.clave, "titulo": i.titulo, "texto": i.texto} for i in ideas if i.clave not in hechas]
    lotes = mat.lotes(pendientes)
    await cola.fase(trabajo_id, "preguntas", 0, max(1, len(lotes)))
    for n, lote in enumerate(lotes, start=1):
        if await cola.cancelado(trabajo_id):
            raise Cancelado()
        preguntas = await mat.generar_preguntas(lote, idioma)
        await dp.guardar(vid, [(p.clave, p.enunciado.strip(), p.fantasma.strip()) for p in preguntas])
        await cola.fase(trabajo_id, "preguntas", n, len(lotes))
    registro.info("preguntas del documento %s: %s ideas", vid, len(ideas))
