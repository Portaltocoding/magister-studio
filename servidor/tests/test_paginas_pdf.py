"""Leer un PDF encima de sus páginas (ADR-0027): el orden de lectura, los bloques que se juntan, las figuras, la cabecera
que se repite y los endpoints. Sin red ni `claude`: el PDF se genera aquí."""

import pymupdf
import pytest

from magister.datos.fuentes import Version
from magister.fuentes import paginas as pg
from magister.fuentes.ingesta import guardar_crudo

B = pg.Bloque
ANCHO = 600


def test_a_una_columna_se_lee_de_arriba_abajo() -> None:
    bloques = [B(50, 300, 550, 400, "texto", "c"), B(50, 50, 550, 100, "texto", "a"), B(50, 150, 300, 160, "texto", "b")]
    assert [b.texto for b in pg.ordenar(bloques, ANCHO)] == ["a", "b", "c"]


def test_a_dos_columnas_la_izquierda_entera_y_luego_la_derecha_entre_lo_que_ocupa_todo_el_ancho() -> None:
    bloques = [
        B(50, 40, 550, 70, "texto", "titulo"),
        B(320, 100, 550, 200, "texto", "d1"), B(50, 100, 280, 200, "texto", "i1"),
        B(320, 210, 550, 300, "texto", "d2"), B(50, 210, 280, 300, "texto", "i2"),
        B(50, 320, 550, 500, "figura"),
        B(50, 520, 280, 600, "texto", "i3"), B(320, 520, 550, 600, "texto", "d3"),
    ]
    orden = [b.texto or b.tipo for b in pg.ordenar(bloques, ANCHO)]
    assert orden == ["titulo", "i1", "i2", "d1", "d2", "figura", "i3", "d3"]


def test_se_junta_lo_que_va_en_la_misma_linea_o_pegado_pero_no_dos_parrafos() -> None:
    bloques = [
        B(50, 100, 300, 110, "texto", "RQ1 How should memory"), B(70, 112, 200, 122, "texto", "and formalized?"),  # pegado
        B(120, 200, 150, 212, "texto", "at = πθ"), B(155, 201, 290, 211, "texto", "xt, gt , (1)"),  # misma línea
        B(50, 230, 300, 300, "texto", "Otro párrafo"),  # 18 puntos más abajo: aparte
    ]
    salida = pg.fusionar(bloques, ANCHO)
    assert [b.texto for b in salida] == ["RQ1 How should memory and formalized?", "at = πθ xt, gt , (1)", "Otro párrafo"]
    assert (salida[0].x0, salida[0].y0, salida[0].x1, salida[0].y1) == (50, 100, 300, 122)


def test_las_unidades_son_parrafos_con_cuerpo_titulo_ecuaciones_y_listas_van_con_su_parrafo() -> None:
    bloques = [
        B(50, 100, 300, 112, "texto", "2.1 The agent loop"),  # un título: va con lo que sigue
        B(50, 121, 300, 167, "texto", "At each step the agent..."),
        B(120, 179, 290, 191, "texto", "at = πθ(xt) (1)"),  # una ecuación: con su párrafo
        B(50, 217, 300, 265, "texto", "where πθ is the policy..."),  # un párrafo con cuerpo: aparte
        B(50, 280, 300, 302, "texto", "Five objectives pull:"),
        B(60, 312, 300, 322, "texto", "• Utility"), B(60, 336, 300, 358, "texto", "• Efficiency – tokens"),  # una lista corta
        B(50, 380, 300, 700, "texto", "Un párrafo enorme que no se junta con nada."),
    ]
    salida = pg.agrupar(bloques, ANCHO, alto_pagina=800)
    assert [b.texto.split(" ")[0] for b in salida] == ["2.1", "where", "Five", "Un"]
    assert salida[0].texto.endswith("(1)") and (salida[0].y0, salida[0].y1) == (100, 191)
    assert "• Efficiency" in salida[2].texto


def test_el_pie_de_figura_va_con_su_figura_y_dos_columnas_no_se_mezclan() -> None:
    bloques = [
        B(50, 100, 550, 300, "figura"), B(50, 309, 550, 330, "texto", "Figure 1: The model."),
        B(50, 400, 280, 410, "texto", "Izquierda corta"), B(320, 400, 550, 410, "texto", "Derecha corta"),
    ]
    salida = pg.agrupar(bloques, ANCHO, alto_pagina=800)
    assert [(b.tipo, b.texto) for b in salida][0] == ("figura", "Figure 1: The model.")
    assert (salida[0].y0, salida[0].y1) == (100, 330)
    assert [b.texto for b in salida[1:]] == ["Izquierda corta", "Derecha corta"]  # cada una en su columna


def test_un_pie_que_monta_sobre_el_dibujo_y_un_titulo_corto_sobre_un_parrafo_ancho() -> None:
    bloques = [
        B(119, 51, 500, 183, "figura"),
        B(108, 177, 504, 228, "texto", "Evag Score Figure 2: Meta-Harness search loop."),  # monta 6 puntos y lleva etiquetas
        B(412, 177, 480, 187, "texto", "Proposed Code"),  # una etiqueta del diagrama
        B(108, 536, 180, 548, "texto", "4 Experiments"), B(108, 561, 504, 665, "texto", "We evaluate Meta-Harness..."),
    ]
    salida = pg.agrupar(bloques, ANCHO, alto_pagina=792)
    assert [(b.tipo, b.texto.split(" ")[0]) for b in salida] == [("figura", "Evag"), ("texto", "4")]
    assert (salida[0].y0, salida[0].y1) == (51, 228)


def test_las_figuras_que_se_tocan_son_una_y_se_comen_sus_etiquetas() -> None:
    textos = [B(110, 110, 160, 120, "texto", "Encoder"), B(50, 420, 550, 440, "texto", "Figure 1: The model.")]
    figuras = [B(100, 100, 300, 300, "figura"), B(250, 250, 400, 400, "figura")]
    salida = pg.componer(textos, figuras, ANCHO)
    assert [(b.tipo, b.texto) for b in salida] == [("figura", ""), ("texto", "Figure 1: The model.")]  # lejos: aparte
    assert (salida[0].x0, salida[0].y0, salida[0].x1, salida[0].y1) == (100, 100, 400, 400)


def _pdf_de_prueba(paginas: int = 3) -> bytes:
    """Un paper de mentira: cabecera repetida, dos columnas de párrafos, un diagrama dibujado y el número de página."""
    doc = pymupdf.open()
    for n in range(paginas):
        p = doc.new_page(width=612, height=792)
        p.insert_text((200, 30), "Published as a conference paper", fontsize=9)
        for k, y in enumerate((80, 230)):  # párrafos de más de 40 puntos de alto, como los de un paper
            p.insert_textbox(pymupdf.Rect(50, y, 290, y + 140), f"Izquierda {n}-{k}. " * 18, fontsize=9)
            p.insert_textbox(pymupdf.Rect(320, y, 560, y + 140), f"Derecha {n}-{k}. " * 18, fontsize=9)
        p.draw_rect(pymupdf.Rect(100, 400, 500, 600), color=(0, 0, 0))
        p.draw_line((150, 450), (450, 550))
        p.insert_text((290, 770), str(n + 1), fontsize=9)
    return doc.tobytes()


def test_la_maqueta_de_un_pdf_sin_cabecera_ni_numero_y_con_su_diagrama() -> None:
    maqueta = pg.maqueta_pdf(_pdf_de_prueba())
    assert len(maqueta) == 3
    p = maqueta[0]
    textos = [b.texto.split(".")[0] for b in p.bloques if b.tipo == "texto"]
    assert textos == ["Izquierda 0-0", "Izquierda 0-1", "Derecha 0-0", "Derecha 0-1"]  # ni cabecera ni «1»
    assert [b.tipo for b in p.bloques][-1] == "figura"
    png = pg.pagina_png(_pdf_de_prueba(1), 0, 1.0)
    assert png.startswith(b"\x89PNG")
    with pytest.raises(IndexError):
        pg.pagina_png(_pdf_de_prueba(1), 5, 1.0)


# --- Los endpoints -----------------------------------------------------------------------------------------------------


async def _version(crudo: bytes, tipo: str = "pdf", estado: str = "lista", texto: str = "Un texto.") -> int:
    from magister.datos import repositorio_fuentes as rf
    from magister.datos.sesion import nueva_sesion

    f = await rf.fuente_o_nueva("Adjuntos del chat", "pdf", 3)
    async with nueva_sesion() as s, s.begin():
        d = await rf.documento_o_nuevo(s, f.id, f"subida/paper-{estado}-{tipo}", "Paper de prueba", None)
        v = Version(documento_id=d.id, hash=f"h-{estado}-{tipo}", crudo_hash=guardar_crudo(crudo), crudo_tipo=tipo,
                    estado=estado, texto=texto)
        s.add(v)
        await s.flush()
        return v.id


@pytest.fixture
def crudo_en_tmp(tmp_path, monkeypatch):
    from magister.config import ajustes

    monkeypatch.setattr(ajustes, "crudo", tmp_path)


@pytest.mark.anyio
async def test_las_paginas_de_un_pdf_y_cada_imagen(cliente, crudo_en_tmp) -> None:
    vid = await _version(_pdf_de_prueba())
    d = (await cliente.get(f"/api/foco/documento/{vid}/paginas")).json()
    assert d["pdf"] is True and d["titulo"] == "Paper de prueba" and len(d["paginas"]) == 3
    p = d["paginas"][0]
    assert p["proporcion"] == round(792 / 612, 4)
    b = p["bloques"][0]
    assert set(b) == {"x", "y", "ancho", "alto", "tipo", "texto"} and 0 < b["x"] < 0.5 and 0 < b["ancho"] <= 0.5
    r = await cliente.get(f"/api/foco/documento/{vid}/pagina/2?escala=1.2")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content.startswith(b"\x89PNG")
    assert "immutable" in r.headers["cache-control"]
    assert (await cliente.get(f"/api/foco/documento/{vid}/pagina/9")).status_code == 404


@pytest.mark.anyio
async def test_lo_que_no_es_pdf_se_lee_como_texto_y_lo_retirado_no_se_abre(cliente, crudo_en_tmp) -> None:
    md = await _version(b"# Hola\n\nUn texto.", tipo="md")
    d = (await cliente.get(f"/api/foco/documento/{md}/paginas")).json()
    assert d["pdf"] is False and d["paginas"] == []
    assert (await cliente.get(f"/api/foco/documento/{md}/pagina/1")).status_code == 404
    roto = await _version(b"%PDF-1.4 esto no es un pdf de verdad", estado="pendiente")
    assert (await cliente.get(f"/api/foco/documento/{roto}/paginas")).json()["pdf"] is False  # se lee el texto
    retirada = await _version(_pdf_de_prueba(1), estado="retirada")
    assert (await cliente.get(f"/api/foco/documento/{retirada}/paginas")).status_code == 404
    assert (await cliente.get("/api/foco/documento/99999/paginas")).status_code == 404
