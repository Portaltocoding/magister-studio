"""«Repártemelos en el calendario» (spec 2026-12-02): una lectura al día desde mañana, propuesta y aplicada con botón."""

from datetime import date, time

import pytest
from sqlalchemy import select

from magister.api import rutas_conversaciones
from magister.datos import repositorio_fuentes as rf
from magister.datos.agenda import Evento
from magister.datos.fuentes import Version
from magister.datos.sesion import nueva_sesion
from magister.plan import lecturas as pl
from sse import eventos_sse

pytestmark = pytest.mark.anyio
HOY = date(2026, 12, 2)


# --- Puro: el reparto ------------------------------------------------------------------------------------------------


def test_uno_detras_de_otro_desde_el_dia_dado() -> None:
    docs = [pl.DocumentoALeer(1, "ReAct", 100_000, "Agentes"), pl.DocumentoALeer(2, "Lost in the Middle", 60_000, "Agentes")]
    r = pl.repartir(docs, date(2026, 12, 3), time(18, 0))
    assert [(x.fecha.isoformat(), x.documento_id, x.hora) for x in r][:1] == [("2026-12-03", 1, time(18, 0))]
    fechas = [x.fecha for x in r]
    assert fechas == sorted(fechas) and len(set(fechas)) == len(fechas)  # un día por lectura, sin huecos ni repetidos
    assert all((b - a).days == 1 for a, b in zip(fechas, fechas[1:], strict=False))
    assert [x.documento_id for x in r] == sorted(x.documento_id for x in r)  # en orden


def test_un_documento_de_varios_dias_ocupa_dias_seguidos(monkeypatch) -> None:
    monkeypatch.setattr(pl, "dias_de_lectura", lambda c: 2 if c > 50_000 else 1)
    r = pl.repartir([pl.DocumentoALeer(1, "R1", 280_000), pl.DocumentoALeer(2, "Scaffold", 25_000)], date(2026, 12, 3))
    assert [(x.fecha.day, x.documento_id) for x in r] == [(3, 1), (4, 1), (5, 2)]


def test_dias_de_lectura_da_al_menos_un_dia() -> None:
    assert all(pl.dias_de_lectura(c) >= 1 for c in (0, 1, 25_000, 100_000, 280_000))


# --- El chat ---------------------------------------------------------------------------------------------------------


@pytest.fixture
def dia_fijo(monkeypatch):
    monkeypatch.setattr(rutas_conversaciones, "hoy", lambda: HOY)


async def _conversacion(cliente, titulos: list[str], adjuntar: bool = True) -> tuple[int, list[int]]:
    from sqlalchemy import text

    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Papers"})).json()["id"]
    async with nueva_sesion() as s:
        f = await rf.crear_fuente(s, "papers", "pdf", 3)
        dids, vids = [], []
        for i, t in enumerate(titulos):
            d = await rf.documento_o_nuevo(s, f.id, f"p/{i}.pdf", t, None)
            v = Version(documento_id=d.id, crudo_hash=f"h{i}", texto="x" * 1000, estado="lista")
            s.add(v)
            await s.flush()
            dids.append(d.id)
            vids.append(v.id)
        if adjuntar:
            await s.execute(text("update conversaciones set adjuntos = cast(:a as jsonb) where id = :c"), {"a": str(vids), "c": cid})
        await s.commit()
    return cid, dids


async def _decir(cliente, cid: int, frase: str) -> list[tuple[str, dict]]:
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": frase})).text)
    assert ev[-1][0] == "fin", ev
    return ev


async def test_repartir_lo_adjuntado_desde_manana_y_aplicarlo(cliente, dia_fijo) -> None:
    cid, (a, b) = await _conversacion(cliente, ["ReAct", "Lost in the Middle"])
    ev = await _decir(cliente, cid, "repártemelos en el calendario como mejor veas")
    (p,) = [d for e, d in ev if e == "temas_propuesta"]
    assert p == {"accion": "calendario", "temas": [], "lecturas": [
        {"fecha": "2026-12-03", "hora": None, "documento_id": a, "titulo": "ReAct", "tema": None},
        {"fecha": "2026-12-04", "hora": None, "documento_id": b, "titulo": "Lost in the Middle", "tema": None}]}
    texto = "".join(d["t"] for e, d in ev if e == "delta")
    assert "2 lectura(s)" in texto and "jue 3/12" in texto and "vie 4/12" in texto
    async with nueva_sesion() as s:
        assert (await s.scalars(select(Evento))).all() == []  # nada hasta pulsar
    assert (await cliente.post("/api/temas/aplicar", json=p)).json()["lecturas"] == 2
    # Pedirlo otra vez no duplica: ya están en la agenda.
    ev = await _decir(cliente, cid, "repártemelos en el calendario")
    assert not [1 for e, _ in ev if e == "temas_propuesta"] and "ya lo tienes" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_los_papers_de_un_tema_a_una_hora(cliente, dia_fijo) -> None:
    cid, (a, b) = await _conversacion(cliente, ["ReAct", "Meta-Harness"], adjuntar=False)
    tema = (await cliente.post("/api/temas", json={"nombre": "Harness"})).json()["id"]
    await cliente.put(f"/api/fuentes/documentos/{b}/tema", json={"tema_id": tema})
    ev = await _decir(cliente, cid, "pon los papers del tema harness en el calendario, uno al día, a las 18:00")
    (p,) = [d for e, d in ev if e == "temas_propuesta"]
    assert p["lecturas"] == [{"fecha": "2026-12-03", "hora": "18:00", "documento_id": b, "titulo": "Meta-Harness", "tema": "Harness"}]
    assert ", a las 18:00" in "".join(d["t"] for e, d in ev if e == "delta")
    await cliente.post("/api/temas/aplicar", json=p)
    async with nueva_sesion() as s:
        (e,) = (await s.scalars(select(Evento))).all()
    assert (e.fecha, e.hora, e.titulo, e.tema_id) == (date(2026, 12, 3), time(18, 0), "Meta-Harness", tema)


async def test_un_tema_nuevo_con_lo_adjuntado_se_crea_al_aplicar(cliente, dia_fijo) -> None:
    cid, (a,) = await _conversacion(cliente, ["ReAct"])
    ev = await _decir(cliente, cid, "pon estos papers del tema agentes en el calendario")
    (p,) = [d for e, d in ev if e == "temas_propuesta"]
    assert p["temas"] == [{"nombre": "Agentes", "tema_id": None, "documentos": [{"documento_id": a, "titulo": "ReAct"}]}]
    r = (await cliente.post("/api/temas/aplicar", json=p)).json()
    assert r["temas"][0]["creado"] and r["lecturas"] == 1


async def test_sin_adjuntos_ni_tema_ofrece_los_temas_que_tienen_documentos(cliente, dia_fijo) -> None:
    cid, (a,) = await _conversacion(cliente, ["ReAct"], adjuntar=False)
    (await cliente.post("/api/temas", json={"nombre": "Vacío"})).json()
    tema = (await cliente.post("/api/temas", json={"nombre": "Agentes"})).json()["id"]
    await cliente.put(f"/api/fuentes/documentos/{a}/tema", json={"tema_id": tema})
    ev = await _decir(cliente, cid, "repártemelos en el calendario")
    (op,) = [d for e, d in ev if e == "opciones"]
    assert op == {"campo": "temas", "opciones": [{"valor": "Repárteme los papers del tema Agentes en el calendario", "etiqueta": "Agentes"}]}
    # La opción, enviada tal cual, reparte ese tema.
    ev = await _decir(cliente, cid, op["opciones"][0]["valor"])
    assert [d for e, d in ev if e == "temas_propuesta"][0]["lecturas"][0]["documento_id"] == a


async def test_un_tema_que_no_existe_y_nada_adjuntado(cliente, dia_fijo) -> None:
    cid, _ = await _conversacion(cliente, ["ReAct"], adjuntar=False)
    ev = await _decir(cliente, cid, "pon los papers del tema cocina en el calendario")
    assert "«Cocina»" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_un_documento_de_varios_dias_sale_numerado_en_la_agenda(cliente, dia_fijo, monkeypatch) -> None:
    monkeypatch.setattr(pl, "dias_de_lectura", lambda c: 2)
    cid, (a,) = await _conversacion(cliente, ["DeepSeek-R1"])
    (p,) = [d for e, d in await _decir(cliente, cid, "repártemelos en el calendario") if e == "temas_propuesta"]
    assert [x["fecha"] for x in p["lecturas"]] == ["2026-12-03", "2026-12-04"]
    await cliente.post("/api/temas/aplicar", json=p)
    async with nueva_sesion() as s:
        assert (await s.scalars(select(Evento.titulo).order_by(Evento.fecha))).all() == ["DeepSeek-R1 (1/2)", "DeepSeek-R1 (2/2)"]
    # Y ya puesto, no se vuelve a proponer aunque lleve número.
    ev = await _decir(cliente, cid, "repártemelos en el calendario")
    assert not [1 for e, _ in ev if e == "temas_propuesta"]


# --- Material del tema: «hazme fichas del tema harness» ---------------------------------------------------------------


def test_reconoce_el_tema_nombrado() -> None:
    from magister.flujo.temas import tema_nombrado

    assert tema_nombrado("hazme fichas del tema harness") == "Harness"
    assert tema_nombrado("dame un PDF de apuntes del tema Contexto y memoria, por favor") == "Contexto y memoria"
    assert tema_nombrado("give me slides on the topic Evals") == "Evals"
    assert tema_nombrado("dame el PDF de esto") is None


async def test_las_fichas_de_un_tema_salen_de_sus_documentos_y_no_de_lo_adjuntado(cliente, monkeypatch) -> None:
    from magister.material import documento_chat as mat
    from magister.trabajos import cola
    from magister.trabajos import documento_chat as job

    cid, (a, b) = await _conversacion(cliente, ["ReAct", "Meta-Harness"])  # los dos adjuntados
    tema = (await cliente.post("/api/temas", json={"nombre": "Harness"})).json()["id"]
    await cliente.put(f"/api/fuentes/documentos/{b}/tema", json={"tema_id": tema})
    async with nueva_sesion() as s:
        vb = (await s.scalars(select(Version.id).where(Version.documento_id == b))).one()
    ev = await _decir(cliente, cid, "hazme fichas del tema harness")
    (d,) = [x["documento"] for e, x in ev if e == "documento"]
    assert d["tipo"] == "fichas"
    assert "1 documento(s) del tema «Harness»" in "".join(x["t"] for e, x in ev if e == "delta")
    t = await cola.coger("prueba")
    assert t.parametros["versiones"] == [vb]
    vistos: list = []

    class Parar(Exception):
        pass

    async def reunir(buscador, adjuntos, *a, **k):
        vistos.append(adjuntos)
        raise Parar

    monkeypatch.setattr(mat, "reunir_contexto", reunir)
    monkeypatch.setattr(job, "buscador", lambda: object())
    with pytest.raises(Parar):
        await job.ejecutar(t.id, t.parametros)
    assert vistos == [[vb]]


async def test_sin_tema_nombrado_todo_sigue_como_antes(cliente) -> None:
    from magister.trabajos import cola

    cid, _ = await _conversacion(cliente, ["ReAct"])
    ev = await _decir(cliente, cid, "dame las fichas de esto")
    assert [1 for e, _ in ev if e == "documento"]
    t = await cola.coger("prueba")
    assert "versiones" not in t.parametros
