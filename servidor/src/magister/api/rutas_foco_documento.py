"""El modo foco sobre un documento cualquiera (ADR-0024): el texto literal de lo que subiste, idea a idea.

- `GET /api/foco/documento/{version_id}`: la misma forma que `GET /api/tutor/leccion/{material_id}`, para que el visor del
  foco no distinga. Cada apartado del documento es una idea con su texto tal cual (`fuentes/ideas.py`); la comprobación
  de cada idea sale de la tabla `preguntas_documento`, que se genera una vez en segundo plano (mientras, `preparando`).
- `POST /api/foco/documento/intentos`: corrige la respuesta con el texto de la idea y la respuesta de referencia. Misma
  forma de eventos que `/api/practica/intentos` (nota, delta, error), pero sin guardar intento ni tocar el repaso
  espaciado ni las tablas del plan.
- `POST /api/foco/documento/{version_id}/parrafo`: «No lo entiendo»: el documento, después tus otras fuentes, después la web.
- `POST /api/foco/documento/{version_id}/preguntas`: vuelve a pedir las preguntas si el trabajo falló.
"""

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field, field_validator

from magister.aprender import andamiajes
from magister.aprender.corrector import corregir, respuesta_delimitada
from magister.api.rutas_practica import MAX_RESPUESTA, _evento_nota, _limpiar, explicacion_fija
from magister.cerebro.modelo import ErrorModelo, Turno, generar
from magister.config import ajustes
from magister.datos import preguntas_documento as dp
from magister.fuentes import paginas as pg
from magister.fuentes.ideas import Idea, cortar_en_ideas
from magister.fuentes.ingesta import leer_crudo
from magister.material import foco_documento as mat
from magister.trabajos import preguntas_documento as job

rutas = APIRouter(prefix="/api/foco")
registro = logging.getLogger("magister.api")

ESTADOS_SIN_TEXTO = ("cuarentena", "retirada")


def id_pregunta(version_id: int, clave: str) -> str:
    """El id de una pregunta de documento, para el visor (no es el de una pregunta de plan: `/api/tutor/servir` no lo ve)."""
    return f"doc-{version_id}-{clave}"


async def _documento(version_id: int) -> tuple[str, str, str, list[Idea]]:
    """(título, texto, idioma, ideas) de la versión, o el error HTTP que toque."""
    v = await dp.version_de_documento(version_id)
    if v is None or v[2] in ESTADOS_SIN_TEXTO:
        raise HTTPException(404, "documento no encontrado")
    titulo, texto, _ = v
    if not texto.strip():
        raise HTTPException(422, "este documento aún no tiene texto (puede que se esté procesando)")
    idioma = await job.idioma_de(texto)
    ideas = cortar_en_ideas(texto, titulo, ajustes.foco_pagina, "Part" if idioma == "en" else "Parte")
    if not ideas:
        raise HTTPException(422, "no he encontrado texto que estudiar en este documento")
    return titulo, texto, idioma, ideas


# La maqueta de los últimos PDF abiertos, por la huella del fichero (no cambia nunca): pasar de página no la recalcula.
_maquetas: dict[str, list[pg.Pagina]] = {}
MAQUETAS_GUARDADAS = 8
ESCALAS = (1.0, 1.5, 2.0, 3.0)


async def _pdf(version_id: int) -> tuple[str, str, bytes | None]:
    """(título, huella, bytes del PDF), o bytes None si el documento no es un PDF; el error HTTP que toque si no se puede."""
    f = await dp.fichero_de_version(version_id)
    if f is None or f[1] in ESTADOS_SIN_TEXTO:
        raise HTTPException(404, "documento no encontrado")
    titulo, _estado, huella, tipo = f
    if tipo != "pdf":
        return titulo, huella, None
    try:
        crudo = await asyncio.to_thread(leer_crudo, huella)
    except OSError as e:
        raise HTTPException(404, "el fichero original ya no está guardado") from e
    return titulo, huella, crudo


@rutas.get("/documento/{version_id}/paginas")
async def paginas_para_leer(version_id: int) -> dict:
    """El PDF para leerlo encima de sus páginas (ADR-0027): por página, su proporción y sus bloques en orden de lectura,
    con su sitio en fracciones de la página (0 a 1). `pdf: false` si no es un PDF: entonces se lee el texto."""
    titulo, huella, crudo = await _pdf(version_id)
    if crudo is None:
        return {"version_id": version_id, "titulo": titulo, "pdf": False, "paginas": []}
    if huella not in _maquetas:
        try:
            maqueta = await asyncio.to_thread(pg.maqueta_pdf, crudo)
        except Exception as e:  # noqa: BLE001  (un PDF roto se lee como texto)
            registro.warning("no he podido maquetar el PDF de la versión %s: %s", version_id, e)
            return {"version_id": version_id, "titulo": titulo, "pdf": False, "paginas": []}
        while len(_maquetas) >= MAQUETAS_GUARDADAS:
            _maquetas.pop(next(iter(_maquetas)))
        _maquetas[huella] = maqueta
    r = lambda x: round(x, 4)  # noqa: E731
    return {
        "version_id": version_id, "titulo": titulo, "pdf": True,
        "paginas": [{"proporcion": r(p.alto / p.ancho), "bloques": [
            {"x": r(b.x0 / p.ancho), "y": r(b.y0 / p.alto), "ancho": r((b.x1 - b.x0) / p.ancho), "alto": r((b.y1 - b.y0) / p.alto),
             "tipo": b.tipo, "texto": b.texto} for b in p.bloques]} for p in _maquetas[huella]],
    }


@rutas.get("/documento/{version_id}/pagina/{n}")
async def pagina_para_leer(version_id: int, n: int, escala: float = 2.0) -> Response:
    """La página n (desde 1) como imagen, con sus diagramas. La escala se redondea a la permitida más cercana."""
    _titulo, _huella, crudo = await _pdf(version_id)
    if crudo is None:
        raise HTTPException(404, "este documento no es un PDF")
    cerca = min(ESCALAS, key=lambda e: abs(e - escala))
    try:
        png = await asyncio.to_thread(pg.pagina_png, crudo, n - 1, cerca)
    except IndexError as e:
        raise HTTPException(404, "esa página no existe") from e
    # La versión no cambia nunca (otra versión, otro id): el navegador puede guardarla.
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=604800, immutable"})


@rutas.get("/documento/{version_id}/texto")
async def texto_para_leer(version_id: int) -> dict:
    """El documento entero, tal cual, para leerlo seguido (ADR-0027): sin trocear en ideas ni pedir preguntas."""
    v = await dp.version_de_documento(version_id)
    if v is None or v[2] in ESTADOS_SIN_TEXTO:
        raise HTTPException(404, "documento no encontrado")
    titulo, texto, _ = v
    if not texto.strip():
        raise HTTPException(422, "este documento aún no tiene texto (puede que se esté procesando)")
    return {"version_id": version_id, "titulo": titulo, "texto": texto}


@rutas.get("/documento/{version_id}")
async def ver_documento(version_id: int) -> dict:
    titulo, _texto, _idioma, ideas = await _documento(version_id)
    preguntas = await dp.de_version(version_id)
    con_pregunta = {i.clave for i in ideas[: max(0, ajustes.foco_preguntas_max)]}
    faltan = con_pregunta - preguntas.keys()
    preparando = error = False
    if faltan:
        estado = await job.estado(version_id)
        if estado is None:
            await job.pedir(version_id)
            preparando = True
        elif estado in ("pendiente", "en_curso"):
            preparando = True
        elif estado in ("fallido", "cancelado"):
            error = True  # no se vuelve a pedir solo: cada vez que lo abres gastaría cuota; hay un botón para reintentar
    return {
        "plan_id": None, "leccion_clave": f"doc-{version_id}", "titulo": titulo, "tema": "",
        "definiciones": [], "formulas": [],
        "bloques": [{"clave": i.clave, "titulo": i.titulo, "texto": i.texto,
                     "pregunta": ({"pregunta_id": id_pregunta(version_id, i.clave), "enunciado": preguntas[i.clave]["enunciado"],
                                   "concepto_id": i.clave, "tipo": None} if i.clave in preguntas else None)} for i in ideas],
        "calentamiento": None,
        "documento": {"version_id": version_id},
        "preparando": preparando,
        "error_preguntas": error,
    }


@rutas.post("/documento/{version_id}/preguntas")
async def volver_a_pedir_preguntas(version_id: int) -> dict:
    await _documento(version_id)
    await job.pedir(version_id)
    return {"preparando": True}


class IntentoDocumento(BaseModel):
    version_id: int
    clave: str = Field(max_length=20)
    respuesta: str = Field(max_length=200_000)
    confianza: Literal[0.25, 0.5, 0.75, 0.95] | None = None
    latencia_ms: int | None = None

    @field_validator("respuesta")
    @classmethod
    def _recortar(cls, v: str) -> str:
        return v.strip()


async def _entrada_valida(cuerpo: IntentoDocumento) -> IntentoDocumento:
    """Antes de abrir el flujo (como `/api/practica/intentos`): una respuesta vacía o demasiado larga es un 422 con un
    motivo que se entiende, no un evento."""
    if not cuerpo.respuesta:
        raise HTTPException(422, "Escribe tu respuesta antes de enviarla (aunque sea a medias).")
    if len(cuerpo.respuesta) > MAX_RESPUESTA:
        raise HTTPException(422, "Tu respuesta es demasiado larga: resúmela en unas pocas líneas.")
    return cuerpo


@rutas.post("/documento/intentos", response_class=EventSourceResponse)
async def intentar(cuerpo: IntentoDocumento = Depends(_entrada_valida)) -> AsyncIterator[ServerSentEvent]:
    _titulo, _texto, _idioma, ideas = await _documento(cuerpo.version_id)
    idea = next((i for i in ideas if i.clave == cuerpo.clave), None)
    pregunta = await dp.una(cuerpo.version_id, cuerpo.clave)
    if idea is None or pregunta is None:
        yield ServerSentEvent(data={"detalle": "Esa pregunta todavía no está preparada o ya no existe."}, event="error")
        return
    try:
        c, _version = await corregir(pregunta.enunciado, pregunta.fantasma, [idea.texto[:8000]], cuerpo.respuesta)
    except Exception as e:  # noqa: BLE001
        yield ServerSentEvent(data={"detalle": f"no se pudo corregir: {e}"}, event="error")
        return
    yield _evento_nota(c.nota, {"ideas_ausentes": c.ideas_ausentes, "errores": [e.model_dump() for e in c.errores]})
    fija = explicacion_fija(c, pregunta.fantasma)
    if fija is not None:
        yield ServerSentEvent(data={"t": fija}, event="delta")
    else:
        from magister.flujo.comun import para_explicar

        molde = andamiajes.molde(c.tipo_error).format(
            pregunta=pregunta.enunciado, respuesta=respuesta_delimitada(cuerpo.respuesta), nota=c.nota,
            ideas_ausentes="; ".join(c.ideas_ausentes) or "nada",
            errores="; ".join(f"{e.afirmacion} ({e.por_que})" for e in c.errores) or "ninguno",
            extension=andamiajes.extension(cuerpo.confianza, c.nota))
        try:
            mio = await para_explicar()
            sistema = molde + f"\n\nRespuesta de referencia: {pregunta.fantasma}" + (
                f"\n\nCómo quiere el alumno que le expliques (lo ha ajustado él):\n{mio}" if mio else "")
            async for trozo in generar(sistema, [Turno("usuario", "Explícaselo.")]):
                yield ServerSentEvent(data={"t": _limpiar(trozo)}, event="delta")
        except ErrorModelo:
            pass
    yield ServerSentEvent(data={"intento_id": None, "proxima_fecha": None}, event="fin")


# ---- «No lo entiendo» ----


def construir_buscar_fuentes(version_id: int) -> mat.BuscarFuentes:
    """Busca en las demás fuentes del alumno (el mismo `BuscadorHibrido` y la misma regla de «hay fuentes» que el chat:
    el coseno, o el reranker, ADR-0018). Los trozos del propio documento no cuentan: ya se le dieron."""
    from magister.cerebro.contratos import Filtros
    from magister.fuentes.buscar import BuscadorHibrido

    async def buscar(consulta: str) -> list[dict]:
        r = await BuscadorHibrido().buscar(consulta, 8, Filtros(), None, consulta_original=consulta)
        if r.escalon(ajustes.umbral_fuentes, ajustes.umbral_reranker) == "nada":
            return []
        return [{"id": x.fragmento_id, "texto": x.texto, "titulo": x.documento_titulo, "tipo": x.fuente_tipo}
                for x in r.recuperados if x.version_id != version_id][:5]

    return buscar


def construir_buscar_web() -> mat.BuscarWeb:
    """La búsqueda web del research (`research.herramientas.Web`, la de `POST /api/research/libre`): título, dirección y
    extracto de cada resultado, sin descargar nada, sin anuncios ni espejos."""
    from magister.research.herramientas import canonica, descartar_url
    from magister.research.tareas import web_por_defecto

    async def buscar(consulta: str) -> list[dict]:
        salida = []
        for r in await web_por_defecto.buscar(consulta, 6):
            url = canonica(r.url)
            if descartar_url(url) is None and r.extracto.strip():
                salida.append({"titulo": r.titulo, "url": url, "extracto": r.extracto[:700]})
        return salida[:5]

    return buscar


def _plano(texto: str) -> str:
    return " ".join(texto.split()).lower()


def idea_del_parrafo(ideas: list[Idea], clave: str, parrafo: str) -> Idea | None:
    """La idea del párrafo. Con clave, esa (o None si no existe). Sin clave, la que contiene el párrafo; si ninguna lo
    contiene tal cual (un bloque de PDF trae los cortes de línea y los guiones de la página), la que comparte más
    palabras con él."""
    if clave:
        return next((i for i in ideas if i.clave == clave), None)
    if not ideas:
        return None
    p = _plano(parrafo)
    for i in ideas:
        if p[:200] in _plano(i.texto):
            return i
    palabras = set(re.findall(r"\w{4,}", p))
    return max(ideas, key=lambda i: len(palabras & set(re.findall(r"\w{4,}", _plano(i.texto)))))


class Parrafo(BaseModel):
    # Vacía desde el lector de documentos (lee por bloques de página, no por ideas): la idea se busca por el párrafo.
    clave: str = Field("", max_length=20)
    parrafo: str = Field(min_length=3, max_length=4000)
    accion: Literal["facil", "ejemplo", "porque", "clave", "codigo", "pregunta", "comprobar"]
    pregunta: str | None = Field(None, max_length=500)


@rutas.post("/documento/{version_id}/parrafo")
async def parrafo(version_id: int, cuerpo: Parrafo) -> dict:
    """La ayuda con un párrafo (la mascota, o «Explícame» de las dudas), con el documento primero y, si no basta, tus
    otras fuentes y la web. Devuelve `texto` y, para quien quiera enseñarlo, `origen` y `fuentes`."""
    from magister.material.estudio import PEDIDOS, _guardar, _leer

    if cuerpo.accion in ("pregunta", "comprobar") and not (cuerpo.pregunta or "").strip():
        raise HTTPException(400, "falta la pregunta")
    titulo, _texto, idioma, ideas = await _documento(version_id)
    idea = idea_del_parrafo(ideas, cuerpo.clave, cuerpo.parrafo)
    if idea is None:
        raise HTTPException(400, "ese apartado no existe")
    clave = f"foco_doc_{version_id}_{mat.huella(cuerpo.accion, cuerpo.parrafo)}"
    if cuerpo.accion not in ("pregunta", "comprobar"):
        hecho = await _leer(clave)
        if hecho and hecho.get("texto"):
            return hecho
    t0 = time.perf_counter()
    e = await mat.explicar_parrafo(
        titulo_idea=idea.titulo or titulo, apartado=idea.texto, parrafo=cuerpo.parrafo, accion=cuerpo.accion,
        pregunta=cuerpo.pregunta, alumno=await _alumno(), idioma=idioma, pedidos=PEDIDOS,
        buscar_fuentes=construir_buscar_fuentes(version_id), buscar_web=construir_buscar_web())
    salida = e.a_dict()
    registro.info("foco documento %s: explicación desde «%s» en %d ms", version_id, e.origen, int((time.perf_counter() - t0) * 1000))
    if cuerpo.accion not in ("pregunta", "comprobar") and e.origen != "nada":
        await _guardar(clave, salida)
    return salida


async def _alumno() -> str:
    """Quién lee: lo que dicen sus preferencias (sin plan no hay nivel ni objetivo de un tema)."""
    from magister.flujo.comun import preferencias_tutor

    try:
        p = await preferencias_tutor()
    except Exception:  # noqa: BLE001
        return "Adulto con formación, sin conocimientos previos del tema."
    partes = []
    if p.get("nivel") == "cero":
        partes.append("Quiere que le expliquen desde cero.")
    elif p.get("nivel") == "experto":
        partes.append("Tiene nivel avanzado en general.")
    partes += [f"Pide: {x}" for x in p.get("instrucciones") or []]
    return "\n".join(partes) or "Adulto con formación, sin conocimientos previos del tema."
