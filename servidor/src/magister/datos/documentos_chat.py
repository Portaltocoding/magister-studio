"""Los documentos que el chat de Estudio libre genera a petición («dame el PDF», «la ficha»).

Una fila por documento: la conversación de la que sale, su tipo, el título, los ficheros (rutas dentro de
`MAGISTER_SALIDAS`, que se sirven por id y nombre, nunca por ruta), las versiones de los prompts que lo hicieron y el
trabajo de la cola que lo prepara. Si se borra la conversación, sus documentos se van con ella (y sus ficheros).
"""

import shutil
from datetime import datetime
from pathlib import Path

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, Text, delete, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from magister.config import ajustes
from magister.datos.modelos import Base, Fecha
from magister.datos.sesion import nueva_sesion

TIPOS = ("apuntes", "fichas", "diapositivas", "video")
ESTADOS = ("pendiente", "listo", "fallido")
# Los nombres con los que se sirve cada fichero: ids y nombres de esta lista, nunca una ruta que venga de fuera.
# «json» es el guion gráfico de un vídeo (ADR-0023): lo pinta el reproductor de la web.
FICHEROS = {"pdf": "documento.pdf", "html": "diapositivas.html", "md": "documento.md", "json": "guion.json"}


class DocumentoChat(Base):
    __tablename__ = "documentos_chat"
    __table_args__ = (
        CheckConstraint("tipo in ('apuntes', 'fichas', 'diapositivas', 'video')", name="ck_documentos_chat_tipo"),
        CheckConstraint("estado in ('pendiente', 'listo', 'fallido')", name="ck_documentos_chat_estado"),
        Index("ix_documentos_chat_conversacion", "conversacion_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversacion_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("conversaciones.id", ondelete="CASCADE"))
    # La respuesta del tutor en la que sale el botón de descarga (se rellena al guardarla).
    mensaje_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("mensajes.id", ondelete="SET NULL"))
    tipo: Mapped[str] = mapped_column(String(15))
    titulo: Mapped[str] = mapped_column(String(200), server_default="")
    peticion: Mapped[str] = mapped_column(Text, server_default="")  # lo que pidió el alumno, tal cual
    idioma: Mapped[str] = mapped_column(String(2), server_default="es")
    estado: Mapped[str] = mapped_column(String(10), server_default="pendiente")
    # {"pdf": ".../documento.pdf", "html": ..., "md": ..., "json": ...}: rutas dentro de las salidas; solo las nombra el servidor.
    ficheros: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    versiones: Mapped[dict] = mapped_column(JSONB, server_default="{}")  # prompts y montaje que lo produjeron
    trabajo_id: Mapped[int | None] = mapped_column(BigInteger)
    error: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(Fecha, server_default=func.now())


def carpeta(doc_id: int) -> Path:
    """Donde caen los ficheros de un documento: `<salidas>/chat/<id>/`."""
    p = Path(ajustes.salidas) / "chat" / str(doc_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def salida(d: DocumentoChat) -> dict:
    return {"id": d.id, "conversacion_id": d.conversacion_id, "mensaje_id": d.mensaje_id, "tipo": d.tipo, "titulo": d.titulo,
            "estado": d.estado, "trabajo_id": d.trabajo_id, "error": d.error,
            "creado_en": d.creado_en.isoformat() if d.creado_en else None,
            "ficheros": sorted(k for k in (d.ficheros or {}) if k in FICHEROS)}


async def crear(conversacion_id: int, tipo: str, peticion: str, idioma: str) -> int:
    async with nueva_sesion() as s, s.begin():
        d = DocumentoChat(conversacion_id=conversacion_id, tipo=tipo, peticion=peticion[:4000], idioma=idioma)
        s.add(d)
        await s.flush()
        return d.id


async def poner_trabajo(doc_id: int, trabajo_id: int) -> None:
    await actualizar(doc_id, trabajo_id=trabajo_id)


async def vincular_mensaje(doc_id: int, mensaje_id: int | None) -> None:
    if mensaje_id is not None:
        await actualizar(doc_id, mensaje_id=mensaje_id)


async def leer(doc_id: int) -> DocumentoChat | None:
    async with nueva_sesion() as s:
        d = await s.get(DocumentoChat, doc_id)
        if d is not None:
            s.expunge(d)
        return d


async def actualizar(doc_id: int, **campos) -> None:
    async with nueva_sesion() as s, s.begin():
        d = await s.get(DocumentoChat, doc_id)
        if d is not None:
            for k, v in campos.items():
                setattr(d, k, v)


async def de_conversacion(conversacion_id: int) -> list[DocumentoChat]:
    async with nueva_sesion() as s:
        return list((await s.scalars(select(DocumentoChat).where(DocumentoChat.conversacion_id == conversacion_id)
                                     .order_by(DocumentoChat.id))).all())


async def todos() -> list[DocumentoChat]:
    async with nueva_sesion() as s:
        return list((await s.scalars(select(DocumentoChat).order_by(DocumentoChat.id.desc()))).all())


def ruta_de(d: DocumentoChat, nombre: str) -> Path | None:
    """La ruta del fichero `nombre` («pdf», «html», «md», «json») si es de este documento y está dentro de las salidas; si no,
    None. El nombre solo puede ser una clave de `FICHEROS`: lo que llega por la URL nunca forma parte de una ruta."""
    if nombre not in FICHEROS:
        return None
    guardada = (d.ficheros or {}).get(nombre)
    if not guardada:
        return None
    base = (Path(ajustes.salidas) / "chat" / str(d.id)).resolve()
    ruta = Path(guardada).resolve()
    if not ruta.is_relative_to(base) or not ruta.is_file():
        return None
    return ruta


def borrar_ficheros(doc_id: int) -> None:
    shutil.rmtree(Path(ajustes.salidas) / "chat" / str(doc_id), ignore_errors=True)


async def borrar(doc_id: int) -> bool:
    async with nueva_sesion() as s, s.begin():
        r = await s.execute(delete(DocumentoChat).where(DocumentoChat.id == doc_id))
    borrar_ficheros(doc_id)
    return bool(r.rowcount)
