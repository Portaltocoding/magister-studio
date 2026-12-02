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
from magister.datos.fuentes import Documento
from magister.datos.modelos import Tema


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
        s.add(Evento(fecha=lec.fecha, hora=lec.hora, titulo=titulo, tipo="deber", tema_id=tema_id))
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
