"""Los documentos que el chat de Estudio libre prepara a petición («dame el PDF», «las fichas», «unas diapositivas») y el
borrador de proyecto («un proyecto paso a paso de esto»).

Dos mitades:
- Los atajos del chat (`atajo`, `eventos_del_atajo`): antes de llamar al tutor se mira el mensaje con una heurística sin modelo
  (`flujo/documentos.py`). Si pide un documento, se crea su fila, se pone en la cola (`trabajos/`) y el chat contesta al
  momento con una frase fija y un evento `documento` para que la burbuja enseñe el progreso y los botones. Si pide un
  proyecto, se redacta el borrador y sale el botón «Crear este proyecto» (que llama a `POST /api/proyectos`: el modelo
  nunca crea nada). Si es ambiguo, tres respuestas rápidas.
- Las rutas de los documentos: ver el estado (con el progreso del trabajo), listarlos, descargar cada fichero por id y nombre
  (nunca por ruta) y borrar.
"""

import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from magister.config import ajustes
from magister.datos import conversaciones as dc
from magister.datos import documentos_chat as dd
from magister.datos.sesion import nueva_sesion
from magister.flujo import comun
from magister.flujo import documentos as doc
from magister.flujo import temas as tm
from magister.flujo.intencion import pide_guardar, pide_plan
from magister.trabajos import cola

rutas = APIRouter(prefix="/api")
registro = logging.getLogger("magister.api")

# Las acciones de temas que contesta el chat (spec 2026-12-02); una nueva en `flujo/temas.py` no entra hasta añadirla aquí.
ACCIONES_DE_TEMAS = ("crear", "meter", "organizar", "calendario")


# ===== Los atajos del chat =====


def atajo(contenido: str, tipo_conversacion: str, voz: bool = False, llamada: bool = False,
          asesor: bool = False) -> doc.Peticion | tm.PeticionTema | None:
    """La petición de documento, de proyecto o de temas (spec 2026-12-02) que hay en el mensaje, o None si sigue su camino
    al tutor. Solo en Estudio libre y por escrito; quien pide un plan o dice «guárdalo» sigue por su flujo, salvo
    «repártemelos en el calendario», que habla de documentos y no de un plan (`flujo/temas.py` ya lo comprueba)."""
    if tipo_conversacion != "libre" or voz or llamada or asesor:
        return None
    tema = tm.detectar(contenido)
    if tema is not None and tema.accion in ACCIONES_DE_TEMAS and (tema.accion == "calendario" or not pide_plan(contenido)):
        return tema
    if pide_plan(contenido) or pide_guardar(contenido):
        return None
    pet = doc.detectar(contenido)
    if pet is not None:
        return pet
    # Un documento o un vídeo pedidos en la misma frase mandan sobre «en modo foco» (ya devolvieron arriba).
    if doc.pide_foco(contenido):
        return doc.Peticion("foco")
    return doc.Peticion("proyecto") if doc.pide_proyecto(contenido) else None


async def _idioma(contenido: str, turnos: list[dict]) -> str:
    """El idioma de los documentos: el de lo que escribe el alumno (este mensaje y los últimos) y, si no se reconoce, su
    preferencia (`flujo/comun.idioma_efectivo`)."""
    try:
        p = await comun.preferencias_tutor() or {}
    except Exception:  # noqa: BLE001  (sin preferencias, el español de partida)
        p = {}
    suyos = " ".join(t["contenido"] for t in turnos if t.get("rol") == "usuario")[-1500:]
    return comun.idioma_efectivo(p, f"{contenido} {suyos}")


def hay_de_donde_sacarlo(adjuntos: list[int], turnos: list[dict]) -> bool:
    """Documentos adjuntados o, al menos, algo que el tutor haya explicado."""
    return bool(adjuntos) or any(t.get("rol") == "tutor" and (t.get("contenido") or "").strip() for t in turnos)


MAX_DOCUMENTOS_FOCO = 5


async def _adjuntos_estudiables(adjuntos: list[int]) -> list[dict]:
    """Los adjuntos que se pueden abrir en modo foco ({version_id, titulo}), el más reciente primero: los que ya tienen
    texto y no están en cuarentena ni retirados."""
    from sqlalchemy import func, select

    from magister.datos.fuentes import Documento, Version

    async with nueva_sesion() as s:
        filas = (await s.execute(select(Version.id, Documento.titulo, Version.estado, func.length(Version.texto)).join(
            Documento, Documento.id == Version.documento_id).where(Version.id.in_(adjuntos)))).all()
    por_id = {f[0]: f for f in filas}
    return [{"version_id": v, "titulo": por_id[v][1]} for v in reversed(adjuntos)
            if v in por_id and por_id[v][2] not in ("cuarentena", "retirada") and (por_id[v][3] or 0) > 0][:MAX_DOCUMENTOS_FOCO]


async def eventos_del_atajo(cid: int, pet: doc.Peticion | tm.PeticionTema, contenido: str, turnos: list[dict],
                            adjuntos: list[int]) -> AsyncIterator[dict]:
    """Lo que contesta el chat a un atajo, como eventos del flujo normal: `delta` con la frase, y `documento`,
    `opciones`, `proyecto_borrador` o `temas_propuesta`. Nada de esto llama al tutor."""
    idioma = await _idioma(contenido, turnos)
    if isinstance(pet, tm.PeticionTema):
        from magister.api.rutas_temas import eventos_de_tema

        async for ev in eventos_de_tema(pet, adjuntos, idioma):
            yield ev
        return
    if pet.clase == "foco":
        # El modo foco (ADR-0024): sin modelo ni cola. Lo adjuntado, el más reciente primero, con un botón por documento.
        if not adjuntos:
            yield {"tipo": "delta", "t": doc.texto(idioma, "foco_sin_adjunto")}
            return
        docs = await _adjuntos_estudiables(adjuntos)
        if not docs:
            yield {"tipo": "delta", "t": doc.texto(idioma, "foco_sin_texto")}
            return
        if len(docs) == 1:
            yield {"tipo": "delta", "t": doc.texto(idioma, "foco_uno", titulo=docs[0]["titulo"])}
        else:
            yield {"tipo": "delta", "t": doc.texto(idioma, "foco_varios")}
        yield {"tipo": "foco_documento", "documentos": docs}
        return
    # «Hazme fichas del tema harness» (spec 2026-12-02): los documentos de ese tema mandan sobre lo adjuntado.
    del_tema = None
    if pet.clase in ("documento", "proyecto"):
        from magister.api.rutas_temas import material_del_tema

        del_tema = await material_del_tema(contenido)
    if del_tema is not None:
        adjuntos = del_tema[1]
    if not hay_de_donde_sacarlo(adjuntos, turnos):
        yield {"tipo": "delta", "t": doc.texto(idioma, "sin_contexto")}
        return
    nota_tema = tm.texto(idioma, "del_tema", n=len(adjuntos), nombre=del_tema[0]) if del_tema else ""
    if pet.clase == "ambiguo":
        yield {"tipo": "delta", "t": doc.texto(idioma, "ambiguo")}
        yield {"tipo": "opciones", **doc.opciones_de_tipos(idioma)}
        return
    if pet.clase == "documento":
        assert pet.tipo is not None
        from magister.trabajos import documento_chat as job

        doc_id = await dd.crear(cid, pet.tipo, contenido, idioma)
        try:
            await job.pedir(doc_id, pet.alcance, adjuntos if del_tema else None)
        except Exception:  # noqa: BLE001  (sin cola no hay documento: no se deja una fila colgada)
            await dd.borrar(doc_id)
            raise
        yield {"tipo": "delta", "t": doc.texto(idioma, "preparando", pet.tipo) + nota_tema}
        yield {"tipo": "documento", "documento": await ver_documento(doc_id)}
        return
    # Un proyecto: el borrador (nombre e idea) a partir de lo adjuntado y lo hablado; lo crea el alumno con el botón.
    from magister.material import documento_chat as mat
    from magister.trabajos import documento_chat as job

    yield {"tipo": "fase", "nodo": "proyecto"}
    try:
        buscador = job.buscador() if adjuntos else None
        contexto = await mat.reunir_contexto(buscador, adjuntos, turnos, contenido, pet.alcance, ajustes.documento_contexto_max)
        borrador = await mat.borrador_proyecto(contexto, contenido, idioma)
    except Exception:  # noqa: BLE001  (no es un fallo del turno: se dice y se sigue)
        registro.warning("no se pudo redactar el borrador del proyecto", exc_info=True)
        yield {"tipo": "delta", "t": doc.texto(idioma, "borrador_fallo")}
        return
    yield {"tipo": "delta", "t": doc.texto(idioma, "borrador", nombre=borrador.nombre, idea=borrador.idea)}
    yield {"tipo": "proyecto_borrador", "nombre": borrador.nombre, "idea": borrador.idea}


# ===== Las rutas =====


async def ver_documento(doc_id: int) -> dict:
    """El documento con su estado de ahora: si su trabajo falló o se canceló, «fallido»; y, mientras se hace, el progreso."""
    d = await dd.leer(doc_id)
    if d is None:
        raise HTTPException(404, "documento no encontrado")
    return await _con_progreso(d)


async def _con_progreso(d: dd.DocumentoChat) -> dict:
    s = dd.salida(d)
    if d.estado == "pendiente" and d.trabajo_id is not None:
        t = await cola.leer(d.trabajo_id)
        if t is None or t["estado"] in ("fallido", "cancelado"):
            s["estado"] = "fallido"
            s["error"] = (t or {}).get("error") or "cancelado"
        else:
            s["progreso"] = {"nodo": t["nodo"], "paso": t["paso"], "total": t["total"], "cola": t.get("cola")}
    return s


@rutas.get("/conversaciones/{cid}/documentos")
async def documentos_de_la_conversacion(cid: int) -> list[dict]:
    async with nueva_sesion() as s:
        if await dc.obtener_conversacion(s, cid) is None:
            raise HTTPException(404, "conversación no encontrada")
    return [await _con_progreso(d) for d in await dd.de_conversacion(cid)]


@rutas.get("/documentos")
async def listar_documentos() -> list[dict]:
    """Todos los documentos del chat, los últimos primero, con el título de la conversación de la que salen (Mis notas)."""
    salida = []
    async with nueva_sesion() as s:
        for d in await dd.todos():
            c = await dc.obtener_conversacion(s, d.conversacion_id)
            salida.append({**await _con_progreso(d), "origen": c.titulo if c else None})
    return salida


@rutas.get("/documentos/{doc_id}")
async def documento(doc_id: int) -> dict:
    return await ver_documento(doc_id)


@rutas.get("/documentos/{doc_id}/fichero/{nombre}")
async def fichero(doc_id: int, nombre: str) -> FileResponse:
    """Un fichero del documento por su id y su nombre («pdf», «html», «md», «json»). La ruta sale de la base y se comprueba que
    cae dentro de la carpeta del documento; lo que viene en la URL nunca forma parte de una ruta."""
    d = await dd.leer(doc_id)
    ruta = dd.ruta_de(d, nombre) if d is not None else None
    if d is None or ruta is None:
        raise HTTPException(404, "fichero no encontrado")
    base = " ".join((d.titulo or f"documento-{d.id}").split())[:80]
    if nombre == "html":
        # Se abre en la propia app o en otra pestaña; la CSP con el script en línea de Marp la pone `poner_sobre` (api/app.py).
        return FileResponse(ruta, media_type="text/html")
    if nombre == "json":  # el guion de un vídeo: no se descarga, lo lee el reproductor
        return FileResponse(ruta, media_type="application/json")
    return FileResponse(ruta, filename=f"{base}{ruta.suffix}")


@rutas.delete("/documentos/{doc_id}", status_code=204)
async def borrar_documento(doc_id: int) -> None:
    d = await dd.leer(doc_id)
    if d is None:
        raise HTTPException(404, "documento no encontrado")
    if d.trabajo_id is not None:
        await cola.cancelar(d.trabajo_id)
    await dd.borrar(doc_id)
