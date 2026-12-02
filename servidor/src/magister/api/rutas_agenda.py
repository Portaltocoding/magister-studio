"""Tu agenda en el calendario: crear, ver, editar y borrar tus eventos."""

from datetime import date, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from magister.datos.agenda import Evento
from magister.datos.sesion import sesion_por_peticion
from magister.datos.temas import ultimas_versiones

rutas = APIRouter(prefix="/api")

Tipo = Literal["deber", "examen", "clase", "nota"]


class EventoEntrada(BaseModel):
    fecha: date
    hora: time | None = None
    titulo: str = Field(min_length=1, max_length=200)
    tipo: Tipo = "deber"
    quien: str | None = Field(None, max_length=120)
    notas: str | None = Field(None, max_length=4000)
    tema_id: int | None = None


class EventoCambio(BaseModel):
    fecha: date | None = None
    hora: time | None = None
    titulo: str | None = Field(None, min_length=1, max_length=200)
    tipo: Tipo | None = None
    quien: str | None = Field(None, max_length=120)
    notas: str | None = Field(None, max_length=4000)
    hecho: bool | None = None


def _salida(e: Evento, versiones: dict[int, tuple[int, str]] | None = None) -> dict:
    # Una lectura repartida lleva su documento (ADR-0026): la versión que abrir y si ya se puede estudiar en modo foco.
    vid, estado = (versiones or {}).get(e.documento_id, (None, None)) if e.documento_id else (None, None)
    return {"id": e.id, "fecha": e.fecha.isoformat(), "hora": e.hora.strftime("%H:%M") if e.hora else None,
            "titulo": e.titulo, "tipo": e.tipo, "quien": e.quien, "notas": e.notas, "hecho": e.hecho, "tema_id": e.tema_id,
            "documento_id": e.documento_id, "version_id": vid, "leible": estado == "lista"}


async def _con_documentos(s: AsyncSession, filas: list[Evento]) -> list[dict]:
    versiones = await ultimas_versiones(s, [e.documento_id for e in filas if e.documento_id])
    return [_salida(e, versiones) for e in filas]


@rutas.get("/eventos")
async def listar(desde: date | None = None, hasta: date | None = None, s: AsyncSession = Depends(sesion_por_peticion)) -> list[dict]:
    inicio = desde or date.today() - timedelta(days=31)
    fin = hasta or inicio + timedelta(days=62)
    filas = (await s.scalars(select(Evento).where(Evento.fecha >= inicio, Evento.fecha <= fin)
                             .order_by(Evento.fecha, Evento.hora.nulls_last(), Evento.id))).all()
    return await _con_documentos(s, list(filas))


@rutas.get("/eventos/pendientes")
async def pendientes(s: AsyncSession = Depends(sesion_por_peticion)) -> list[dict]:
    """Deberes y exámenes sin hacer, de los atrasados a los próximos."""
    filas = (await s.scalars(select(Evento).where(Evento.hecho.is_(False), Evento.tipo.in_(("deber", "examen")))
                             .order_by(Evento.fecha, Evento.hora.nulls_last()).limit(30))).all()
    return await _con_documentos(s, list(filas))


@rutas.post("/eventos", status_code=201)
async def crear(cuerpo: EventoEntrada, s: AsyncSession = Depends(sesion_por_peticion)) -> dict:
    e = Evento(**cuerpo.model_dump())
    s.add(e)
    await s.commit()
    await s.refresh(e)
    return _salida(e)


@rutas.patch("/eventos/{eid}")
async def cambiar(eid: int, cuerpo: EventoCambio, s: AsyncSession = Depends(sesion_por_peticion)) -> dict:
    e = await s.get(Evento, eid)
    if e is None:
        raise HTTPException(404, "evento no encontrado")
    for k, v in cuerpo.model_dump(exclude_unset=True).items():
        setattr(e, k, v)
    await s.commit()
    await s.refresh(e)
    return (await _con_documentos(s, [e]))[0]  # marcar una lectura como hecha no le quita su botón «Leer»


@rutas.delete("/eventos/{eid}", status_code=204)
async def borrar(eid: int, s: AsyncSession = Depends(sesion_por_peticion)) -> None:
    e = await s.get(Evento, eid)
    if e is None:
        raise HTTPException(404, "evento no encontrado")
    await s.delete(e)
    await s.commit()
