"""«Organiza mis papers por tema» (spec 2026-12-02): Haiku propone a qué tema va cada documento.

Una llamada (`temas_organizar`, tarea `extraer`) con la lista de temas que ya tienes y, por documento, su id, su título
y el comienzo de su texto, marcados como externos. El código comprueba que estén todos una vez, sin ids inventados y sin
más temas nuevos de la cuenta (`reglas`), y agrupa la salida en la propuesta de siempre (`a_propuesta`). No crea ni
mueve nada: eso lo hace `POST /api/temas/aplicar` cuando el alumno pulsa «Aplicar».
"""

from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from magister.cerebro.estructura import estructurar
from magister.cerebro.prompts import cargar
from magister.config import ajustes
from magister.datos.fuentes import Documento, Version
from magister.datos.modelos import Tema
from magister.datos.sesion import nueva_sesion
from magister.datos.temas import clave_tema
from magister.material.preferencias import IDIOMA_INGLES


class AsignacionTema(BaseModel):
    documento_id: int
    tema: str = Field(min_length=1, max_length=80)


class OrganizacionTemas(BaseModel):
    asignaciones: list[AsignacionTema]


class SinDocumentos(Exception):
    """No hay documentos que organizar (o todos tienen ya tema y no se pidió «todos»)."""


@dataclass(frozen=True)
class DocumentoAOrganizar:
    documento_id: int
    titulo: str
    comienzo: str
    tema: str | None = None  # el tema que ya tiene, si se organizan todos


async def documentos_a_organizar(todos: bool) -> list[DocumentoAOrganizar]:
    """Los documentos con alguna versión utilizable (ni en cuarentena ni retirada), del más antiguo al más nuevo: sin
    tema, o todos con `todos`. El comienzo sale de su última versión utilizable."""
    n = ajustes.temas_comienzo
    ultima = (select(Version.documento_id, func.substr(func.coalesce(Version.texto, ""), 1, n).label("comienzo"))
              .where(Version.estado.notin_(("cuarentena", "retirada")))
              .distinct(Version.documento_id).order_by(Version.documento_id, Version.id.desc()).subquery())
    consulta = (select(Documento.id, Documento.titulo, ultima.c.comienzo, Tema.nombre)
                .join(ultima, ultima.c.documento_id == Documento.id)
                .outerjoin(Tema, Tema.id == Documento.tema_id).order_by(Documento.id))
    if not todos:
        consulta = consulta.where(Documento.tema_id.is_(None))
    async with nueva_sesion() as s:
        filas = (await s.execute(consulta)).all()
    return [DocumentoAOrganizar(f[0], f[1], f[2] or "", f[3]) for f in filas]


def reglas(x: OrganizacionTemas, ids: list[int], existentes: set[str], max_nuevos: int) -> list[str]:
    """Lo que el modelo tiene que corregir: documentos que faltan, que no existen o repetidos, y demasiados temas nuevos."""
    vistos = [a.documento_id for a in x.asignaciones]
    errores = []
    if faltan := sorted(set(ids) - set(vistos)):
        errores.append(f"falta repartir estos documento_id: {faltan}")
    if sobran := sorted(set(vistos) - set(ids)):
        errores.append(f"estos documento_id no existen en la lista: {sobran}")
    if repetidos := sorted({i for i in vistos if vistos.count(i) > 1}):
        errores.append(f"estos documento_id salen más de una vez: {repetidos}")
    if vacios := sorted(a.documento_id for a in x.asignaciones if not clave_tema(a.tema)):
        errores.append(f"estos documento_id tienen el tema en blanco: {vacios}")
    nuevos = {clave_tema(a.tema) for a in x.asignaciones if clave_tema(a.tema)} - existentes
    if len(nuevos) > max_nuevos:
        errores.append(f"hay {len(nuevos)} temas nuevos y el máximo es {max_nuevos}: junta los parecidos o usa los que ya tiene")
    return errores


def a_propuesta(x: OrganizacionTemas, docs: list[DocumentoAOrganizar], existentes: dict[str, tuple[int, str]]) -> dict:
    """La propuesta de siempre (`temas_propuesta`): un tema por grupo, en el orden de los documentos; los temas que ya
    tienes, con su id y su nombre exacto."""
    tema_de = {a.documento_id: a.tema for a in x.asignaciones}
    grupos: dict[str, dict] = {}
    for d in docs:
        if d.documento_id not in tema_de:
            continue
        nombre = " ".join(tema_de[d.documento_id].split())
        k = clave_tema(nombre)
        if k not in grupos:
            tema_id, exacto = existentes.get(k, (None, nombre[:1].upper() + nombre[1:]))
            grupos[k] = {"nombre": exacto, "tema_id": tema_id, "documentos": []}
        grupos[k]["documentos"].append({"documento_id": d.documento_id, "titulo": d.titulo})
    return {"accion": "organizar", "temas": list(grupos.values()), "lecturas": []}


async def organizar(todos: bool, idioma: str) -> tuple[dict, int]:
    """La propuesta y cuántos documentos quedan fuera por el máximo (`MAGISTER_TEMAS_ORGANIZAR_MAX`)."""
    from magister.seguridad.entrada import marcar_externo, neutralizar_etiquetas

    todos_docs = await documentos_a_organizar(todos)
    if not todos_docs:
        raise SinDocumentos
    docs = todos_docs[: ajustes.temas_organizar_max]
    async with nueva_sesion() as s:
        existentes = {clave_tema(t.nombre): (t.id, t.nombre) for t in (await s.scalars(select(Tema).order_by(Tema.id))).all()}
    lista_temas = "\n".join(f"- {neutralizar_etiquetas(n)}" for _, n in existentes.values()) or "(ninguno)"
    bloques = "\n\n".join(
        f"documento_id: {d.documento_id}" + (f" (ahora en «{neutralizar_etiquetas(d.tema)}»)" if d.tema else "") + "\n"
        + marcar_externo(f"{d.titulo}\n{d.comienzo}", d.documento_id, "documento") for d in docs)
    p = cargar("temas_organizar")
    sistema = p.rellenar(temas=lista_temas, documentos=bloques, maximo_nuevos=ajustes.temas_nuevos_max,
                         idioma=IDIOMA_INGLES if idioma == "en" else "Los nombres de los temas nuevos, en español de España.")
    ids = [d.documento_id for d in docs]
    x = await estructurar(sistema, "Devuelve el reparto.", OrganizacionTemas,
                          reglas=lambda y: reglas(y, ids, set(existentes), ajustes.temas_nuevos_max), tarea="extraer")
    return a_propuesta(x, docs, existentes), len(todos_docs) - len(docs)
