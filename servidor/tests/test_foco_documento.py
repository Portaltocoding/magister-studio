"""El modo foco sobre un documento (ADR-0024): el atajo del chat, las ideas, el endpoint, las preguntas, la corrección y
el «No lo entiendo» con su escalera (documento, otras fuentes, web). Sin red ni `claude`: el modelo, el buscador y la web
van sustituidos."""

import pytest
from sqlalchemy import text

from magister.api import rutas_foco_documento as rfd
from magister.api.rutas_documentos import atajo
from magister.aprender.corrector import Correccion
from magister.config import ajustes
from magister.datos import preguntas_documento as dp
from magister.flujo.documentos import detectar, pide_foco
from magister.fuentes.ideas import cortar_en_ideas
from magister.material import foco_documento as mat
from magister.trabajos import cola
from magister.trabajos import preguntas_documento as job
from sse import eventos_sse

pytestmark = pytest.mark.anyio

GUIA = "Guia agente cloud.pdf"

# --- La heurística del chat --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("frase", [
    "estudiémoslo en modo foco",
    "Quiero que lo estudiemos con el tutor",
    "modo foco",
    "estudiar esto con el tutor",
    "Estudiemos esto en modo foco, por favor",
    "ponlo en modo foco",
    "vamos a estudiar el documento con el tutor",
    "quiero estudiar el pdf en modo foco",
    "let's study this with the tutor",
    "open it in focus mode",
])
def test_detecta_que_quiere_estudiarlo_en_modo_foco(frase) -> None:
    assert pide_foco(frase)
    p = atajo(frase, "libre")
    assert p is not None and p.clase == "foco"


@pytest.mark.parametrize("frase", [
    "¿qué es el modo foco?",
    "explícame cómo funciona el modo foco",
    "no quiero estudiar esto con el tutor",
    "no quiero modo foco",
    "quiero estudiar para el examen con el tutor",  # no señala nada que estudiar
    "¿puedo usar el modo foco para mi plan de Python?",
    "estudia esto y dame un resumen",
    "explícame el documento que adjunté",
    "hola",
])
def test_no_confunde_una_charla_con_pedir_el_modo_foco(frase) -> None:
    assert not pide_foco(frase)
    assert atajo(frase, "libre") is None


def test_el_documento_el_video_el_plan_y_el_proyecto_mandan_sobre_el_foco() -> None:
    # Pide un documento o un vídeo y, de pasada, estudiar: es el documento (o el vídeo), como antes.
    assert atajo("hazme unas fichas para estudiar esto en modo foco", "libre").tipo == "fichas"
    assert atajo("hazme un vídeo de esto para estudiarlo con el tutor", "libre").tipo == "video"
    assert pide_foco("hazme unas fichas para estudiar esto en modo foco")  # la frase sola sí lo diría: manda quien llama
    assert detectar("hazme unas fichas para estudiar esto en modo foco").tipo == "fichas"
    # Un plan (o guardar, o voz, o otro tipo de conversación) sigue su camino.
    assert atajo("haz un plan de estudio de esto en modo foco", "libre") is None
    assert atajo("quiero un roadmap para estudiar esto con el tutor", "libre") is None
    assert atajo("estudiémoslo en modo foco", "plan") is None
    assert atajo("estudiémoslo en modo foco", "libre", voz=True) is None


# --- Las ideas del documento --------------------------------------------------------------------------------------------

CON_ENCABEZADOS = (
    "# Guía del agente\n\n## Instalar\n" + "Primero descarga el instalador y ejecútalo con permisos de administrador. " * 6 + "\n\n"
    "## Permisos\n" + "El agente opera con permisos mínimos: solo lo necesario para leer la cuenta. " * 6 + "\n\n"
    "```\n# esto es un comentario, no un apartado\nsudo agente instalar\n```\n\n"
    "## Cierre\n" + "Al terminar, revisa los registros del agente. " * 8 + "\n"
)


def test_con_encabezados_cada_apartado_es_una_idea_con_su_texto_literal() -> None:
    ideas = cortar_en_ideas(CON_ENCABEZADOS, "Guía")
    assert [i.titulo for i in ideas] == ["Instalar", "Permisos", "Cierre"]  # el «# Guía» sin cuerpo se junta con el primero
    for i in ideas:
        assert i.texto in CON_ENCABEZADOS  # literal: ni una palabra reescrita
        assert not i.texto.startswith("#")  # la línea del encabezado es el título
    assert "sudo agente instalar" in ideas[1].texto and "# esto es un comentario" in ideas[1].texto  # el código no parte apartados
    assert [i.clave for i in ideas] == ["i1", "i2", "i3"]


def test_sin_encabezados_se_corta_por_paginas_entre_parrafos() -> None:
    parrafos = [f"Párrafo {n}. " + "Una frase corriente del documento que sigue. " * 18 for n in range(12)]
    texto = "\n\n".join(parrafos)
    ideas = cortar_en_ideas(texto, "Sin títulos", pagina=2000)
    assert len(ideas) >= 4 and all(i.titulo.startswith("Parte ") for i in ideas)
    assert " ".join(" ".join(i.texto.split()) for i in ideas) == " ".join(texto.split())  # sin perder ni mover nada
    assert all(len(i.texto) <= 2000 * 2.5 for i in ideas)
    # Cada corte cae entre párrafos.
    assert all(i.texto.rstrip().endswith("sigue.") for i in ideas)


def test_un_apartado_enorme_se_parte_y_un_texto_vacio_no_da_ideas() -> None:
    texto = "# Todo\n\n" + "\n\n".join("Una idea del apartado largo. " * 30 for _ in range(30))
    ideas = cortar_en_ideas(texto, "Libro", pagina=1000)
    assert len(ideas) > 3 and ideas[0].titulo.startswith("Todo (1/")
    assert cortar_en_ideas("   \n\n", "x") == [] and cortar_en_ideas("", "x") == []


def test_el_cierre_de_almohadillas_se_quita_pero_no_la_del_titulo() -> None:
    cuerpo = "Un párrafo con suficiente texto para que el apartado no se junte con el siguiente. " * 3
    texto = f"## Instalar ##\n{cuerpo}\n\n## Programar en C#\n{cuerpo}\n\n## Solo # \n{cuerpo}\n"
    assert [i.titulo for i in cortar_en_ideas(texto, "Guía")] == ["Instalar", "Programar en C#", "Solo"]


def test_un_encabezado_con_miles_de_blancos_no_cuelga_el_corte() -> None:
    import time

    # Con la expresión de antes, 1.000 espacios y tabuladores tardaban unos 40 s (vuelta atrás cúbica).
    texto = "# a" + " \t" * 20_000 + "x\n\n" + "Texto del apartado. " * 20
    antes = time.perf_counter()
    ideas = cortar_en_ideas(texto, "Tabla")
    assert time.perf_counter() - antes < 1
    assert ideas[0].titulo.startswith("a") and len(ideas[0].titulo) <= 200  # el título se recorta a 200


# --- El endpoint -----------------------------------------------------------------------------------------------------------


async def _version(texto: str = CON_ENCABEZADOS, nombre: str = GUIA, estado: str = "lista") -> int:
    from magister.datos import repositorio_fuentes as rf
    from magister.datos.fuentes import Version
    from magister.datos.sesion import nueva_sesion

    f = await rf.fuente_o_nueva("Adjuntos del chat", "pdf", 3)
    async with nueva_sesion() as s, s.begin():
        d = await rf.documento_o_nuevo(s, f.id, f"subida/{nombre}", nombre, None)
        v = Version(documento_id=d.id, hash=nombre + estado, crudo_hash=nombre + estado, estado=estado, texto=texto)
        s.add(v)
        await s.flush()
        return v.id


async def test_el_documento_sale_con_la_forma_de_una_leccion(cliente) -> None:
    vid = await _version()
    r = await cliente.get(f"/api/foco/documento/{vid}")
    assert r.status_code == 200
    d = r.json()
    assert set(d) >= {"plan_id", "leccion_clave", "titulo", "tema", "definiciones", "formulas", "bloques", "calentamiento"}
    assert d["plan_id"] is None and d["calentamiento"] is None and d["titulo"] == GUIA and d["documento"] == {"version_id": vid}
    assert [b["titulo"] for b in d["bloques"]] == ["Instalar", "Permisos", "Cierre"]
    assert all(set(b) == {"clave", "titulo", "texto", "pregunta"} and b["pregunta"] is None for b in d["bloques"])
    assert "permisos mínimos" in d["bloques"][1]["texto"]
    # Primera vez: sin preguntas, `preparando` y un trabajo en la cola (uno solo, aunque se pregunte de nuevo).
    assert d["preparando"] is True and d["error_preguntas"] is False
    assert (await cliente.get(f"/api/foco/documento/{vid}")).json()["preparando"] is True
    t = await cola.coger("prueba")
    assert t is not None and t.tipo == "preguntas_documento" and t.parametros == {"version_id": vid}
    assert await cola.coger("prueba2") is None


async def test_para_leer_sale_el_texto_entero_sin_pedir_preguntas(cliente) -> None:
    vid = await _version()
    r = await cliente.get(f"/api/foco/documento/{vid}/texto")
    assert r.status_code == 200
    assert r.json() == {"version_id": vid, "titulo": GUIA, "texto": CON_ENCABEZADOS}  # entero y literal, sin trocear
    assert await cola.coger("prueba") is None  # leer no gasta cuota: no se encola ninguna comprobación
    assert (await cliente.get("/api/foco/documento/99999/texto")).status_code == 404
    assert (await cliente.get(f"/api/foco/documento/{await _version('  ', 'Vacio.pdf')}/texto")).status_code == 422
    retirada = await _version("Texto.", "Viejo.pdf", estado="retirada")
    assert (await cliente.get(f"/api/foco/documento/{retirada}/texto")).status_code == 404


async def test_un_documento_que_no_existe_o_sin_texto(cliente) -> None:
    assert (await cliente.get("/api/foco/documento/99999")).status_code == 404
    vacio = await _version("  \n", "Vacio.pdf")
    assert (await cliente.get(f"/api/foco/documento/{vacio}")).status_code == 422
    cuarentena = await _version("Algo de texto largo.", "Raro.pdf", estado="cuarentena")
    assert (await cliente.get(f"/api/foco/documento/{cuarentena}")).status_code == 404


@pytest.fixture
def modelo_falso(monkeypatch):
    """`estructurar` (preguntas) y `generar` (explicaciones) sustituidos; guarda lo que habría visto el modelo."""
    vistos: list[str] = []

    async def estructurar(sistema, entrada, Modelo, reglas=None, *a, **k):
        vistos.append(sistema)
        import re

        claves = re.findall(r'<idea clave="(i\d+)"', sistema)
        r = Modelo(preguntas=[{"clave": c, "enunciado": f"¿Qué dice la idea {c}?", "fantasma": f"La idea {c} dice lo que dice el texto. Repasa: {c}"}
                              for c in claves])
        assert not reglas(r)  # el falso cumple las reglas
        return r

    monkeypatch.setattr(mat, "estructurar", estructurar)
    return vistos


async def _correr_trabajo() -> None:
    t = await cola.coger("prueba")
    assert t is not None
    await job.ejecutar(t.id, t.parametros)
    await cola.terminar(t.id, "hecho")


async def test_las_preguntas_se_generan_una_vez_y_luego_salen_en_el_documento(cliente, modelo_falso) -> None:
    from magister.seguridad.entrada import MARCADOR

    vid = await _version()
    assert (await cliente.get(f"/api/foco/documento/{vid}")).json()["preparando"] is True
    await _correr_trabajo()
    assert '<idea clave="i1" titulo="Instalar">' in modelo_falso[0]
    assert "permisos mínimos" in modelo_falso[0].replace(MARCADOR, " ")  # lo recibe marcado como texto de fuera
    d = (await cliente.get(f"/api/foco/documento/{vid}")).json()
    assert d["preparando"] is False and d["error_preguntas"] is False
    assert [b["pregunta"]["enunciado"] for b in d["bloques"]] == [f"¿Qué dice la idea i{k}?" for k in (1, 2, 3)]
    assert d["bloques"][0]["pregunta"]["pregunta_id"] == f"doc-{vid}-i1" and d["bloques"][0]["pregunta"]["concepto_id"] == "i1"
    assert "fantasma" not in d["bloques"][0]["pregunta"] and "La idea i1" not in str(d)  # la respuesta no viaja al visor
    # Abrirlo otra vez no pide nada (ni gasta cuota): sin trabajo nuevo.
    await cliente.get(f"/api/foco/documento/{vid}")
    assert await cola.coger("otra") is None
    # Repetir el trabajo es idempotente: ni duplica filas ni vuelve a llamar al modelo (todo estaba hecho).
    n = len(modelo_falso)
    await job.ejecutar(1, {"version_id": vid})
    assert len(modelo_falso) == n and len(await dp.de_version(vid)) == 3


async def test_solo_las_primeras_ideas_llevan_pregunta_y_las_demas_no_la_esperan(cliente, modelo_falso, monkeypatch) -> None:
    monkeypatch.setattr(ajustes, "foco_preguntas_max", 2)
    vid = await _version()
    await cliente.get(f"/api/foco/documento/{vid}")
    await _correr_trabajo()
    d = (await cliente.get(f"/api/foco/documento/{vid}")).json()
    assert [b["pregunta"] is not None for b in d["bloques"]] == [True, True, False] and d["preparando"] is False


async def test_si_el_trabajo_falla_no_se_reintenta_solo_y_hay_boton(cliente) -> None:
    vid = await _version()
    await cliente.get(f"/api/foco/documento/{vid}")
    t = await cola.coger("prueba")
    await cola.terminar(t.id, "fallido", "el modelo no contestó")
    d = (await cliente.get(f"/api/foco/documento/{vid}")).json()
    assert d["preparando"] is False and d["error_preguntas"] is True and all(b["pregunta"] is None for b in d["bloques"])
    assert await cola.coger("otra") is None  # abrirlo no vuelve a gastar cuota
    assert (await cliente.post(f"/api/foco/documento/{vid}/preguntas")).json() == {"preparando": True}
    assert (await cola.coger("otra")) is not None


async def test_la_migracion_crea_la_tabla_y_la_pregunta_es_unica_por_version_y_clave(cliente) -> None:
    from pathlib import Path

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migraciones"))
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1 and script.get_revision("a7c3e91b5d28").down_revision == "e4a8c1d6b7f3"
    vid = await _version()
    await dp.guardar(vid, [("i1", "¿Uno?", "Uno, uno, uno, uno, uno.")])
    await dp.guardar(vid, [("i1", "¿Uno otra vez?", "Cambiada, cambiada, cambiada.")])  # mismo (versión, clave): actualiza
    from magister.datos.sesion import nueva_sesion

    async with nueva_sesion() as s:
        n = await s.scalar(text("select count(*) from preguntas_documento where version_id = :v"), {"v": vid})
    assert n == 1 and (await dp.una(vid, "i1")).enunciado == "¿Uno otra vez?"
    # Si se borra la versión, sus preguntas se van con ella.
    async with nueva_sesion() as s, s.begin():
        await s.execute(text("delete from versiones where id = :v"), {"v": vid})
    assert await dp.de_version(vid) == {}


# --- La corrección ---------------------------------------------------------------------------------------------------------


async def _con_preguntas(cliente, modelo_falso) -> int:
    vid = await _version()
    await cliente.get(f"/api/foco/documento/{vid}")
    await _correr_trabajo()
    return vid


async def test_corregir_usa_el_texto_de_la_idea_y_la_referencia_sin_tocar_el_repaso(cliente, modelo_falso, monkeypatch) -> None:
    vid = await _con_preguntas(cliente, modelo_falso)
    vistos: list = []

    async def corregir(pregunta, referencia, fragmentos, respuesta):
        vistos.append((pregunta, referencia, fragmentos, respuesta))
        return Correccion(nota="perfecta"), "corrector@x"

    monkeypatch.setattr(rfd, "corregir", corregir)
    r = await cliente.post("/api/foco/documento/intentos", json={"version_id": vid, "clave": "i2", "respuesta": "Permisos mínimos.", "confianza": 0.75})
    ev = eventos_sse(r.text)
    assert [e for e, _ in ev] == ["nota", "delta", "fin"]  # la misma forma que /api/practica/intentos
    assert ev[0][1]["nota"] == "perfecta" and "Perfecta" in ev[1][1]["t"]
    pregunta, referencia, fragmentos, respuesta = vistos[0]
    assert pregunta == "¿Qué dice la idea i2?" and "La idea i2 dice" in referencia and respuesta == "Permisos mínimos."
    assert "permisos mínimos: solo lo necesario" in fragmentos[0]  # el contexto es el texto literal de ESA idea
    # No hay intento, ni servida, ni nada en las tablas del plan.
    from magister.datos.sesion import nueva_sesion

    async with nueva_sesion() as s:
        for tabla in ("intentos", "servidas", "preguntas", "planes"):
            assert await s.scalar(text(f"select count(*) from {tabla}")) == 0, tabla


async def test_corregir_un_fallo_explica_con_el_modelo_y_las_entradas_malas_se_rechazan(cliente, modelo_falso, monkeypatch) -> None:
    vid = await _con_preguntas(cliente, modelo_falso)

    async def corregir(pregunta, referencia, fragmentos, respuesta):
        return Correccion(nota="parcial", ideas_ausentes=["los permisos mínimos"], tipo_error="incompleta"), "corrector@x"

    async def generar(sistema, turnos, tarea=None):
        assert "La idea i1 dice" in sistema  # la referencia llega al explicador
        yield "Te faltó "
        yield "lo de los permisos."

    monkeypatch.setattr(rfd, "corregir", corregir)
    monkeypatch.setattr(rfd, "generar", generar)
    ev = eventos_sse((await cliente.post("/api/foco/documento/intentos", json={"version_id": vid, "clave": "i1", "respuesta": "No sé"})).text)
    assert ev[0] == ("nota", {"nota": "parcial", "ideas_ausentes": ["los permisos mínimos"], "errores": []})
    assert "".join(d["t"] for e, d in ev if e == "delta") == "Te faltó lo de los permisos." and ev[-1][0] == "fin"
    # Una pregunta que no existe (idea sin pregunta): un evento de error, no un 500.
    ev = eventos_sse((await cliente.post("/api/foco/documento/intentos", json={"version_id": vid, "clave": "i9", "respuesta": "x"})).text)
    assert ev[0][0] == "error"
    assert (await cliente.post("/api/foco/documento/intentos", json={"version_id": vid, "clave": "i1", "respuesta": "  "})).status_code == 422


# --- «No lo entiendo»: el documento, tus otras fuentes, la web ---------------------------------------------------------------


def _modelo_en_orden(monkeypatch, respuestas: list[str]) -> list[str]:
    """`generar` que contesta lo que toque en cada llamada y guarda los sistemas que vio."""
    vistos: list[str] = []

    async def generar(sistema, turnos, tarea=None):
        vistos.append(sistema)
        yield respuestas[len(vistos) - 1]

    monkeypatch.setattr(mat, "generar", generar)
    return vistos


async def _explicar(buscar_fuentes, buscar_web, accion="pregunta", pregunta="¿qué es un token de acceso?"):
    return await mat.explicar_parrafo(
        titulo_idea="Permisos", apartado="El agente opera con permisos mínimos.", parrafo="El agente opera con permisos mínimos.",
        accion=accion, pregunta=pregunta, alumno="Adulto.", idioma="es",
        pedidos={"facil": "Dímelo más fácil."}, buscar_fuentes=buscar_fuentes, buscar_web=buscar_web)


def test_la_regla_de_insuficiente_es_la_marca_o_el_vacio() -> None:
    assert mat.insuficiente(mat.NO_CUBRE) and mat.insuficiente("  ") and mat.insuficiente(f"No sé. {mat.NO_CUBRE}")
    assert not mat.insuficiente("El documento dice que los permisos son mínimos.")


async def test_si_el_documento_basta_no_se_busca_nada(monkeypatch) -> None:
    vistos = _modelo_en_orden(monkeypatch, ["Según el apartado, el agente solo usa lo necesario."])
    llamadas: list = []

    async def fuentes(c):
        llamadas.append(("fuentes", c))
        return []

    async def web(c):
        llamadas.append(("web", c))
        return []

    e = await _explicar(fuentes, web)
    assert e.origen == "documento" and e.fuentes == [] and "solo usa lo necesario" in e.texto
    assert llamadas == [] and len(vistos) == 1 and mat.NO_CUBRE in vistos[0]  # la regla va en el prompt


async def test_si_el_documento_no_basta_busca_en_tus_otras_fuentes_y_cita_de_donde_sale(monkeypatch) -> None:
    from magister.seguridad.entrada import MARCADOR

    vistos = _modelo_en_orden(monkeypatch, [mat.NO_CUBRE, "Un token de acceso es una credencial temporal [77]. Y [99] no existe."])
    consultas: list[str] = []

    async def fuentes(c):
        consultas.append(c)
        return [{"id": 77, "texto": "Un token de acceso es una credencial temporal que prueba quién eres.", "titulo": "Apuntes de IAM", "tipo": "vault"}]

    async def web(c):
        raise AssertionError("no hacía falta la web")

    e = await _explicar(fuentes, web)
    assert e.origen == "fuentes" and consultas == ["¿qué es un token de acceso?"]
    assert "[Apuntes de IAM]" in e.texto and "[77]" not in e.texto and "[99]" not in e.texto  # la marca se cambia por el título; la inventada se quita
    assert [o.titulo for o in e.fuentes] == ["Apuntes de IAM"] and e.fuentes[0].tipo == "fuente"
    assert "credencial temporal que prueba" in vistos[1].replace(MARCADOR, " ") and "<fuente_externa" in vistos[1]  # lo de fuera, marcado


async def test_si_tampoco_las_fuentes_la_web_y_cita_la_pagina(monkeypatch) -> None:
    vistos = _modelo_en_orden(monkeypatch, [mat.NO_CUBRE, mat.NO_CUBRE, "Es una credencial temporal ([w1])."])

    async def fuentes(c):
        return [{"id": 5, "texto": "Algo que no tiene que ver.", "titulo": "Otra cosa", "tipo": "pdf"}]

    async def web(c):
        return [{"titulo": "OAuth en pocas palabras", "url": "https://ejemplo.org/oauth", "extracto": "Un access token es una credencial."}]

    e = await _explicar(fuentes, web)
    assert e.origen == "web" and "[OAuth en pocas palabras, web]" in e.texto
    assert e.a_dict()["fuentes"] == [{"marca": "w1", "titulo": "OAuth en pocas palabras", "tipo": "web", "url": "https://ejemplo.org/oauth"}]
    assert len(vistos) == 3 and "<pagina_web" in vistos[2] and "<fragmentos_de_tus_fuentes>" in vistos[2]  # la web ve también lo de tus fuentes


async def test_sin_nada_en_ningun_escalon_lo_dice_sin_inventar(monkeypatch) -> None:
    vistos = _modelo_en_orden(monkeypatch, [mat.NO_CUBRE, mat.NO_CUBRE])

    async def sin(c):
        return []

    async def cae(c):
        raise RuntimeError("sin red")

    e = await _explicar(sin, cae)
    assert e.origen == "nada" and "no lo cubre el documento" in e.texto and len(vistos) == 1
    # Sin buscadores (por ejemplo, apagados), lo mismo.
    assert (await _explicar(None, None)).origen == "nada"


async def test_comprobar_se_corrige_con_el_documento_y_no_escala(monkeypatch) -> None:
    _modelo_en_orden(monkeypatch, [f"{mat.NO_CUBRE} Te falta lo de mínimos."])

    async def fuentes(c):
        raise AssertionError("comprobar no busca fuera")

    e = await _explicar(fuentes, fuentes, accion="comprobar", pregunta="Que usa permisos")
    assert e.origen == "documento" and e.texto == "Te falta lo de mínimos."


async def test_el_endpoint_del_parrafo_guarda_las_de_serie_y_no_las_preguntas(cliente, monkeypatch) -> None:
    vid = await _version()
    vistos = _modelo_en_orden(monkeypatch, ["El agente solo usa lo necesario.", mat.NO_CUBRE, "Es una credencial [w1].", "Otra respuesta."])

    async def fuentes(c):
        return []

    async def web(c):
        return [{"titulo": "Una web", "url": "https://ejemplo.org/x", "extracto": "texto"}]

    monkeypatch.setattr(rfd, "construir_buscar_fuentes", lambda v: fuentes)
    monkeypatch.setattr(rfd, "construir_buscar_web", lambda: web)
    cuerpo = {"clave": "i2", "parrafo": "El agente opera con permisos mínimos: solo lo necesario.", "accion": "facil"}
    r1 = (await cliente.post(f"/api/foco/documento/{vid}/parrafo", json=cuerpo)).json()
    r2 = (await cliente.post(f"/api/foco/documento/{vid}/parrafo", json=cuerpo)).json()
    assert r1["origen"] == "documento" and r1 == r2 and len(vistos) == 1  # la de serie se guarda: no se paga dos veces
    # El apartado que se le da al modelo es el texto de ESA idea.
    assert "El agente opera con permisos mínimos" in vistos[0] and "Primero descarga el instalador" not in vistos[0]
    p = (await cliente.post(f"/api/foco/documento/{vid}/parrafo", json={**cuerpo, "accion": "pregunta", "pregunta": "¿qué es un token?"})).json()
    assert p["origen"] == "web" and p["fuentes"][0]["url"] == "https://ejemplo.org/x" and "[Una web, web]" in p["texto"]
    assert (await cliente.post(f"/api/foco/documento/{vid}/parrafo", json={**cuerpo, "accion": "pregunta"})).status_code == 400
    assert (await cliente.post(f"/api/foco/documento/{vid}/parrafo", json={**cuerpo, "clave": "i9"})).status_code == 400


async def test_sin_clave_el_parrafo_encuentra_su_idea(cliente, monkeypatch) -> None:
    # El lector de documentos lee por bloques de página: no sabe la idea y manda el párrafo tal cual sale del PDF.
    vid = await _version()
    vistos = _modelo_en_orden(monkeypatch, ["Solo lo necesario."])

    async def nada(c):
        return []

    monkeypatch.setattr(rfd, "construir_buscar_fuentes", lambda v: nada)
    monkeypatch.setattr(rfd, "construir_buscar_web", lambda: nada)
    cuerpo = {"parrafo": "El agente opera con\npermisos mínimos:   solo lo\nnecesario.", "accion": "porque"}
    r = await cliente.post(f"/api/foco/documento/{vid}/parrafo", json=cuerpo)
    assert r.status_code == 200 and r.json()["origen"] == "documento"
    assert "El agente opera con permisos mínimos" in vistos[0] and "Primero descarga el instalador" not in vistos[0]


# --- El chat: «estudiémoslo en modo foco» --------------------------------------------------------------------------------


async def _adjuntar(cid: int, versiones: list[int]) -> None:
    from magister.datos.sesion import nueva_sesion

    async with nueva_sesion() as s, s.begin():
        await s.execute(text("update conversaciones set adjuntos = cast(:a as jsonb) where id = :c"), {"a": str(versiones), "c": cid})


async def test_en_el_chat_sale_el_boton_con_el_documento_mas_reciente(cliente) -> None:
    v1, v2 = await _version(nombre="Primero.pdf"), await _version("Otro texto distinto para el segundo documento.", "Segundo.pdf")
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Foco"})).json()["id"]
    await _adjuntar(cid, [v1])
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "estudiémoslo en modo foco"})).text)
    assert ev[0][0] == "inicio" and ev[-1][0] == "fin"
    foco = [d for e, d in ev if e == "foco_documento"]
    assert foco == [{"documentos": [{"version_id": v1, "titulo": "Primero.pdf"}]}]
    texto = "".join(d["t"] for e, d in ev if e == "delta")
    assert "Primero.pdf" in texto and not texto.startswith("Eco")  # lo contestó la app, no el tutor
    assert not [1 for e, _ in ev if e == "documento"] and await cola.coger("nadie") is None  # ni documento ni trabajo
    # Se guarda con el mensaje: al recargar, el botón sigue.
    guardado = (await cliente.get(f"/api/conversaciones/{cid}/mensajes")).json()[-1]
    assert guardado["respuestas_rapidas"] == {"foco": {"documentos": [{"version_id": v1, "titulo": "Primero.pdf"}]}}
    # Con dos adjuntos, uno por documento y el último adjuntado primero.
    await _adjuntar(cid, [v1, v2])
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "quiero que lo estudiemos con el tutor"})).text)
    docs = [d for e, d in ev if e == "foco_documento"][0]["documentos"]
    assert [d["version_id"] for d in docs] == [v2, v1] and "varios" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_sin_adjunto_explica_como_adjuntar_y_no_roba_otros_pedidos(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Vacío"})).json()["id"]
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "modo foco"})).text)
    assert "adjúntalo" in "".join(d["t"] for e, d in ev if e == "delta") and not [1 for e, _ in ev if e == "foco_documento"]
    # Una pregunta sobre el modo foco sigue al tutor (el motor eco devuelve «Eco: …»).
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "¿qué es el modo foco?"})).text)
    assert "".join(d["t"] for e, d in ev if e == "delta").startswith("Eco")
    # Y un plan sigue su flujo, no el atajo.
    assert atajo("haz un plan de estudio de esto en modo foco", "libre") is None
