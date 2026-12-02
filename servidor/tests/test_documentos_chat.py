"""Los documentos que el chat de Estudio libre prepara a petición («dame el PDF», «las fichas», «unas diapositivas») y el
borrador de proyecto con su botón. Sin red ni `claude`: motor eco, buscador falso, `estructurar` y el pintado sustituidos."""

from pathlib import Path

import pytest
from sqlalchemy import text

from magister.cerebro.contratos import BuscadorFalso
from magister.config import ajustes
from magister.datos import documentos_chat as dd
from magister.flujo import documentos as doc
from magister.flujo.documentos import detectar, pide_proyecto
from magister.material import documento_chat as mat
from magister.trabajos import cola
from magister.trabajos import documento_chat as job
from sse import eventos_sse

pytestmark = pytest.mark.anyio

GUIA = "Guia agente cloud.pdf"


# --- La heurística: sin modelo, en español y en inglés ----------------------------------------------------------------


@pytest.mark.parametrize("frase,tipo", [
    ("oye, dame el PDF", "apuntes"),
    ("Dame un PDF de apuntes de esto", "apuntes"),
    ("hazme un resumen en PDF de lo que hemos visto", "apuntes"),
    ("pásame esto a PDF", "apuntes"),
    ("¿me das un esquema descargable de lo de los permisos?", "apuntes"),
    ("quiero un resumen imprimible", "apuntes"),
    ("give me a PDF of this", "apuntes"),
    ("can you make a downloadable summary of the last answer?", "apuntes"),
    ("dame la ficha", "fichas"),
    ("hazme unas fichas de repaso de esto", "fichas"),
    ("quiero unas fichas para repasar", "fichas"),
    ("make me some flashcards", "fichas"),
    ("necesito unas diapositivas del apartado 2", "diapositivas"),
    ("prepárame una presentación de esto", "diapositivas"),
    ("can you create slides about this?", "diapositivas"),
    ("I want a slide deck on what we covered", "diapositivas"),
    ("haz un vídeo de esto", "video"),
    ("Hazme un vídeo del guion", "video"),
    ("quiero un vídeo de esto", "video"),
    ("oye, prepárame un video de 3 minutos con lo que te he adjuntado", "video"),
    ("¿puedes hacer un vídeo con este guion paso a paso?", "video"),
    ("hazme un vídeo de las diapositivas", "video"),  # el vídeo se pide, no las diapositivas
    ("hazme unas diapositivas del vídeo", "diapositivas"),
    ("make a video of this", "video"),
    ("can you make me a video from this guide?", "video"),
    ("I want a video of this", "video"),
    ("give me an animated video about what we covered", "video"),
])
def test_detecta_el_documento_que_se_pide(frase, tipo) -> None:
    p = detectar(frase)
    assert p is not None and p.clase == "documento" and p.tipo == tipo


@pytest.mark.parametrize("frase", [
    "dame un resumen del PDF",  # habla del PDF adjuntado: no pide uno
    "¿qué dice el PDF sobre los permisos?",
    "explícame las diapositivas que adjunté",
    "quiero entender las fichas técnicas",
    "no quiero un PDF, solo explícamelo",
    "hazme un resumen",  # en texto, en el chat
    "cuéntame qué es una ficha primaria",
    "give me an example of a flashcard system",
    "qué es un PDF",
    "explícame el vídeo que adjunté",
    "dame un resumen del vídeo",
    "¿qué dice el vídeo sobre los permisos?",
    "quiero entender el vídeo",
    "no quiero un vídeo, solo explícamelo",
    "give me an example of a video script",
    "vi un vídeo ayer y no lo entendí",
])
def test_no_confunde_preguntas_con_peticiones(frase) -> None:
    assert detectar(frase) is None


def test_lo_ambiguo_ofrece_los_tipos() -> None:
    for frase in ("hazme algo de esto", "dame un documento de esto", "make me something about this"):
        p = detectar(frase)
        assert p is not None and p.clase == "ambiguo", frase
    op = doc.opciones_de_tipos("es")["opciones"]
    assert [o["etiqueta"] for o in op] == ["PDF de apuntes", "Fichas", "Diapositivas", "Vídeo"]
    # Cada respuesta rápida es un mensaje que ya dice qué documento es.
    assert [detectar(o["valor"]).tipo for o in op] == ["apuntes", "fichas", "diapositivas", "video"]
    en = doc.opciones_de_tipos("en")["opciones"]
    assert [detectar(o["valor"]).tipo for o in en] == ["apuntes", "fichas", "diapositivas", "video"]


def test_el_alcance_lo_ultimo() -> None:
    assert detectar("dame el PDF de lo último que me has explicado").alcance == "ultimo"
    assert detectar("dame el PDF de esto").alcance == "todo"


@pytest.mark.parametrize("frase", ["quiero un proyecto paso a paso de esto", "hazme un proyecto práctico con esto",
                                   "can you give me a step by step project from this?", "dame un proyecto guiado de esto"])
def test_detecta_el_proyecto(frase) -> None:
    assert pide_proyecto(frase)


@pytest.mark.parametrize("frase", ["no quiero un proyecto de esto", "¿qué es un proyecto en Jira?", "explícame esto"])
def test_no_confunde_el_proyecto(frase) -> None:
    assert not pide_proyecto(frase)


def test_el_plan_gana_al_atajo() -> None:
    from magister.api.rutas_documentos import atajo

    pide_todo = "quiero que hagamos un roadmap de aprendizaje de esto y un proyecto paso a paso para que haga un programa de esto"
    assert atajo(pide_todo, "libre") is None  # sigue por el flujo del plan, como siempre
    assert atajo("dame el PDF", "plan") is None and atajo("dame el PDF", "libre", voz=True) is None
    assert atajo("dame el PDF", "libre").tipo == "apuntes"


# --- El chat: el atajo, el trabajo en la cola y el documento en la conversación --------------------------------------


async def _conversacion_con_respuesta(cliente) -> int:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Cloud"})).json()["id"]
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "explícame los permisos IAM"})
    assert eventos_sse(r.text)[-1][0] == "fin"
    return cid


async def test_pedir_un_pdf_crea_el_documento_y_el_trabajo(cliente) -> None:
    cid = await _conversacion_con_respuesta(cliente)
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "oye, dame el PDF de apuntes de esto"})
    ev = eventos_sse(r.text)
    assert [e for e, _ in ev][0] == "inicio" and ev[-1][0] == "fin"
    docs = [d["documento"] for e, d in ev if e == "documento"]
    assert len(docs) == 1 and docs[0]["tipo"] == "apuntes" and docs[0]["estado"] == "pendiente" and docs[0]["trabajo_id"]
    texto = "".join(d["t"] for e, d in ev if e == "delta")
    assert "PDF de apuntes" in texto and not texto.startswith("Eco")  # lo contestó la app: no llamó al tutor
    # El trabajo está en la cola, con su documento.
    t = await cola.leer(docs[0]["trabajo_id"])
    assert t["tipo"] == "documento_chat" and t["estado"] == "pendiente"
    # Pedir lo mismo dos veces no duplica el trabajo (misma clave por documento), pero sí es otro documento.
    # Al recargar, el documento sigue en la conversación, enlazado a la respuesta que lo lleva.
    guardados = (await cliente.get(f"/api/conversaciones/{cid}/documentos")).json()
    assert [d["id"] for d in guardados] == [docs[0]["id"]]
    assert guardados[0]["mensaje_id"] == ev[-1][1]["mensaje_id"]
    assert guardados[0]["progreso"] is not None or guardados[0]["estado"] == "pendiente"
    # Y en la lista general (Mis notas), con el título de la conversación.
    todos = (await cliente.get("/api/documentos")).json()
    assert todos[0]["id"] == docs[0]["id"] and todos[0]["origen"] == "Cloud"


async def test_el_documento_sale_en_el_idioma_en_que_escribes(cliente) -> None:
    cid = await _conversacion_con_respuesta(cliente)
    await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "please give me a PDF of this, thank you"})
    d = (await cliente.get(f"/api/conversaciones/{cid}/documentos")).json()[0]
    assert (await dd.leer(d["id"])).idioma == "en"
    await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "ahora dame las fichas de esto, por favor"})
    d2 = (await cliente.get(f"/api/conversaciones/{cid}/documentos")).json()[1]
    assert (await dd.leer(d2["id"])).idioma == "es" and d2["tipo"] == "fichas"


async def test_lo_ambiguo_ofrece_botones_y_se_guardan(cliente) -> None:
    cid = await _conversacion_con_respuesta(cliente)
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "hazme algo de esto"})
    ev = eventos_sse(r.text)
    op = [d for e, d in ev if e == "opciones"]
    assert len(op) == 1 and [o["etiqueta"] for o in op[0]["opciones"]] == ["PDF de apuntes", "Fichas", "Diapositivas", "Vídeo"]
    assert not [1 for e, _ in ev if e == "documento"]
    guardado = (await cliente.get(f"/api/conversaciones/{cid}/mensajes")).json()[-1]
    assert [o["etiqueta"] for o in guardado["respuestas_rapidas"]["opciones"]] == ["PDF de apuntes", "Fichas", "Diapositivas", "Vídeo"]


async def test_sin_de_donde_sacarlo_no_hay_trabajo(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "Vacío"})).json()["id"]
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "dame el PDF"})
    ev = eventos_sse(r.text)
    assert "adjunta" in "".join(d["t"] for e, d in ev if e == "delta")
    assert not [1 for e, _ in ev if e == "documento"] and (await cliente.get("/api/documentos")).json() == []


async def test_borrar_la_conversacion_borra_sus_documentos_y_ficheros(cliente) -> None:
    cid = await _conversacion_con_respuesta(cliente)
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "dame las fichas de esto"})
    doc_id = [d for e, d in eventos_sse(r.text) if e == "documento"][0]["documento"]["id"]
    (dd.carpeta(doc_id) / "documento.pdf").write_bytes(b"%PDF-1.4")
    assert (await cliente.delete(f"/api/conversaciones/{cid}")).status_code == 204
    assert (await cliente.get("/api/documentos")).json() == [] and not (Path(ajustes.salidas) / "chat" / str(doc_id)).exists()


# --- El documento se construye con los adjuntos y el historial ---------------------------------------------------------


def buscador_con_guia() -> BuscadorFalso:
    b = BuscadorFalso()
    b.documentos = {11: (GUIA, ["Agentes > Herramientas", "Cloud > Permisos IAM"],
                         ["Un agente cloud opera la cuenta con permisos mínimos.", "IAM decide quién hace qué."])}
    return b


class _Vistos(list):
    tarea: list
    reglas: list


GUION_MODELO = {
    "titulo": "Instalar el agente", "fondo": "liso",
    "partes": [{"nombre": "Preparar", "ideas": [{"nombre": "Requisitos", "que": "Lo que hace falta"}]}],
    "tramos": [
        {"concepto": "Mapa", "tesis": "El camino entero", "momento": "mapa", "narracion": "Vamos a instalar el agente paso a paso.",
         "escena": {"tipo": "tablero", "actual": 0}},
        {"concepto": "Requisitos", "tesis": "Qué necesitas", "momento": "intuicion", "narracion": "Primero, mira qué necesitas.",
         "escena": {"tipo": "pasos", "pasos": [{"texto": "Cuenta cloud"}, {"texto": "Permisos mínimos"}]}},
        {"concepto": "Repaso", "tesis": "Lo esencial", "momento": "repaso", "narracion": "Y eso es todo lo esencial.",
         "escena": {"tipo": "pasos", "pasos": [{"texto": "Instalar"}, {"texto": "Probar"}]}},
    ],
}


@pytest.fixture
def cuerpo_falso(monkeypatch):
    """`estructurar` y el pintado sustituidos: el sistema que habría visto el modelo queda en `vistos`."""
    vistos = _Vistos()
    vistas_tarea: list = []
    vistas_reglas: list = []
    vistos.tarea, vistos.reglas = vistas_tarea, vistas_reglas

    async def estructurar(sistema, entrada, Modelo, *a, **k):
        vistos.append(sistema)
        n = Modelo.__name__
        if n == "ApuntesChat":
            return Modelo(titulo="Permisos IAM", definiciones=[{"termino": "IAM", "definicion": "Quién hace qué"}],
                          bloques=[{"titulo": "Mínimos", "texto": "Un agente opera con **permisos mínimos**."}],
                          repaso=[{"enunciado": "¿Qué decide IAM?", "fantasma": "Quién hace qué."}])
        if n == "FichasChat":
            return Modelo(titulo="Fichas IAM", tarjetas=[{"enunciado": f"Pregunta {i}", "fantasma": f"Respuesta {i}"} for i in range(4)])
        if n == "PresentacionChat":
            return Modelo(titulo="IAM en cinco minutos", diapositivas=[
                {"titulo": "Mapa", "lineas": ["Permisos", "Roles"], "nota": "Qué vemos."},
                {"titulo": "Permisos mínimos", "lineas": ["Mínimos: solo lo necesario"], "clave": "Menos es más", "nota": "Explica."}])
        if n == "GuionGraficoModelo":
            vistas_tarea.append(k.get("tarea"))
            if k.get("reglas"):  # las reglas del vídeo de una lección también valen aquí (el presupuesto sale de los minutos)
                vistas_reglas.append(k["reglas"](Modelo(**GUION_MODELO)))
            return Modelo(**GUION_MODELO)
        return Modelo(nombre="Agente de permisos IAM", idea="Quiero construir un agente que revise los permisos IAM de mi cuenta.")

    async def pintar(md, plan_id, clave, nombre="apuntes", estilo="libro", carpeta=None):
        from magister.material.render import Render

        (carpeta / f"{nombre}.md").write_text(md, encoding="utf-8")
        (carpeta / f"{nombre}.pdf").write_bytes(b"%PDF-1.4 falso")
        return Render(carpeta / f"{nombre}.pdf", None, 2)

    async def pintar_marp(marp, plan_id, clave, carpeta=None, idioma="es"):
        (carpeta / "diapositivas.md").write_text(marp, encoding="utf-8")
        (carpeta / "diapositivas.html").write_text("<html>falso</html>", encoding="utf-8")
        (carpeta / "diapositivas.pdf").write_bytes(b"%PDF-1.4 falso")
        return {"md": str(carpeta / "diapositivas.md"), "html": str(carpeta / "diapositivas.html"), "pdf": str(carpeta / "diapositivas.pdf")}

    monkeypatch.setattr(mat, "estructurar", estructurar)
    monkeypatch.setattr(mat, "pintar", pintar)
    monkeypatch.setattr(mat, "pintar_marp", pintar_marp)
    return vistos


async def _documento(cliente, monkeypatch, frase: str, adjuntos: list[int] | None = None, b: BuscadorFalso | None = None) -> tuple[int, dict]:
    """Conversación con una respuesta del tutor (y adjuntos), la petición y el trabajo corrido a mano."""
    monkeypatch.setattr(job, "buscador", lambda: b or buscador_con_guia())
    cid = await _conversacion_con_respuesta(cliente)
    if adjuntos:
        from magister.datos.sesion import nueva_sesion

        async with nueva_sesion() as s, s.begin():
            await s.execute(text("update conversaciones set adjuntos = cast(:a as jsonb) where id = :c"),
                            {"a": str(adjuntos), "c": cid})
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": frase})
    d = [d for e, d in eventos_sse(r.text) if e == "documento"][0]["documento"]
    t = await cola.coger("prueba")
    assert t is not None and t.tipo == "documento_chat"
    await job.ejecutar(t.id, t.parametros)
    return cid, d


async def test_los_apuntes_salen_de_los_adjuntos_y_de_la_conversacion(cliente, cuerpo_falso, monkeypatch) -> None:
    from magister.seguridad.entrada import MARCADOR

    cid, d = await _documento(cliente, monkeypatch, "dame un PDF de apuntes de esto", [11])
    sistema = cuerpo_falso[0].replace(MARCADOR, " ")
    assert "IAM decide quién hace qué." in sistema and "Cloud > Permisos IAM" in sistema  # los adjuntos
    assert '<fuente_externa id="11" origen="adjunto">' in cuerpo_falso[0]  # marcados como externos
    assert "Eco: explícame los permisos IAM" in sistema  # lo que explicó el tutor
    assert "dame un PDF de apuntes de esto" in sistema  # lo que pide
    fila = await dd.leer(d["id"])
    assert fila.estado == "listo" and fila.titulo == "Permisos IAM" and set(fila.ficheros) == {"md", "pdf"}
    assert fila.versiones["prompt"].startswith("documento_apuntes@") and fila.versiones["entero"] is True
    md = Path(fila.ficheros["md"]).read_text(encoding="utf-8")
    assert "Permisos IAM" in md and "permisos mínimos" in md and "Las palabras de la lección" in md  # la maqueta del libro
    assert (await cliente.get(f"/api/documentos/{d['id']}")).json()["estado"] == "listo"


async def test_las_fichas_y_las_diapositivas(cliente, cuerpo_falso, monkeypatch) -> None:
    _, f = await _documento(cliente, monkeypatch, "dame las fichas de esto", [11])
    fila = await dd.leer(f["id"])
    assert fila.tipo == "fichas" and fila.estado == "listo" and "pdf" in fila.ficheros
    md = Path(fila.ficheros["md"]).read_text(encoding="utf-8")
    assert "Pregunta 0" in md and "fantasma" in md and "4 fichas" in md

    cid, s = await _documento(cliente, monkeypatch, "prepárame unas diapositivas de esto", [11])
    fila = await dd.leer(s["id"])
    assert fila.tipo == "diapositivas" and set(fila.ficheros) == {"md", "html", "pdf"} and fila.titulo == "IAM en cinco minutos"
    assert "marp: true" in Path(fila.ficheros["md"]).read_text(encoding="utf-8")


def buscador_con_guion() -> BuscadorFalso:
    b = BuscadorFalso()
    b.documentos = {12: ("guion-instalacion.md", ["Paso 1 > Requisitos", "Paso 2 > Instalar"],
                         ["Paso 1. Necesitas una cuenta cloud y permisos mínimos.", "Paso 2. Instala el agente con pip."])}
    return b


async def test_el_video_sale_de_un_guion_adjunto_y_se_guarda_como_json(cliente, cuerpo_falso, monkeypatch) -> None:
    import json

    cid, d = await _documento(cliente, monkeypatch, "haz un vídeo de esto", [12], buscador_con_guion())
    assert d["tipo"] == "video" and d["estado"] == "pendiente"
    from magister.seguridad.entrada import MARCADOR

    sistema = cuerpo_falso[0].replace(MARCADOR, " ")
    assert "Paso 2. Instala el agente con pip." in sistema and "guion-instalacion.md" in sistema
    assert '<fuente_externa id="12" origen="adjunto">' in sistema  # lo adjuntado, marcado como externo
    assert "SIGUE su estructura y su orden" in sistema  # la orden de seguir el guion
    assert "- tablero:" in sistema and "- calculo:" in sistema  # lleva el catálogo de escenas del vídeo de una lección
    assert "haz un vídeo de esto" in sistema and "unas 750 palabras" in sistema  # 5 minutos por defecto
    assert cuerpo_falso.tarea == ["explicar"]  # lleva datos del alumno
    # Las reglas son las del vídeo de una lección: el guion de prueba es corto y solo incumple el presupuesto de palabras.
    assert len(cuerpo_falso.reglas) == 1 and all("presupuesto" in e for e in cuerpo_falso.reglas[0]) and cuerpo_falso.reglas[0]
    fila = await dd.leer(d["id"])
    assert fila.estado == "listo" and fila.titulo == "Instalar el agente" and set(fila.ficheros) == {"json"}
    assert fila.versiones["prompt"].startswith("guion_grafico@") and "+documento_video@" in fila.versiones["prompt"]
    assert fila.versiones["minutos"] == 5
    guion = json.loads(Path(fila.ficheros["json"]).read_text(encoding="utf-8"))
    assert guion["titulo"] == "Instalar el agente" and len(guion["tramos"]) == 3
    assert guion["idioma"] == "es"  # el reproductor elige la voz con el idioma de la narración, no con el de la app
    assert guion["tramos"][0]["escena"]["tipo"] == "tablero" and guion["tramos"][0]["escena"]["partes"]  # el mapa entero
    # La burbuja ve el fichero y el reproductor lo lee como JSON, sin descargarlo.
    ver = (await cliente.get(f"/api/documentos/{d['id']}")).json()
    assert ver["ficheros"] == ["json"]
    r = await cliente.get(f"/api/documentos/{d['id']}/fichero/json")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json") and "content-disposition" not in r.headers
    assert r.json() == guion
    assert (await cliente.get(f"/api/documentos/{d['id']}/fichero/pdf")).status_code == 404


async def test_los_minutos_del_video_salen_de_lo_que_pide(cliente, cuerpo_falso, monkeypatch) -> None:
    assert [mat.minutos_pedidos(f) for f in ("hazme un vídeo", "un vídeo de 3 minutos", "a 4 min video", "vídeo de 1 min",
                                             "vídeo de 40 minutos", "make a 8 minute video")] == [5, 3, 4, 2, 10, 8]
    _, d = await _documento(cliente, monkeypatch, "hazme un vídeo de 3 minutos de esto", [12], buscador_con_guion())
    assert (await dd.leer(d["id"])).versiones["minutos"] == 3 and "450" in cuerpo_falso[0]


async def test_un_video_sin_nada_de_donde_sacarlo_no_se_inventa(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "x"})).json()["id"]
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "haz un vídeo de esto"})
    ev = eventos_sse(r.text)
    assert not [1 for e, _ in ev if e == "documento"] and "adjunta el documento" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_en_ingles_las_etiquetas_y_la_orden_de_idioma(cliente, cuerpo_falso, monkeypatch) -> None:
    from magister.material.preferencias import IDIOMA_INGLES

    _, d = await _documento(cliente, monkeypatch, "please give me a PDF of this, thank you", [11])
    assert IDIOMA_INGLES in cuerpo_falso[0]
    md = Path((await dd.leer(d["id"])).ficheros["md"]).read_text(encoding="utf-8")
    assert "Definitions" in md and "Review without looking" in md and "Las palabras" not in md


async def test_de_lo_ultimo_solo_lleva_la_ultima_respuesta(cliente, cuerpo_falso, monkeypatch) -> None:
    cid = await _conversacion_con_respuesta(cliente)
    await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "ahora explícame las vpc"})
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "dame el PDF de lo último que me has explicado"})
    d = [d for e, d in eventos_sse(r.text) if e == "documento"][0]["documento"]
    t = await cola.coger("prueba")
    monkeypatch.setattr(job, "buscador", lambda: buscador_con_guia())
    await job.ejecutar(t.id, t.parametros)
    assert "Eco: ahora explícame las vpc" in cuerpo_falso[0] and "permisos IAM" not in cuerpo_falso[0].split("<conversacion>")[1]
    assert (await dd.leer(d["id"])).estado == "listo"


async def test_sin_material_el_documento_falla_con_motivo(cliente, cuerpo_falso, monkeypatch) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "x"})).json()["id"]
    doc_id = await dd.crear(cid, "apuntes", "dame el pdf", "es")
    tid = await job.pedir(doc_id)
    with pytest.raises(LookupError):
        await job.ejecutar(tid, {"documento_id": doc_id})
    ver = (await cliente.get(f"/api/documentos/{doc_id}")).json()
    assert ver["estado"] == "fallido" and ver["error"] == "sin_material"


async def test_un_trabajo_fallido_se_ve_como_documento_fallido(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "x"})).json()["id"]
    doc_id = await dd.crear(cid, "fichas", "dame las fichas", "es")
    tid = await job.pedir(doc_id)
    await cola.terminar(tid, "fallido", "tras 5 intentos: el modelo no responde")
    ver = (await cliente.get(f"/api/documentos/{doc_id}")).json()
    assert ver["estado"] == "fallido" and "no responde" in ver["error"]


# --- La descarga: por id y nombre, nunca por ruta ----------------------------------------------------------------------


async def _listo(cliente, nombre_html=False) -> int:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "x"})).json()["id"]
    doc_id = await dd.crear(cid, "diapositivas" if nombre_html else "apuntes", "dame el pdf", "es")
    c = dd.carpeta(doc_id)
    (c / "documento.pdf").write_bytes(b"%PDF-1.4 falso")
    (c / "diapositivas.html").write_text("<html>hola</html>", encoding="utf-8")
    await dd.actualizar(doc_id, estado="listo", titulo="Mi documento", ficheros={"pdf": str(c / "documento.pdf"), "html": str(c / "diapositivas.html")})
    return doc_id


async def test_descargar_el_pdf_y_abrir_el_html(cliente) -> None:
    doc_id = await _listo(cliente, True)
    r = await cliente.get(f"/api/documentos/{doc_id}/fichero/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and "Mi%20documento.pdf" in r.headers["content-disposition"]
    h = await cliente.get(f"/api/documentos/{doc_id}/fichero/html")
    assert h.status_code == 200 and h.headers["content-type"].startswith("text/html")
    assert "script-src 'self' 'unsafe-inline'" in h.headers["content-security-policy"] and "content-disposition" not in h.headers


@pytest.mark.parametrize("ruta", ["/api/documentos/abc/fichero/pdf", "/api/documentos/1.5/fichero/pdf"])
async def test_la_descarga_rechaza_ids_que_no_son_numeros(cliente, ruta) -> None:
    assert (await cliente.get(ruta)).status_code == 422


@pytest.mark.parametrize("nombre", ["..%2F..%2Fetc%2Fpasswd", "%2e%2e%2fsecretos", "documento.pdf", "exe", "PDF", "pdf%2F..%2F..", "%00"])
async def test_la_descarga_rechaza_nombres_que_no_son_de_la_lista(cliente, nombre) -> None:
    doc_id = await _listo(cliente)
    assert (await cliente.get(f"/api/documentos/{doc_id}/fichero/{nombre}")).status_code in (404, 405)


@pytest.mark.parametrize("id_", [0, -1, 999999])
async def test_la_descarga_rechaza_ids_que_no_existen(cliente, id_) -> None:
    assert (await cliente.get(f"/api/documentos/{id_}/fichero/pdf")).status_code == 404


async def test_una_ruta_fuera_de_las_salidas_no_se_sirve(cliente, tmp_path) -> None:
    doc_id = await _listo(cliente)
    fuera = tmp_path / "secreto.pdf"
    fuera.write_bytes(b"secreto")
    await dd.actualizar(doc_id, ficheros={"pdf": str(fuera)})
    assert (await cliente.get(f"/api/documentos/{doc_id}/fichero/pdf")).status_code == 404
    # Ni el de otro documento aunque esté dentro de las salidas.
    otro = await _listo(cliente)
    await dd.actualizar(doc_id, ficheros={"pdf": str(dd.carpeta(otro) / "documento.pdf")})
    assert (await cliente.get(f"/api/documentos/{doc_id}/fichero/pdf")).status_code == 404


async def test_borrar_un_documento_quita_la_fila_y_los_ficheros(cliente) -> None:
    doc_id = await _listo(cliente)
    assert (await cliente.delete(f"/api/documentos/{doc_id}")).status_code == 204
    assert (await cliente.get(f"/api/documentos/{doc_id}")).status_code == 404
    assert not (Path(ajustes.salidas) / "chat" / str(doc_id)).exists()
    assert (await cliente.delete(f"/api/documentos/{doc_id}")).status_code == 404


# --- Documentos cortos: enteros, no ocho fragmentos --------------------------------------------------------------------


async def test_un_documento_corto_entra_entero() -> None:
    from magister.flujo import adjuntos as adj

    b = BuscadorFalso()
    b.documentos = {7: ("Corto.pdf", [], [f"Fragmento {i} del documento corto." for i in range(12)])}
    entero = await adj.fragmentos(b, [7], "explica el fragmento 3", "explica el fragmento 3 con detalle y ejemplos", 8, 12000)
    assert len(entero) == 12 and [x["texto"] for x in entero][-1] == "Fragmento 11 del documento corto."
    assert all(x["externo"] == "adjunto" for x in entero)  # sigue marcado como externo al ir al prompt
    assert ("completos", [7]) in b.pedidos
    # Con el tope en 0 (o un documento largo), la búsqueda de siempre: como mucho 8.
    assert len(await adj.fragmentos(b, [7], "fragmento", "explica el fragmento 3 con detalle y ejemplos", 8, 0)) <= 8
    assert len(await adj.fragmentos(b, [7], "fragmento", "explica el fragmento 3 con detalle y ejemplos", 8, 100)) <= 8


async def test_el_turno_con_un_documento_corto_lleva_todo_su_texto(monkeypatch) -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    from magister.flujo.grafo import construir_grafo
    from magister.flujo.nodos import rag

    vistos: list[str] = []

    async def hablar(sistema, historial, tarea=None):
        vistos.append(sistema)
        return "ok"

    monkeypatch.setattr(rag, "hablar", hablar)
    b = BuscadorFalso()
    b.documentos = {7: ("Corto.pdf", [], [f"Trozo número {i} de lo adjuntado." for i in range(10)])}
    entrada = {"conversacion_id": None, "fase": "estudio", "hoy": "2026-11-20", "mensaje": "qué significa el trozo 9",
               "adjuntos": [7], "turnos": [{"rol": "usuario", "contenido": "qué significa el trozo 9"}]}
    async for _ in construir_grafo(InMemorySaver(), b).astream(entrada, {"configurable": {"thread_id": "1"}}, stream_mode=["custom"]):
        pass
    plano = vistos[0].replace("ˆ", " ")
    assert all(f"Trozo número {i} de lo adjuntado." in plano for i in range(10))  # no 8: todos
    assert '<fuente_externa id="9000" origen="adjunto">' in vistos[0]


# --- El borrador del proyecto y su botón -------------------------------------------------------------------------------


async def test_el_borrador_del_proyecto_sale_con_su_boton_y_no_crea_nada(cliente, cuerpo_falso, monkeypatch) -> None:
    monkeypatch.setattr(job, "buscador", lambda: buscador_con_guia())
    cid = await _conversacion_con_respuesta(cliente)
    from magister.datos.sesion import nueva_sesion

    async with nueva_sesion() as s, s.begin():
        await s.execute(text("update conversaciones set adjuntos = '[11]'::jsonb where id = :c"), {"c": cid})
    r = await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "quiero un proyecto paso a paso de esto"})
    ev = eventos_sse(r.text)
    borrador = [d for e, d in ev if e == "proyecto_borrador"]
    assert borrador == [{"nombre": "Agente de permisos IAM", "idea": "Quiero construir un agente que revise los permisos IAM de mi cuenta."}]
    assert "Agente de permisos IAM" in "".join(d["t"] for e, d in ev if e == "delta") and ev[-1][0] == "fin"
    assert "IAM decide quién hace qué." in cuerpo_falso[0].replace("ˆ", " ")  # sale de los adjuntos
    # Nada se ha creado: lo crea el botón.
    assert (await cliente.get("/api/proyectos")).json() == []
    # El borrador vuelve al recargar, con el mismo mensaje.
    guardado = (await cliente.get(f"/api/conversaciones/{cid}/mensajes")).json()[-1]
    assert guardado["respuestas_rapidas"]["proyecto"] == borrador[0]
    # El botón llama al POST de siempre con ese borrador y deja el proyecto creado, con su roadmap en la cola.
    creado = await cliente.post("/api/proyectos", json={**borrador[0], "investigar": False})
    assert creado.status_code == 201
    assert [p["nombre"] for p in (await cliente.get("/api/proyectos")).json()] == ["Agente de permisos IAM"]


async def test_el_proyecto_sin_de_donde_sacarlo_no_inventa(cliente) -> None:
    cid = (await cliente.post("/api/conversaciones", json={"titulo": "x"})).json()["id"]
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "quiero un proyecto paso a paso de esto"})).text)
    assert not [1 for e, _ in ev if e == "proyecto_borrador"] and "adjunta" in "".join(d["t"] for e, d in ev if e == "delta")


async def test_si_el_borrador_falla_se_dice_y_no_rompe_el_turno(cliente, monkeypatch) -> None:
    async def roto(*a, **k):
        raise RuntimeError("el modelo se ha caído")

    monkeypatch.setattr(mat, "estructurar", roto)
    cid = await _conversacion_con_respuesta(cliente)
    ev = eventos_sse((await cliente.post(f"/api/conversaciones/{cid}/mensajes", json={"contenido": "quiero un proyecto paso a paso de esto"})).text)
    assert ev[-1][0] == "fin" and "No he conseguido" in "".join(d["t"] for e, d in ev if e == "delta")
