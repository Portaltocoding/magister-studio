"""El planificador decide solo qué documentos son la base (09-12-2026): con tres manuales de estadística y seis
apuntes de temas, el alumno no tiene por qué saber cuál pesa más. Para eso ve las páginas de cada uno y su índice."""

import pymupdf
import pytest

from magister.cerebro.prompts import cargar
from magister.datos import repositorio_fuentes as rf
from magister.datos.sesion import nueva_sesion
from magister.flujo import adjuntos as adj
from magister.fuentes import ingesta
from magister.fuentes.buscar import BuscadorHibrido


def test_el_plan_ve_las_paginas_de_cada_documento():
    texto = adj.para_el_plan([
        {"version_id": 1, "titulo": "Análisis de datos I", "secciones": ["2 Conceptos previos"], "paginas": 403},
        {"version_id": 2, "titulo": "Tema 4.1 Contraste de una proporción", "secciones": [], "paginas": 9},
    ]).replace("ˆ", " ")  # lo externo va marcado: sus espacios son «ˆ»
    assert "Análisis de datos I (403 páginas)" in texto and "Tema 4.1 Contraste de una proporción (9 páginas)" in texto
    # Un resumen de antes (sin páginas) se sigue leyendo.
    viejo = adj.para_el_plan([{"version_id": 3, "titulo": "Viejo", "secciones": []}]).replace("ˆ", " ")
    assert "Documento: Viejo" in viejo and "None" not in viejo and "páginas" not in viejo


def test_el_planificador_decide_la_base_y_no_lo_pregunta():
    texto = cargar("planificar").texto
    assert "qué documentos son la base" in texto
    assert "nunca le preguntes cuál es más importante" in texto
    # Qué entra en el examen no sale de qué documento es más corto: si no lo ha dicho, entra todo y lo dice.
    assert "lo que entra lo marcan los apuntes" not in texto
    assert "si no lo ha dicho, el plan cubre todo lo de sus documentos" in texto
    # Lo que cubren sus documentos no se marca como «hay que buscar fuera».
    assert "Si lo cubren sus documentos, nunca es «imprescindible»" in cargar("planificar").texto


@pytest.mark.anyio
async def test_el_resumen_trae_las_paginas(base):
    doc = pymupdf.open()
    for i in range(3):
        doc.new_page().insert_text((72, 72), f"Página {i + 1}: la media de una muestra.")
    async with nueva_sesion() as s:
        fid = (await rf.crear_fuente(s, "Adjuntos del chat", "pdf", 3)).id
    vid = await ingesta.recibir(fid, doc.tobytes(), "libro.pdf", "subida/libro.pdf", None, "pdf")
    md = await ingesta.recibir(fid, ("# Tema\n\n" + "La varianza mide la dispersión. " * 300).encode(), "tema.md",
                               "subida/tema.md", None, "md")
    await ingesta.procesar_pendientes()
    r_pdf, r_md = await BuscadorHibrido().resumen_versiones([vid, md])
    assert r_pdf.paginas == 3
    assert r_md.paginas == 3  # un texto sin páginas: unas 3.000 letras por página
    resumen = await adj.resumen(BuscadorHibrido(), [vid])
    assert resumen[0]["paginas"] == 3
