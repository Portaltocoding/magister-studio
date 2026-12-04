"""Las preguntas del modo foco sobre un documento (ADR-0024): una por idea (apartado), con su respuesta de referencia.

No son las `preguntas` de un plan: no llevan concepto, ni repaso espaciado, ni nada que se escriba en las tablas del plan.
Se generan una vez por versión del documento (`trabajos/preguntas_documento.py`) y se guardan aquí; si el documento cambia,
es otra versión y otras preguntas. Al borrar la versión, se van con ella.
"""

from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String, Text, UniqueConstraint, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from magister.datos.modelos import Base, Fecha
from magister.datos.sesion import nueva_sesion


class PreguntaDocumento(Base):
    __tablename__ = "preguntas_documento"
    __table_args__ = (UniqueConstraint("version_id", "clave", name="uq_preguntas_documento_version_clave"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("versiones.id", ondelete="CASCADE"))
    clave: Mapped[str] = mapped_column(String(20))  # la de la idea: i1, i2…
    enunciado: Mapped[str] = mapped_column(Text)
    fantasma: Mapped[str] = mapped_column(Text)  # la respuesta de referencia
    creada_en: Mapped[datetime] = mapped_column(Fecha, server_default=func.now())


async def de_version(version_id: int) -> dict[str, dict]:
    """{clave: {enunciado, fantasma}} de la versión."""
    async with nueva_sesion() as s:
        filas = (await s.scalars(select(PreguntaDocumento).where(PreguntaDocumento.version_id == version_id))).all()
    return {f.clave: {"enunciado": f.enunciado, "fantasma": f.fantasma} for f in filas}


async def una(version_id: int, clave: str) -> PreguntaDocumento | None:
    async with nueva_sesion() as s:
        return await s.scalar(select(PreguntaDocumento).where(PreguntaDocumento.version_id == version_id,
                                                              PreguntaDocumento.clave == clave))


async def guardar(version_id: int, preguntas: list[tuple[str, str, str]]) -> None:
    """Guarda (clave, enunciado, fantasma) de cada pregunta. Idempotente: repetir el trabajo actualiza, no duplica."""
    if not preguntas:
        return
    async with nueva_sesion() as s, s.begin():
        for clave, enunciado, fantasma in preguntas:
            q = insert(PreguntaDocumento).values(version_id=version_id, clave=clave, enunciado=enunciado, fantasma=fantasma)
            await s.execute(q.on_conflict_do_update(constraint="uq_preguntas_documento_version_clave",
                                                    set_={"enunciado": q.excluded.enunciado, "fantasma": q.excluded.fantasma}))


async def borrar(version_id: int) -> None:
    async with nueva_sesion() as s, s.begin():
        await s.execute(delete(PreguntaDocumento).where(PreguntaDocumento.version_id == version_id))


async def version_de_documento(version_id: int) -> tuple[str, str, str] | None:
    """(título del documento, texto de la versión, estado) o None si no existe. El texto es el que se enseña tal cual."""
    from magister.datos.fuentes import Documento, Version

    async with nueva_sesion() as s:
        fila = (await s.execute(select(Documento.titulo, Version.texto, Version.estado).join(
            Version, Version.documento_id == Documento.id).where(Version.id == version_id))).first()
    return (fila[0], fila[1] or "", fila[2]) if fila else None


async def fichero_de_version(version_id: int) -> tuple[str, str, str, str | None] | None:
    """(título del documento, estado, huella del fichero original, su tipo) o None si la versión no existe."""
    from magister.datos.fuentes import Documento, Version

    async with nueva_sesion() as s:
        fila = (await s.execute(select(Documento.titulo, Version.estado, Version.crudo_hash, Version.crudo_tipo).join(
            Version, Version.documento_id == Documento.id).where(Version.id == version_id))).first()
    return (fila[0], fila[1], fila[2], fila[3]) if fila else None
