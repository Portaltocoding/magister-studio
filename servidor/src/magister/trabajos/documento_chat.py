"""El trabajo «documento_chat»: preparar el PDF de apuntes, las fichas, las diapositivas o el vídeo que se pidieron en el chat.

Lee de la base los documentos adjuntados a la conversación y su historial, junta el contexto con el `Buscador`
(inyectable en las pruebas con `buscador`), deja que el modelo escriba el contenido (`estructurar`) y el código monta y
pinta el formato en `<salidas>/chat/<id>/`. Es idempotente: repetirlo reescribe los mismos ficheros. Un fallo del modelo
(transitorio) sube al trabajador, que reintenta; sin material o sin fichero, el documento queda «fallido» con el motivo.
"""

import logging

from magister.cerebro.contratos import Buscador
from magister.config import ajustes
from magister.datos import documentos_chat as dd
from magister.datos.sesion import nueva_sesion
from magister.material import documento_chat as mat
from magister.material.generador import Cancelado
from magister.trabajos import cola

registro = logging.getLogger("magister.documento_chat")
TIPO = "documento_chat"


def buscador() -> Buscador:
    """El buscador de las fuentes (a este paquete sí le toca importar `fuentes`); en las pruebas se sustituye."""
    from magister.fuentes.buscar import BuscadorHibrido

    return BuscadorHibrido()


def clave(documento_id: int) -> str:
    return cola.clave_idempotencia(tipo=TIPO, documento=documento_id)


async def pedir(documento_id: int, alcance: str = "todo", versiones: list[int] | None = None) -> int:
    """Pone en la cola el documento y apunta el trabajo en su fila. Devuelve el id del trabajo. Con `versiones` (las de
    los documentos de un tema: «hazme fichas del tema harness», spec 2026-12-02), sale de ellas y no de lo adjuntado."""
    parametros: dict = {"documento_id": documento_id, "alcance": alcance}
    if versiones:
        parametros["versiones"] = [int(v) for v in versiones]
    tid, _ = await cola.encolar(TIPO, None, None, parametros, clave(documento_id))
    await dd.poner_trabajo(documento_id, tid)
    return tid


async def _conversacion(doc: dd.DocumentoChat) -> tuple[list[int], list[dict]]:
    """Los adjuntos (ids de versión) y la conversación hasta el mensaje en que se pidió el documento: lo que vino después
    (la frase fija con que contestó la app, lo que sigas hablando mientras se prepara) no es de lo que se pide."""
    from magister.datos import conversaciones as dc

    async with nueva_sesion() as s:
        c = await dc.obtener_conversacion(s, doc.conversacion_id)
        adjuntos = [int(x) for x in (c.adjuntos or [])] if c is not None else []
        filas = await dc.historial_completo(s, doc.conversacion_id)
    # El mensaje de la petición: el último tuyo con ese texto que se guardó antes de crear el documento.
    pedido = (doc.peticion or "").strip()
    del_pedido = [m.id for m in filas if m.rol == "usuario" and m.contenido.strip()[:4000] == pedido
                  and (doc.creado_en is None or m.creado_en <= doc.creado_en)]
    corte = max(del_pedido) if del_pedido else None
    turnos = [{"rol": m.rol, "contenido": m.contenido} for m in filas if corte is None or m.id <= corte]
    return adjuntos, turnos


async def ejecutar(trabajo_id: int, parametros: dict) -> None:
    doc = await dd.leer(int(parametros["documento_id"]))
    if doc is None:
        return  # la conversación (y con ella el documento) se borró mientras esperaba

    async def progreso(nodo: str, paso: int, total: int) -> None:
        await cola.fase(trabajo_id, nodo, paso, total)

    await progreso("contexto", 0, 3)
    adjuntos, turnos = await _conversacion(doc)
    if parametros.get("versiones"):
        adjuntos = [int(v) for v in parametros["versiones"]]
    contexto = await mat.reunir_contexto(buscador() if adjuntos else None, adjuntos, turnos, doc.peticion,
                                         parametros.get("alcance") or "todo", ajustes.documento_contexto_max)
    if await cola.cancelado(trabajo_id):
        raise Cancelado()
    try:
        r = await mat.generar(doc.tipo, contexto, doc.peticion, doc.idioma, dd.carpeta(doc.id), progreso)
    except mat.SinMaterial as e:
        await dd.actualizar(doc.id, estado="fallido", error="sin_material")  # la web lo traduce
        raise LookupError("No tengo de dónde sacar el documento: cuéntame el tema o adjunta el documento y vuelve a pedirlo.") from e
    if await cola.cancelado(trabajo_id):
        raise Cancelado()
    for a in r.avisos:
        await cola.aviso(trabajo_id, a.get("regla", "documento"), a.get("detalle", ""))
    if await dd.leer(doc.id) is None:  # se borró mientras se hacía: no queda nada suelto en el disco
        dd.borrar_ficheros(doc.id)
        return
    versiones = {**r.versiones, "entero": contexto.entero, "adjuntos": contexto.documentos}
    if r.error and not mat.SALIDAS_VALIDAS & set(r.ficheros):
        registro.warning("documento %s sin fichero: %s", doc.id, r.error)
        await dd.actualizar(doc.id, estado="fallido", titulo=r.titulo, versiones=versiones, error=r.error[:600])
        return
    await dd.actualizar(doc.id, estado="listo", titulo=r.titulo, ficheros=r.ficheros, versiones=versiones, error=None)
