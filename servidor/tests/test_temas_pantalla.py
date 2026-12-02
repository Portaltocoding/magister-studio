"""La pantalla de temas y las lecturas que se abren desde el calendario (ADR-0026)."""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select, text

from magister.datos import repositorio_fuentes as rf
from magister.datos.agenda import Evento
from magister.datos.fuentes import Version
from magister.datos.sesion import nueva_sesion
from magister.fuentes.ingesta import guardar_crudo

pytestmark = pytest.mark.anyio


async def _documento(titulo: str, estado: str = "lista", crudo: bytes = b"%PDF-1.4 hola", tipo: str = "pdf",
                     fuente: str = "papers") -> tuple[int, int]:
    """Un documento con una versión (y su fichero original guardado). Devuelve (documento_id, version_id)."""
    async with nueva_sesion() as s:
        f = next((x for x in await rf.listar_fuentes(s) if x.nombre == fuente), None) or await rf.crear_fuente(s, fuente, "pdf", 3)
        d = await rf.documento_o_nuevo(s, f.id, f"subida/{titulo}.{tipo}", titulo, None)
        v = Version(documento_id=d.id, crudo_hash=guardar_crudo(crudo), crudo_tipo=tipo, texto="x" * 50, estado=estado,
                    metadatos={"nombre": f"{titulo}.{tipo}"})
        s.add(v)
        await s.commit()
        return d.id, v.id


# --- El calendario abre la lectura ------------------------------------------------------------------------------------


async def test_una_lectura_repartida_sabe_que_documento_abrir(cliente) -> None:
    a, va = await _documento("Meta-Harness")
    r = await cliente.post("/api/temas/aplicar", json={
        "temas": [{"nombre": "Harness", "documentos": [{"documento_id": a}]}],
        "lecturas": [{"fecha": "2026-12-03", "documento_id": a, "tema": "Harness"}]})
    assert r.status_code == 200, r.text
    (ev,) = (await cliente.get("/api/eventos", params={"desde": "2026-12-01", "hasta": "2026-12-31"})).json()
    assert ev["documento_id"] == a and ev["version_id"] == va and ev["leible"] is True


async def test_un_evento_tuyo_no_tiene_documento_y_uno_a_medio_leer_no_se_estudia_aun(cliente) -> None:
    a, va = await _documento("ReAct", estado="pendiente")
    await cliente.post("/api/eventos", json={"fecha": "2026-12-03", "titulo": "Entregar práctica"})
    await cliente.post("/api/temas/aplicar", json={"lecturas": [{"fecha": "2026-12-04", "documento_id": a}]})
    mio, lectura = (await cliente.get("/api/eventos", params={"desde": "2026-12-01", "hasta": "2026-12-31"})).json()
    assert mio["documento_id"] is None and mio["version_id"] is None and mio["leible"] is False
    assert lectura["documento_id"] == a and lectura["version_id"] == va and lectura["leible"] is False


# --- La pantalla de temas ---------------------------------------------------------------------------------------------


async def test_los_temas_con_sus_documentos_su_proxima_lectura_y_los_que_no_tienen_tema(cliente, monkeypatch) -> None:
    from magister.api import rutas_temas

    monkeypatch.setattr(rutas_temas, "hoy", lambda: __import__("datetime").date(2026, 12, 2))
    a, va = await _documento("Meta-Harness")
    b, _ = await _documento("TokenPilot", estado="cuarentena")
    c, vc = await _documento("Suelto")
    await cliente.post("/api/temas", json={"nombre": "Vacío"})
    await cliente.post("/api/temas/aplicar", json={
        "temas": [{"nombre": "Harness", "documentos": [{"documento_id": a}, {"documento_id": b}]}],
        "lecturas": [{"fecha": "2026-12-01", "documento_id": a, "tema": "Harness"},  # ya pasó: no es la próxima
                     {"fecha": "2026-12-05", "documento_id": a, "tema": "Harness"}]})
    r = (await cliente.get("/api/temas/documentos")).json()
    harness = next(t for t in r["temas"] if t["nombre"] == "Harness")
    assert [(d["titulo"], d["version_id"], d["leible"]) for d in harness["documentos"]] == [
        ("Meta-Harness", va, True), ("TokenPilot", None, False)]
    assert harness["proxima"] == {"fecha": "2026-12-05", "titulo": "Meta-Harness (2/2)", "documento_id": a}
    vacio = next(t for t in r["temas"] if t["nombre"] == "Vacío")
    assert vacio["documentos"] == [] and vacio["proxima"] is None
    assert [(d["documento_id"], d["version_id"]) for d in r["sin_tema"]] == [(c, vc)]


# --- Ver el original ----------------------------------------------------------------------------------------------------


async def test_el_original_de_un_pdf_se_ve_en_el_navegador(cliente) -> None:
    _, v = await _documento("Meta-Harness", crudo=b"%PDF-1.4 el pdf")
    r = await cliente.get(f"/api/versiones/{v}/original")
    assert r.status_code == 200 and r.content == b"%PDF-1.4 el pdf"
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
    assert r.headers["x-content-type-options"] == "nosniff"


async def test_un_html_subido_se_ensena_como_texto_y_nunca_se_ejecuta(cliente) -> None:
    _, v = await _documento("Página", crudo=b"<script>alert(1)</script>", tipo="html")
    r = await cliente.get(f"/api/versiones/{v}/original")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert r.headers["x-content-type-options"] == "nosniff"  # el navegador no lo adivina como HTML


async def test_el_original_de_una_version_que_no_existe_da_404(cliente) -> None:
    assert (await cliente.get("/api/versiones/999/original")).status_code == 404


# --- La migración enlaza las lecturas que ya tenías -------------------------------------------------------------------


def _migracion():
    ruta = Path(__file__).parents[1] / "migraciones" / "versions" / "b8d2f4a6c913_eventos_documento.py"
    spec = importlib.util.spec_from_file_location("migracion_eventos_documento", ruta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


async def test_las_lecturas_de_antes_se_enlazan_por_titulo_solo_si_no_hay_duda(cliente) -> None:
    a, _ = await _documento("ReAct")
    await _documento("Repetido")
    await _documento("Repetido", fuente="otra")  # dos documentos con el mismo título: no se adivina
    tema = (await cliente.post("/api/temas", json={"nombre": "Agentes"})).json()["id"]
    otro = (await cliente.post("/api/temas", json={"nombre": "Otro"})).json()["id"]
    await cliente.put(f"/api/fuentes/documentos/{a}/tema", json={"tema_id": tema})
    async with nueva_sesion() as s:
        s.add_all([
            Evento(fecha=__import__("datetime").date(2026, 12, 3), titulo="ReAct (1/2)", tipo="deber", tema_id=tema),
            Evento(fecha=__import__("datetime").date(2026, 12, 4), titulo="ReAct", tipo="deber", tema_id=otro),  # otro tema
            Evento(fecha=__import__("datetime").date(2026, 12, 5), titulo="Repetido", tipo="deber"),
            Evento(fecha=__import__("datetime").date(2026, 12, 6), titulo="ReAct", tipo="examen"),  # no es una lectura
        ])
        await s.commit()
        await s.execute(text(_migracion().ENLAZAR_POR_TITULO))
        await s.commit()
        assert (await s.scalars(select(Evento.documento_id).order_by(Evento.fecha))).all() == [a, None, None, None]
