"""Un libro no bloquea a los demás (09-12-2026): los vectores se calculan por tandas y, tras cada una, sigue el
documento al que le falta menos. Un apunte que llega mientras se lee un libro de 400 páginas queda listo en segundos."""

import random
from pathlib import Path

import pytest

from magister.datos import repositorio_fuentes as rf
from magister.datos.sesion import nueva_sesion
from magister.fuentes import ingesta, progreso

DATOS = Path(__file__).parent / "datos"
pytestmark = pytest.mark.anyio


def _libro_md(palabras: int = 60_000) -> bytes:
    r = random.Random(3)
    # Palabras variadas: con pocas, los trozos se repiten y el filtro de duplicados deja el libro en dos.
    lineas = [" ".join(f"termino{r.randrange(50_000)}" for _ in range(12)) + "." for _ in range(palabras // 12)]
    return ("# Libro\n\n" + "\n\n".join(lineas)).encode()


async def test_un_apunte_que_llega_a_medias_no_espera_al_libro(base, monkeypatch):
    async with nueva_sesion() as s:
        fid = (await rf.crear_fuente(s, "Adjuntos del chat", "pdf", 3)).id
    libro = await ingesta.recibir(fid, _libro_md(), "libro.md", "subida/libro.md", None, "md")
    listas: list[int] = []
    apunte: list[int] = []
    tanda = ingesta._embeber_tanda

    async def y_llega_un_apunte(p):
        await tanda(p)
        if p.version_id == libro and not apunte:
            crudo = (DATOS / "indices.md").read_bytes()
            apunte.append(await ingesta.recibir(fid, crudo, "indices.md", "subida/indices.md", None, "md"))

    async def al_quedar_lista(ids: list[int]) -> None:
        listas.extend(ids)

    monkeypatch.setattr(ingesta, "_embeber_tanda", y_llega_un_apunte)
    assert await ingesta.procesar_pendientes(al_quedar_lista) == 4  # dos recibidas y dos indexadas
    assert listas == [apunte[0], libro]
    assert progreso.leer(libro) is None and progreso.leer(apunte[0]) is None
    async with nueva_sesion() as s:
        from magister.datos.fuentes import Version

        assert (await s.get(Version, libro)).estado == "lista"


async def test_si_falla_una_tanda_solo_cae_ese_documento(base, monkeypatch):
    async with nueva_sesion() as s:
        fid = (await rf.crear_fuente(s, "Adjuntos del chat", "pdf", 3)).id
    libro = await ingesta.recibir(fid, _libro_md(), "libro.md", "subida/libro.md", None, "md")
    crudo = (DATOS / "indices.md").read_bytes()
    apunte = await ingesta.recibir(fid, crudo, "indices.md", "subida/indices.md", None, "md")
    tanda = ingesta._embeber_tanda

    async def revienta_el_libro(p):
        if p.version_id == libro:
            raise RuntimeError("sin memoria")
        await tanda(p)

    monkeypatch.setattr(ingesta, "_embeber_tanda", revienta_el_libro)
    await ingesta.procesar_pendientes()
    async with nueva_sesion() as s:
        from magister.datos.fuentes import Version

        assert (await s.get(Version, apunte)).estado == "lista"
        v = await s.get(Version, libro)
        assert v.estado == "cuarentena" and "sin memoria" in v.motivo
    assert progreso.leer(libro) is None
