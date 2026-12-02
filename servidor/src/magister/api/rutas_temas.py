"""Temas sin plan (spec 2026-12-02): aplicar la propuesta que hace el chat («haz un tema», «organiza mis papers»,
«repártemelos en el calendario») y mover un documento de tema desde Biblioteca. Quien aplica es el alumno con un botón;
el modelo solo propone."""

import logging
import re
from collections.abc import AsyncIterator
from datetime import date, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from magister.datos import temas as dt
from magister.datos.agenda import Evento
from magister.datos.fuentes import Documento, Version
from magister.datos.modelos import Tema
from magister.datos.sesion import nueva_sesion, sesion_por_peticion
from magister.flujo import temas as tm

rutas = APIRouter(prefix="/api")
registro = logging.getLogger("magister.api")


# ===== Lo que contesta el chat («haz un tema», «mételos en X») =====


async def documentos_adjuntos(adjuntos: list[int]) -> list[dict]:
    """Los documentos de lo adjuntado a la conversación ({documento_id, titulo}), en el orden en que se adjuntaron y sin
    repetir. Lo que está en cuarentena o retirado no se propone."""
    if not adjuntos:
        return []
    async with nueva_sesion() as s:
        filas = (await s.execute(select(Version.id, Documento.id, Documento.titulo, Version.estado).join(
            Documento, Documento.id == Version.documento_id).where(Version.id.in_(adjuntos)))).all()
    por_version = {f[0]: f for f in filas}
    salida, vistos = [], set()
    for v in adjuntos:
        f = por_version.get(v)
        if f is None or f[3] in ("cuarentena", "retirada") or f[1] in vistos:
            continue
        vistos.add(f[1])
        salida.append({"documento_id": f[1], "titulo": f[2]})
    return salida


async def tema_por_nombre(nombre: str) -> Tema | None:
    clave = dt.clave_tema(nombre)
    async with nueva_sesion() as s:
        return next((t for t in (await s.scalars(select(Tema).order_by(Tema.id))).all() if dt.clave_tema(t.nombre) == clave), None)


async def _organizar(pet: tm.PeticionTema, idioma: str) -> AsyncIterator[dict]:
    """«Organiza mis papers por tema»: una llamada a Haiku (`material/organizar_temas`). Si falla, se dice y el turno acaba
    bien; no se toca nada."""
    from magister.material import organizar_temas as org

    yield {"tipo": "fase", "nodo": "organizar"}
    try:
        propuesta, quedan = await org.organizar(pet.todos, idioma)
    except org.SinDocumentos:
        yield {"tipo": "delta", "t": tm.texto(idioma, "organizar_vacio_todos" if pet.todos else "organizar_vacio")}
        return
    except Exception:  # noqa: BLE001  (no es un fallo del turno: se dice y se sigue)
        registro.warning("no se pudo organizar por temas", exc_info=True)
        yield {"tipo": "delta", "t": tm.texto(idioma, "organizar_fallo")}
        return
    temas = propuesta["temas"]
    nuevos = sum(1 for t in temas if t["tema_id"] is None)
    frase = tm.texto(idioma, "organizar", temas=len(temas), docs=sum(len(t["documentos"]) for t in temas), nuevos=nuevos)
    if quedan:
        frase += tm.texto(idioma, "organizar_quedan", n=quedan)
    yield {"tipo": "delta", "t": frase}
    yield {"tipo": "temas_propuesta", **propuesta}


async def documentos_del_tema(tema_id: int) -> list[dict]:
    """Los documentos del tema con alguna versión utilizable, del más antiguo al más nuevo ({documento_id, titulo})."""
    async with nueva_sesion() as s:
        filas = (await s.execute(select(Documento.id, Documento.titulo).where(
            Documento.tema_id == tema_id, Documento.id.in_(select(Version.documento_id).where(
                Version.estado.notin_(("cuarentena", "retirada"))))).order_by(Documento.id))).all()
    return [{"documento_id": f[0], "titulo": f[1]} for f in filas]


async def caracteres_de(documento_ids: list[int]) -> dict[int, int]:
    """La longitud del texto de la última versión utilizable de cada documento (0 si aún no tiene texto)."""
    if not documento_ids:
        return {}
    async with nueva_sesion() as s:
        filas = (await s.execute(select(Version.documento_id, func.length(func.coalesce(Version.texto, "")))
                                 .where(Version.documento_id.in_(documento_ids), Version.estado.notin_(("cuarentena", "retirada")))
                                 .distinct(Version.documento_id).order_by(Version.documento_id, Version.id.desc()))).all()
    return {f[0]: int(f[1] or 0) for f in filas}


async def ya_en_la_agenda(desde: date) -> set[str]:
    """Los títulos que ya tienes en la agenda sin hacer desde ese día: no se vuelven a proponer."""
    async with nueva_sesion() as s:
        return set((await s.scalars(select(Evento.titulo).where(Evento.fecha >= desde, Evento.hecho.is_(False)))).all())


MAX_DOCUMENTOS_DEL_TEMA = 20


async def material_del_tema(mensaje: str) -> tuple[str, list[int]] | None:
    """«Hazme fichas del tema harness»: el nombre exacto del tema y las versiones de sus documentos (la última utilizable
    de cada uno, como mucho 20), para preparar el documento con ellas en vez de con lo adjuntado. None si el mensaje no
    nombra un tema que exista con documentos."""
    nombre = tm.tema_nombrado(mensaje)
    tema = await tema_por_nombre(nombre) if nombre else None
    if tema is None:
        return None
    async with nueva_sesion() as s:
        versiones = (await s.scalars(
            select(Version.id).join(Documento, Documento.id == Version.documento_id)
            .where(Documento.tema_id == tema.id, Version.estado.notin_(("cuarentena", "retirada")))
            .distinct(Version.documento_id).order_by(Version.documento_id, Version.id.desc()))).all()
    return (tema.nombre, list(versiones)[:MAX_DOCUMENTOS_DEL_TEMA]) if versiones else None


def hoy() -> date:
    return date.today()


@rutas.get("/temas/documentos")
async def pantalla_de_temas(s: AsyncSession = Depends(sesion_por_peticion)) -> dict:
    """Biblioteca › Temas: cada tema con sus documentos (la versión que abrir) y su próxima lectura; aparte, lo que no
    tiene tema (ADR-0026)."""
    return await dt.temas_con_sus_documentos(s, hoy())


async def temas_con_documentos() -> list[str]:
    async with nueva_sesion() as s:
        return list((await s.scalars(select(Tema.nombre).where(Tema.id.in_(select(Documento.tema_id))).order_by(Tema.id))).all())


def _sin_numero(titulo: str) -> str:
    return re.sub(r" \(\d+/\d+\)$", "", titulo)


async def _calendario(pet: tm.PeticionTema, adjuntos: list[int], idioma: str) -> AsyncIterator[dict]:
    """«Repártemelos en el calendario»: lo del tema nombrado o lo adjuntado, una lectura al día desde mañana
    (`plan/lecturas.repartir`). Sin nada de dónde sacarlo, se ofrecen los temas que tienen documentos."""
    from magister.api.rutas_conversaciones import hoy
    from magister.plan import lecturas as pl

    temas: list[dict] = []
    nombre_tema: str | None = None
    tema = await tema_por_nombre(pet.nombre) if pet.nombre else None
    if tema is not None:
        docs, nombre_tema = await documentos_del_tema(tema.id), tema.nombre
    else:
        docs = await documentos_adjuntos(adjuntos)
        if pet.nombre and docs:  # un tema que aún no existe: se crea al aplicar, con lo adjuntado
            nombre_tema = pet.nombre
            temas = [{"nombre": pet.nombre, "tema_id": None, "documentos": docs}]
    if not docs:
        if pet.nombre:
            yield {"tipo": "delta", "t": tm.texto(idioma, "calendario_sin_tema", nombre=pet.nombre)}
            return
        nombres = await temas_con_documentos()
        if not nombres:
            yield {"tipo": "delta", "t": tm.texto(idioma, "calendario_sin_nada")}
            return
        yield {"tipo": "delta", "t": tm.texto(idioma, "calendario_cual")}
        yield {"tipo": "opciones", "campo": "temas", "opciones": [
            {"valor": tm.texto(idioma, "calendario_pedido", nombre=n), "etiqueta": n} for n in nombres[:8]]}
        return
    manana = hoy() + timedelta(days=1)
    puestas = {_sin_numero(t) for t in await ya_en_la_agenda(manana)}
    pendientes = [d for d in docs if d["titulo"][:200] not in puestas]
    if not pendientes:
        yield {"tipo": "delta", "t": tm.texto(idioma, "calendario_ya")}
        return
    largos = await caracteres_de([d["documento_id"] for d in pendientes])
    hora = time.fromisoformat(pet.hora) if pet.hora else None
    repartidas = pl.repartir([pl.DocumentoALeer(d["documento_id"], d["titulo"], largos.get(d["documento_id"], 0), nombre_tema)
                              for d in pendientes], manana, hora)
    lecturas = [{"fecha": r.fecha.isoformat(), "hora": r.hora.strftime("%H:%M") if r.hora else None,
                 "documento_id": r.documento_id, "titulo": r.titulo, "tema": r.tema} for r in repartidas]
    frase = tm.texto(idioma, "calendario", n=len(lecturas), docs=len(pendientes), desde=_dia(repartidas[0].fecha, idioma),
                     hasta=_dia(repartidas[-1].fecha, idioma), hora=tm.texto(idioma, "a_las", hora=pet.hora) if pet.hora else "")
    if len(pendientes) < len(docs):
        frase += tm.texto(idioma, "calendario_saltados", n=len(docs) - len(pendientes))
    yield {"tipo": "delta", "t": frase}
    yield {"tipo": "temas_propuesta", "accion": "calendario", "temas": temas, "lecturas": lecturas}


_DIAS = {"es": ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"], "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}


def _dia(d: date, idioma: str) -> str:
    return f"{_DIAS['en' if idioma == 'en' else 'es'][d.weekday()]} {d.day}/{d.month}"


async def eventos_de_tema(pet: tm.PeticionTema, adjuntos: list[int], idioma: str) -> AsyncIterator[dict]:
    """La propuesta como eventos del chat: `delta` con la frase fija y `temas_propuesta` con lo que se aplicaría. No crea
    ni mueve nada: eso lo hace `POST /api/temas/aplicar` cuando pulsas «Aplicar»."""
    if pet.accion == "organizar":
        async for ev in _organizar(pet, idioma):
            yield ev
        return
    if pet.accion == "calendario":
        async for ev in _calendario(pet, adjuntos, idioma):
            yield ev
        return
    docs = await documentos_adjuntos(adjuntos)
    if pet.accion == "meter" and not docs:
        yield {"tipo": "delta", "t": tm.texto(idioma, "sin_adjuntos" if not adjuntos else "sin_texto")}
        return
    nombre = pet.nombre or tm.texto(idioma, "nuevo")
    existente = await tema_por_nombre(nombre) if pet.nombre else None
    tema = {"nombre": existente.nombre if existente else nombre, "tema_id": existente.id if existente else None, "documentos": docs}
    n = len(docs)
    if pet.accion == "crear" and existente is not None:
        frase = tm.texto(idioma, "crear_existe", nombre=tema["nombre"],
                         con_docs_existe=tm.texto(idioma, "con_docs_existe", n=n) if n else "")
    elif pet.accion == "crear":
        frase = tm.texto(idioma, "crear", nombre=tema["nombre"], con_docs=tm.texto(idioma, "con_docs", n=n) if n else "")
    else:
        frase = tm.texto(idioma, "meter", n=n, nombre=tema["nombre"], nuevo="" if existente else tm.texto(idioma, "meter_nuevo"))
    yield {"tipo": "delta", "t": frase}
    yield {"tipo": "temas_propuesta", "accion": pet.accion, "temas": [tema], "lecturas": []}


# ===== Las rutas =====


Id = Field(ge=1, le=2**63 - 1)


class DocumentoPropuesto(BaseModel):
    documento_id: int = Id
    titulo: str = ""  # solo para enseñarlo en la tarjeta; al aplicar manda el del documento


class TemaEntrada(BaseModel):
    nombre: str = Field("", max_length=200)
    tema_id: int | None = Field(None, ge=1, le=2**63 - 1)
    documentos: list[DocumentoPropuesto] = Field(default_factory=list, max_length=500)


class LecturaEntrada(BaseModel):
    fecha: date
    hora: time | None = None
    documento_id: int = Id
    titulo: str = ""
    tema: str | None = Field(None, max_length=200)


class Propuesta(BaseModel):
    accion: Literal["crear", "meter", "organizar", "calendario"] = "crear"
    temas: list[TemaEntrada] = Field(default_factory=list, max_length=50)
    lecturas: list[LecturaEntrada] = Field(default_factory=list, max_length=366)


class TemaDelDocumento(BaseModel):
    tema_id: int | None = Field(..., ge=1, le=2**63 - 1)


@rutas.post("/temas/aplicar")
async def aplicar(cuerpo: Propuesta, s: AsyncSession = Depends(sesion_por_peticion)) -> dict:
    temas = [dt.TemaPropuesto(t.nombre, t.tema_id, [d.documento_id for d in t.documentos]) for t in cuerpo.temas]
    lecturas = [dt.Lectura(x.fecha, x.documento_id, x.hora, x.tema) for x in cuerpo.lecturas]
    try:
        salida = await dt.aplicar(s, temas, lecturas)
        await s.commit()
    except dt.PropuestaInvalida as e:
        await s.rollback()
        raise HTTPException(422, str(e)) from None
    except IntegrityError:  # otro «Aplicar» creó el mismo tema a la vez: el segundo se repite y ya lo reutiliza
        await s.rollback()
        raise HTTPException(409, "ese tema se acaba de crear; vuelve a pulsar «Aplicar»") from None
    return salida


class OrganizarEntrada(BaseModel):
    todos: bool = False
    idioma: Literal["es", "en"] = "es"


@rutas.post("/temas/organizar")
async def organizar(cuerpo: OrganizarEntrada) -> dict:
    """La misma propuesta que «organiza mis papers por tema» en el chat, para el botón de Biblioteca. No aplica nada:
    `{"propuesta": {...} | null, "quedan": n}` (null si no hay documentos que organizar)."""
    from magister.material import organizar_temas as org

    try:
        propuesta, quedan = await org.organizar(cuerpo.todos, cuerpo.idioma)
    except org.SinDocumentos:
        return {"propuesta": None, "quedan": 0}
    except Exception as e:  # noqa: BLE001  (el modelo no contestó bien: se dice, no se rompe)
        registro.warning("no se pudo organizar por temas", exc_info=True)
        raise HTTPException(503, "no se ha podido proponer el reparto; inténtalo otra vez") from e
    return {"propuesta": propuesta, "quedan": quedan}


@rutas.put("/fuentes/documentos/{did}/tema")
async def mover(did: int, cuerpo: TemaDelDocumento, s: AsyncSession = Depends(sesion_por_peticion)) -> dict:
    try:
        await dt.mover_documento(s, did, cuerpo.tema_id)
    except dt.NoEncontrado as e:
        await s.rollback()
        raise HTTPException(404, str(e)) from None
    await s.commit()
    return {"id": did, "tema_id": cuerpo.tema_id}
