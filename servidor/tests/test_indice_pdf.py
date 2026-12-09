"""El índice de un libro en PDF llega al tutor (09-12-2026): un PDF extraído no tiene encabezados y el planificador solo
veía el título de tres manuales de estadística («no los he podido revisar»). Sus marcadores sí dicen qué capítulos tiene."""

import pymupdf
import pytest
from sqlalchemy import update

from magister.datos import repositorio_fuentes as rf
from magister.datos.fuentes import Version
from magister.datos.sesion import nueva_sesion
from magister.fuentes import ingesta
from magister.fuentes.buscar import BuscadorHibrido
from magister.fuentes.extraer import apartados_de_indice, extraer_pdf

INDICE = [[1, "Portada", 1], [1, "Índice de contenidos", 1], [1, "1 Conceptos previos", 1], [2, "1.1 Variables", 2],
          [3, "1.1.1 Escalas de medida", 2], [1, "2 Probabilidad", 3]]


def _libro_pdf(con_indice: bool = True) -> bytes:
    doc = pymupdf.open()
    for i in range(3):
        doc.new_page().insert_text((72, 72), f"Página {i + 1}: la media y la varianza de una muestra.")
    if con_indice:
        doc.set_toc(INDICE)
    return doc.tobytes()


def test_extraer_pdf_guarda_su_indice():
    e = extraer_pdf(_libro_pdf(), "libro.pdf")
    assert e.metadatos["indice"] == [[n, t] for n, t, _ in INDICE]
    assert "indice" not in extraer_pdf(_libro_pdf(con_indice=False), "sin.pdf").metadatos


def test_apartados_de_indice_como_los_encabezados():
    # Dos niveles, como los apartados de un Markdown («Capítulo > Apartado»), y sin portada ni índice.
    assert apartados_de_indice([[n, t] for n, t, _ in INDICE]) == [
        "1 Conceptos previos", "1 Conceptos previos > 1.1 Variables", "2 Probabilidad"]
    assert apartados_de_indice([]) == []
    assert apartados_de_indice([[n, t] for n, t, _ in INDICE], niveles=1) == ["1 Conceptos previos", "2 Probabilidad"]


def test_sin_los_ejercicios_de_cada_capitulo_ni_la_bibliografia():
    indice = [[1, "Cap.1 Conceptos generales"], [2, "1.1. INTRODUCCIÓN"], [2, "PROBLEMAS Y EJERCICIOS"],
              [2, "SOLUCIONES DE PROBLEMAS Y EJERCICIOS"], [2, "APÉNDICE"], [1, "Referencias bibliográficas"]]
    assert apartados_de_indice(indice) == ["Cap.1 Conceptos generales", "Cap.1 Conceptos generales > 1.1. INTRODUCCIÓN"]


def test_el_indice_sin_vinetas():
    doc = pymupdf.open()
    doc.new_page()
    doc.set_toc([[1, "Cap.1 Conceptos generales", 1], [2, "- 1.1. INTRODUCCIÓN", 1]])
    assert extraer_pdf(doc.tobytes(), "x.pdf").metadatos["indice"] == [[1, "Cap.1 Conceptos generales"], [2, "1.1. INTRODUCCIÓN"]]


@pytest.mark.anyio
async def test_un_libro_con_muchos_apartados_ensena_todos_sus_capitulos(base):
    doc = pymupdf.open()
    doc.new_page()
    doc.set_toc([x for c in range(1, 13) for x in ([1, f"Capítulo {c}", 1], *[[2, f"{c}.{a} Apartado", 1] for a in range(1, 6)])])
    async with nueva_sesion() as s:
        fid = (await rf.crear_fuente(s, "Adjuntos del chat", "pdf", 3)).id
    vid = await ingesta.recibir(fid, doc.tobytes(), "grande.pdf", "subida/grande.pdf", None, "pdf")
    await ingesta.procesar_pendientes()
    [r] = await BuscadorHibrido().resumen_versiones([vid])
    assert r.secciones == [f"Capítulo {c}" for c in range(1, 13)]



async def _subir_pdf() -> int:
    async with nueva_sesion() as s:
        fid = (await rf.crear_fuente(s, "Adjuntos del chat", "pdf", 3)).id
    vid = await ingesta.recibir(fid, _libro_pdf(), "libro.pdf", "subida/libro.pdf", None, "pdf")
    await ingesta.procesar_pendientes()
    return vid


@pytest.mark.anyio
async def test_el_resumen_de_un_pdf_trae_sus_capitulos(base):
    vid = await _subir_pdf()
    [r] = await BuscadorHibrido().resumen_versiones([vid])
    assert r.secciones == ["1 Conceptos previos", "1 Conceptos previos > 1.1 Variables", "2 Probabilidad"]


@pytest.mark.anyio
async def test_un_pdf_subido_antes_saca_su_indice_la_primera_vez(base):
    # Los libros subidos antes de guardar el índice no se vuelven a subir: se lee del original y se guarda.
    vid = await _subir_pdf()
    async with nueva_sesion() as s, s.begin():
        v = await s.get(Version, vid)
        sin = {k: x for k, x in v.metadatos.items() if k != "indice"}
        await s.execute(update(Version).where(Version.id == vid).values(metadatos=sin))
    [r] = await BuscadorHibrido().resumen_versiones([vid])
    assert r.secciones[0] == "1 Conceptos previos"
    async with nueva_sesion() as s:
        assert (await s.get(Version, vid)).metadatos["indice"][2] == [1, "1 Conceptos previos"]
