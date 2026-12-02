"""Temas sin plan (spec 2026-12-02): aplicar la propuesta del chat y mover un documento de tema."""

import pytest
from sqlalchemy import select

from magister.datos import repositorio_fuentes as rf
from magister.datos.agenda import Evento
from magister.datos.fuentes import Documento
from magister.datos.modelos import Tema
from magister.datos.sesion import nueva_sesion

pytestmark = pytest.mark.anyio


async def _documentos(*titulos: str) -> list[int]:
    async with nueva_sesion() as s:
        f = await rf.crear_fuente(s, "papers", "pdf", 3)
        ids = [(await rf.documento_o_nuevo(s, f.id, f"papers/{i}.pdf", t, None)).id for i, t in enumerate(titulos)]
        await s.commit()
        return ids


async def _tema_de(did: int) -> int | None:
    async with nueva_sesion() as s:
        return (await s.get(Documento, did)).tema_id


async def test_aplicar_crea_el_tema_y_mete_los_documentos(cliente) -> None:
    a, b = await _documentos("Meta-Harness", "TokenPilot")
    r = await cliente.post("/api/temas/aplicar", json={"accion": "crear", "temas": [
        {"nombre": "Harness", "documentos": [{"documento_id": a}, {"documento_id": b}]}]})
    assert r.status_code == 200, r.text
    tema = r.json()["temas"][0]
    assert tema["nombre"] == "Harness" and tema["creado"] is True and tema["documentos"] == 2
    assert await _tema_de(a) == tema["id"] == await _tema_de(b)


async def test_un_tema_que_ya_existe_se_reutiliza_aunque_cambien_las_mayusculas(cliente) -> None:
    (a,) = await _documentos("ReAct")
    previo = (await cliente.post("/api/temas", json={"nombre": "Agentes"})).json()["id"]
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": " agentes ", "documentos": [{"documento_id": a}]}]})
    assert r.status_code == 200, r.text
    assert r.json()["temas"][0] == {"id": previo, "nombre": "Agentes", "creado": False, "documentos": 1}
    async with nueva_sesion() as s:
        assert len((await s.scalars(select(Tema))).all()) == 1


async def test_un_tema_vacio_tambien_se_crea(cliente) -> None:
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": "Evals"}]})
    assert r.status_code == 200 and r.json()["temas"][0]["creado"] is True


async def test_un_documento_que_no_existe_no_aplica_nada(cliente) -> None:
    (a,) = await _documentos("ReAct")
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": "Agentes", "documentos": [
        {"documento_id": a}, {"documento_id": 999}]}]})
    assert r.status_code == 422
    assert await _tema_de(a) is None
    async with nueva_sesion() as s:
        assert (await s.scalars(select(Tema))).all() == []


async def test_un_documento_en_dos_temas_a_la_vez_se_rechaza(cliente) -> None:
    (a,) = await _documentos("ReAct")
    r = await cliente.post("/api/temas/aplicar", json={"temas": [
        {"nombre": "Agentes", "documentos": [{"documento_id": a}]},
        {"nombre": "Fundamentos", "documentos": [{"documento_id": a}]}]})
    assert r.status_code == 422


async def test_un_tema_id_que_no_existe_se_rechaza(cliente) -> None:
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": "X", "tema_id": 42}]})
    assert r.status_code == 422


async def test_las_lecturas_van_a_la_agenda_con_su_tema_y_el_titulo_del_documento(cliente) -> None:
    a, b = await _documentos("Meta-Harness", "TokenPilot")
    r = await cliente.post("/api/temas/aplicar", json={
        "accion": "calendario",
        "temas": [{"nombre": "Harness", "documentos": [{"documento_id": a}, {"documento_id": b}]}],
        "lecturas": [
            {"fecha": "2026-12-03", "documento_id": a, "tema": "Harness", "titulo": "lo que diga el cliente"},
            {"fecha": "2026-12-04", "hora": "18:00", "documento_id": b, "tema": "Harness"},
        ]})
    assert r.status_code == 200, r.text
    assert r.json()["lecturas"] == 2
    tema = r.json()["temas"][0]["id"]
    async with nueva_sesion() as s:
        ev = (await s.scalars(select(Evento).order_by(Evento.fecha))).all()
    assert [(e.fecha.isoformat(), e.hora and e.hora.strftime("%H:%M"), e.titulo, e.tipo, e.tema_id) for e in ev] == [
        ("2026-12-03", None, "Meta-Harness", "deber", tema),
        ("2026-12-04", "18:00", "TokenPilot", "deber", tema),
    ]


async def test_una_lectura_sin_tema_coge_el_del_documento(cliente) -> None:
    (a,) = await _documentos("ReAct")
    tema = (await cliente.post("/api/temas", json={"nombre": "Agentes"})).json()["id"]
    await cliente.put(f"/api/fuentes/documentos/{a}/tema", json={"tema_id": tema})
    r = await cliente.post("/api/temas/aplicar", json={"lecturas": [{"fecha": "2026-12-03", "documento_id": a}]})
    assert r.status_code == 200, r.text
    async with nueva_sesion() as s:
        assert (await s.scalars(select(Evento.tema_id))).one() == tema


async def test_mover_un_documento_de_tema_y_dejarlo_sin_tema(cliente) -> None:
    (a,) = await _documentos("ReAct")
    tema = (await cliente.post("/api/temas", json={"nombre": "Agentes"})).json()["id"]
    r = await cliente.put(f"/api/fuentes/documentos/{a}/tema", json={"tema_id": tema})
    assert r.status_code == 200 and r.json() == {"id": a, "tema_id": tema}
    assert await _tema_de(a) == tema
    r = await cliente.put(f"/api/fuentes/documentos/{a}/tema", json={"tema_id": None})
    assert r.status_code == 200 and await _tema_de(a) is None


async def test_mover_a_un_tema_o_documento_que_no_existe_da_404(cliente) -> None:
    (a,) = await _documentos("ReAct")
    assert (await cliente.put(f"/api/fuentes/documentos/{a}/tema", json={"tema_id": 42})).status_code == 404
    assert (await cliente.put("/api/fuentes/documentos/999/tema", json={"tema_id": None})).status_code == 404


# --- El chat: «haz un tema», «mételos en X» -----------------------------------------------------------------------------


async def _adjuntados(cid: int, titulos: list[str], estados: list[str] | None = None) -> list[int]:
    """Documentos con una versión cada uno, adjuntados a la conversación. Devuelve los ids de los documentos."""
    from sqlalchemy import text

    from magister.datos.fuentes import Version

    dids = await _documentos(*titulos)
    async with nueva_sesion() as s, s.begin():
        versiones = []
        for i, did in enumerate(dids):
            v = Version(documento_id=did, crudo_hash=f"h{did}", texto=f"texto {i}", estado=(estados or ["lista"] * len(dids))[i])
            s.add(v)
            await s.flush()
            versiones.append(v.id)
        await s.execute(text("update conversaciones set adjuntos = cast(:a as jsonb) where id = :c"), {"a": str(versiones), "c": cid})
    return dids


async def _decir(cliente, cid: int, frase: str) -> list[tuple[str, dict]]:
    from sse import eventos_sse

    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": frase})).text)
    assert ev[-1][0] == "fin", ev
    return ev


def test_el_atajo_reconoce_los_temas_y_el_plan_sigue_mandando() -> None:
    from magister.api.rutas_documentos import atajo
    from magister.flujo.temas import PeticionTema

    assert atajo("haz un tema de harness", "libre") == PeticionTema("crear", "Harness")
    assert atajo("crea un tema de harness y hazme un plan de estudio", "libre") is None  # el plan, como siempre
    assert atajo("haz un tema de harness", "plan") is None and atajo("haz un tema de harness", "libre", voz=True) is None


async def test_haz_un_tema_propone_con_lo_adjuntado_y_no_crea_nada(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Papers"})).json()["id"]
    a, b, c = await _adjuntados(cid, ["Meta-Harness", "TokenPilot", "Malo"], ["lista", "pendiente", "cuarentena"])
    ev = await _decir(cliente, cid, "haz un tema de harness con estos pdf")
    propuesta = [d for e, d in ev if e == "temas_propuesta"]
    assert propuesta == [{"accion": "crear", "lecturas": [], "temas": [{"nombre": "Harness", "tema_id": None, "documentos": [
        {"documento_id": a, "titulo": "Meta-Harness"}, {"documento_id": b, "titulo": "TokenPilot"}]}]}]
    texto = "".join(d["t"] for e, d in ev if e == "delta")
    assert "**Harness**" in texto and "2 documento(s)" in texto and not texto.startswith("Eco")
    assert (await cliente.get("/api/temas")).json() == []  # nada creado: lo hace el botón
    guardado = (await cliente.get(f"/api/conversaciones/{cid}/mensajes")).json()[-1]
    assert guardado["respuestas_rapidas"]["temas"] == propuesta[0]
    # El botón manda la propuesta tal cual.
    r = await cliente.post("/api/temas/aplicar", json=propuesta[0])
    assert r.status_code == 200 and await _tema_de(a) == r.json()["temas"][0]["id"] and await _tema_de(c) is None


async def test_haz_un_tema_que_ya_existe_lo_reutiliza(cliente) -> None:
    previo = (await cliente.post("/api/temas", json={"nombre": "Harness"})).json()["id"]
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Papers"})).json()["id"]
    ev = await _decir(cliente, cid, "crea un tema de harness")
    (p,) = [d for e, d in ev if e == "temas_propuesta"]
    assert p["temas"] == [{"nombre": "Harness", "tema_id": previo, "documentos": []}]
    assert "Ya tienes" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_meter_sin_adjuntos_lo_dice_y_no_propone(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Papers"})).json()["id"]
    ev = await _decir(cliente, cid, "mete estos papers en harness")
    assert not [1 for e, _ in ev if e == "temas_propuesta"]
    assert "adjúntalos" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_meter_en_un_tema_nuevo(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Papers"})).json()["id"]
    (a,) = await _adjuntados(cid, ["ReAct"])
    ev = await _decir(cliente, cid, "mételos en el tema Agentes")
    (p,) = [d for e, d in ev if e == "temas_propuesta"]
    assert p == {"accion": "meter", "lecturas": [], "temas": [{"nombre": "Agentes", "tema_id": None,
                                                               "documentos": [{"documento_id": a, "titulo": "ReAct"}]}]}
    assert "tema nuevo" in "".join(d["t"] for e, d in ev if e == "delta")


# --- Casos de la revisión -------------------------------------------------------------------------------------------


async def test_aplicar_dos_veces_no_duplica_la_agenda_ni_el_tema(cliente) -> None:
    (a,) = await _documentos("ReAct")
    p = {"accion": "calendario", "temas": [{"nombre": "Agentes", "documentos": [{"documento_id": a}]}],
         "lecturas": [{"fecha": "2026-12-03", "documento_id": a, "tema": "Agentes"}]}
    assert (await cliente.post("/api/temas/aplicar", json=p)).json()["lecturas"] == 1
    r = (await cliente.post("/api/temas/aplicar", json=p)).json()
    assert r["lecturas"] == 0 and r["temas"][0]["creado"] is False
    async with nueva_sesion() as s:
        assert len((await s.scalars(select(Evento))).all()) == 1


async def test_ids_fuera_de_rango_y_nombres_con_nulos(cliente) -> None:
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": "X", "documentos": [{"documento_id": 10**20}]}]})
    assert r.status_code == 422
    assert (await cliente.put("/api/fuentes/documentos/1/tema", json={"tema_id": 10**20})).status_code == 422
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": "Har\u0000ness"}]})
    assert r.status_code == 200 and r.json()["temas"][0]["nombre"] == "Har ness"


async def test_con_dos_temas_que_solo_cambian_en_mayusculas_manda_el_mas_antiguo(cliente) -> None:
    (a,) = await _documentos("ReAct")
    viejo = (await cliente.post("/api/temas", json={"nombre": "Harness"})).json()["id"]
    await cliente.post("/api/temas", json={"nombre": "harness"})
    r = await cliente.post("/api/temas/aplicar", json={"temas": [{"nombre": "HARNESS", "documentos": [{"documento_id": a}]}]})
    assert r.json()["temas"][0]["id"] == viejo
