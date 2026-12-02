"""Temas sin plan (spec 2026-12-02): aplicar lo que propone el chat o Biblioteca y mover un documento de tema.

Lo que llega es una propuesta: temas (nuevos o existentes) con sus documentos, y lecturas para la agenda. Se aplica
entera o nada, en la transacción de quien llama. Un tema nuevo que ya existe con otro uso de mayúsculas se reutiliza;
un documento o un tema que no existen, o un documento en dos temas a la vez, anulan la propuesta (`PropuestaInvalida`).
El título de cada lectura sale del documento, nunca de lo que diga la propuesta.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, time

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from magister.datos.agenda import Evento
from magister.datos.fuentes import Documento, Version
from magister.datos.modelos import Tema

NO_UTILIZABLE = ("cuarentena", "retirada")


class PropuestaInvalida(ValueError):
    pass


class NoEncontrado(LookupError):
    pass


@dataclass(frozen=True)
class TemaPropuesto:
    nombre: str
    tema_id: int | None = None
    documentos: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Lectura:
    fecha: date
    documento_id: int
    hora: time | None = None
    tema: str | None = None  # el nombre de un tema de la propuesta (o uno existente); sin él, el tema del documento


def clave_tema(nombre: str) -> str:
    """Cómo se comparan los nombres de tema: sin espacios de más y sin distinguir mayúsculas."""
    return " ".join(nombre.split()).casefold()


async def aplicar(s: AsyncSession, temas: list[TemaPropuesto], lecturas: list[Lectura]) -> dict:
    """Crea o reutiliza los temas, asigna los documentos y apunta las lecturas. Devuelve
    `{"temas": [{id, nombre, creado, documentos}], "lecturas": n}`."""
    vistos: set[int] = set()
    for t in temas:
        if not clave_tema(t.nombre) and t.tema_id is None:
            raise PropuestaInvalida("un tema sin nombre")
        repetidos = vistos.intersection(t.documentos)
        if repetidos or len(set(t.documentos)) != len(t.documentos):
            raise PropuestaInvalida(f"documentos en más de un tema: {sorted(repetidos) or t.documentos}")
        vistos.update(t.documentos)
    pedidos = vistos | {lec.documento_id for lec in lecturas}
    docs = {d.id: d for d in (await s.scalars(select(Documento).where(Documento.id.in_(pedidos)))).all()} if pedidos else {}
    if faltan := pedidos - docs.keys():
        raise PropuestaInvalida(f"documentos que no existen: {sorted(faltan)}")

    # Con dos temas que solo se distinguen en mayúsculas («Harness» y «harness»), manda el más antiguo, como en el chat.
    por_nombre: dict[str, Tema] = {}
    for existente in (await s.scalars(select(Tema).order_by(Tema.id))).all():
        por_nombre.setdefault(clave_tema(existente.nombre), existente)
    salida = []
    for t in temas:
        if t.tema_id is not None:
            tema = await s.get(Tema, t.tema_id)
            if tema is None:
                raise PropuestaInvalida(f"el tema {t.tema_id} no existe")
            creado = False
        else:
            tema = por_nombre.get(clave_tema(t.nombre))
            creado = tema is None
            if tema is None:
                tema = Tema(nombre=" ".join(t.nombre.replace("\x00", " ").split())[:200])
                s.add(tema)
                await s.flush()
        por_nombre[clave_tema(t.nombre)] = tema
        por_nombre.setdefault(clave_tema(tema.nombre), tema)
        if t.documentos:
            await s.execute(update(Documento).where(Documento.id.in_(t.documentos)).values(tema_id=tema.id))
            for did in t.documentos:
                docs[did].tema_id = tema.id
        salida.append({"id": tema.id, "nombre": tema.nombre, "creado": creado, "documentos": len(t.documentos)})

    # Un documento que ocupa varios días sale numerado: «ReAct (1/2)», «ReAct (2/2)».
    # Aplicar dos veces la misma propuesta (doble clic, o la tarjeta que vuelve al recargar) no duplica la agenda: lo que
    # ya está ese día, con ese título y sin hacer, se salta.
    total = Counter(lec.documento_id for lec in lecturas)
    llevadas: Counter[int] = Counter()
    fechas = {lec.fecha for lec in lecturas}
    ya = set((await s.execute(select(Evento.fecha, Evento.titulo).where(Evento.fecha.in_(fechas), Evento.hecho.is_(False)))).all()) if fechas else set()
    puestas = 0
    for lec in lecturas:
        if lec.tema is not None and clave_tema(lec.tema) not in por_nombre:
            raise PropuestaInvalida(f"la lectura apunta a un tema que no está: {lec.tema}")
        tema_id = por_nombre[clave_tema(lec.tema)].id if lec.tema is not None else docs[lec.documento_id].tema_id
        llevadas[lec.documento_id] += 1
        n = total[lec.documento_id]
        sufijo = f" ({llevadas[lec.documento_id]}/{n})" if n > 1 else ""
        titulo = docs[lec.documento_id].titulo[: 200 - len(sufijo)] + sufijo
        if (lec.fecha, titulo) in ya:
            continue
        ya.add((lec.fecha, titulo))
        s.add(Evento(fecha=lec.fecha, hora=lec.hora, titulo=titulo, tipo="deber", tema_id=tema_id,
                     documento_id=lec.documento_id))
        puestas += 1
    await s.flush()
    return {"temas": salida, "lecturas": puestas}


async def mover_documento(s: AsyncSession, documento_id: int, tema_id: int | None) -> None:
    """El documento pasa a ese tema, o se queda sin tema con None."""
    d = await s.get(Documento, documento_id)
    if d is None:
        raise NoEncontrado("documento no encontrado")
    if tema_id is not None and await s.get(Tema, tema_id) is None:
        raise NoEncontrado("tema no encontrado")
    d.tema_id = tema_id
    await s.flush()


async def ultimas_versiones(s: AsyncSession, documento_ids: list[int]) -> dict[int, tuple[int, str]]:
    """De cada documento, su última versión utilizable (id y estado). Sin ninguna (en cuarentena o retirada), no sale.
    Solo una en estado `lista` se puede estudiar en modo foco; el original se ve en cualquiera de estas."""
    if not documento_ids:
        return {}
    filas = (await s.execute(select(Version.documento_id, Version.id, Version.estado)
                             .where(Version.documento_id.in_(set(documento_ids)), Version.estado.notin_(NO_UTILIZABLE))
                             .distinct(Version.documento_id).order_by(Version.documento_id, Version.id.desc()))).all()
    return {f[0]: (f[1], f[2]) for f in filas}


def _doc(documento_id: int, titulo: str, versiones: dict[int, tuple[int, str]]) -> dict:
    vid, estado = versiones.get(documento_id, (None, None))
    return {"documento_id": documento_id, "titulo": titulo, "version_id": vid, "leible": estado == "lista"}


async def temas_con_sus_documentos(s: AsyncSession, hoy: date) -> dict:
    """La pantalla de temas: cada tema con sus documentos y su próxima lectura sin hacer desde hoy; aparte, los documentos
    sin tema que se pueden usar. Un documento del tema sin versión utilizable sale igual, sin `version_id`."""
    temas = (await s.scalars(select(Tema).order_by(Tema.id))).all()
    docs = (await s.execute(select(Documento.id, Documento.titulo, Documento.tema_id).order_by(Documento.id))).all()
    versiones = await ultimas_versiones(s, [d[0] for d in docs])
    proximas: dict[int, Evento] = {}
    for e in (await s.scalars(select(Evento).where(Evento.tema_id.is_not(None), Evento.fecha >= hoy, Evento.hecho.is_(False))
                              .order_by(Evento.fecha, Evento.hora.nulls_last(), Evento.id))).all():
        proximas.setdefault(e.tema_id, e)
    salida = []
    for t in temas:
        p = proximas.get(t.id)
        salida.append({
            "id": t.id, "nombre": t.nombre,
            "documentos": [_doc(d[0], d[1], versiones) for d in docs if d[2] == t.id],
            "proxima": {"fecha": p.fecha.isoformat(), "titulo": p.titulo, "documento_id": p.documento_id} if p else None,
        })
    sin_tema = [_doc(d[0], d[1], versiones) for d in docs if d[2] is None and d[0] in versiones]
    return {"temas": salida, "sin_tema": sin_tema}
