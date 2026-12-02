"""Los documentos que el chat de Estudio libre prepara a petición, a partir de la conversación y de lo adjuntado.

Lo mismo que el material de una lección, con otra entrada: el modelo escribe contenido con `estructurar` y el código
monta el formato (las plantillas del libro, Marp), regla 1 de Material. Cuatro tipos:
- «apuntes»: un PDF con la maqueta de los apuntes de una lección (portada, palabras clave, bloques, repaso);
- «fichas»: un PDF de repaso (preguntas con la respuesta en gris debajo);
- «diapositivas»: HTML y PDF de Marp.

- «video»: el guion gráfico (JSON) de un vídeo animado, el mismo formato y las mismas reglas que el de una lección
  (`material/guion_grafico.py`); lo pinta el reproductor de la web (ADR-0023). Si lo adjuntado ya es un guion, el vídeo
  sigue su estructura y su orden.

Nada de aquí llama a la web ni importa `fuentes`: el `Buscador` llega inyectado (por el trabajo de `trabajos/`) y se usa
solo por su contrato. Todo lo que sale de un documento adjuntado va marcado como externo (`seguridad.entrada`).
"""

import asyncio
import json
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, Field

from magister.cerebro.contratos import Buscador, Filtros, Recuperado
from magister.cerebro.estructura import estructurar
from magister.cerebro.prompts import cargar
from magister.config import ajustes
from magister.material import guion_grafico as gg
from magister.material.diapositivas import Presentacion, auditar_diapositivas, montar_marp, pintar_marp
from magister.material.guion import ESTILOS_VIDEO
from magister.material.modelos import Definicion
from magister.material.plantillas import VERSION_MONTAJE, montar_apuntes, montar_fichas
from magister.material.preferencias import IDIOMA_INGLES
from magister.material.render import pintar
from magister.tono import lint

registro = logging.getLogger("magister.documento_chat")

Progreso = Callable[[str, int, int], Awaitable[None]]
FRAGMENTOS_BUSCADOS = 16  # cuántos fragmentos de lo adjuntado entran si no cabe entero
MAX_TURNOS = 14  # los últimos mensajes de la conversación que entran
MAX_CARACTERES_HISTORIAL = 14000
CARACTERES_TUTOR, CARACTERES_ALUMNO = 3500, 900
PROMPTS = {"apuntes": "documento_apuntes", "fichas": "documento_fichas", "diapositivas": "documento_diapositivas",
           "video": "documento_video"}
SALIDAS_VALIDAS = {"pdf", "html", "json"}  # con alguno de estos ficheros, el documento está hecho
MINUTOS_VIDEO = 5  # lo que dura el vídeo si no se pide otra cosa (de 2 a 10)


class SinMaterial(Exception):
    """No hay de dónde sacar el documento: ni adjuntos legibles ni conversación."""


# --- Lo que escribe el modelo ---------------------------------------------------------------------------------------


class BloqueTexto(BaseModel):
    titulo: str
    texto: str = Field(description="Markdown, sin repetir el título")


class PreguntaRepaso(BaseModel):
    enunciado: str
    fantasma: str = Field(description="La respuesta modelo")


class ApuntesChat(BaseModel):
    titulo: str
    definiciones: list[Definicion] = Field(default_factory=list, max_length=10)
    bloques: list[BloqueTexto] = Field(min_length=1, max_length=6)
    repaso: list[PreguntaRepaso] = Field(default_factory=list, max_length=10)


class FichasChat(BaseModel):
    titulo: str
    definiciones: list[Definicion] = Field(default_factory=list, max_length=12)
    tarjetas: list[PreguntaRepaso] = Field(min_length=3, max_length=24)


class PresentacionChat(Presentacion):
    titulo: str = Field(description="El título de la presentación, corto y concreto: va en la portada")


class BorradorProyecto(BaseModel):
    nombre: str = Field(min_length=2, max_length=200)
    idea: str = Field(min_length=10, max_length=8000)


def minutos_pedidos(peticion: str) -> int:
    """Los minutos que pide el alumno para el vídeo («de 3 minutos»), entre 2 y 10; si no dice, `MINUTOS_VIDEO`."""
    t = "".join(c for c in unicodedata.normalize("NFD", (peticion or "").lower()) if not unicodedata.combining(c))
    m = re.search(r"\b(\d{1,2})\s*(?:min\b|minutos?\b|minutes?\b)", t)
    return max(2, min(10, int(m.group(1)))) if m else MINUTOS_VIDEO


# --- El contexto: adjuntos, historial y lo que pide ----------------------------------------------------------------


@dataclass
class Contexto:
    texto: str = ""
    documentos: list[str] = field(default_factory=list)  # títulos de los adjuntos que entran
    entero: bool = False  # lo adjuntado entra completo
    vacio: bool = True


def _limpiar(texto: str) -> str:
    from magister.seguridad.entrada import neutralizar_etiquetas

    return neutralizar_etiquetas(texto or "").strip()


def historial_para(turnos: list[dict], peticion: str, alcance: str = "todo") -> str:
    """La conversación para el prompt: el alumno y el tutor, lo más reciente primero en prioridad (si pasa del tope se
    pierde lo más antiguo). Sin el mensaje de la petición, que va aparte. Con alcance «ultimo», solo la última respuesta del
    tutor y la pregunta que la provocó."""
    utiles = [t for t in turnos if (t.get("contenido") or "").strip() and not t["contenido"].startswith("[error]")]
    if utiles and utiles[-1]["rol"] == "usuario" and utiles[-1]["contenido"].strip() == peticion.strip():
        utiles = utiles[:-1]
    if alcance == "ultimo":
        ult = next((i for i in range(len(utiles) - 1, -1, -1) if utiles[i]["rol"] == "tutor"), None)
        if ult is None:
            return ""
        previa = utiles[ult - 1] if ult > 0 and utiles[ult - 1]["rol"] == "usuario" else None
        utiles = ([previa] if previa else []) + [utiles[ult]]
    else:
        utiles = utiles[-MAX_TURNOS:]
    lineas: list[str] = []
    gastado = 0
    for t in reversed(utiles):
        tope = CARACTERES_TUTOR if t["rol"] == "tutor" else CARACTERES_ALUMNO
        linea = f"{'Tutor' if t['rol'] == 'tutor' else 'Alumno'}: {_limpiar(t['contenido'])[:tope]}"
        if gastado + len(linea) > MAX_CARACTERES_HISTORIAL and lineas:
            break
        lineas.append(linea)
        gastado += len(linea)
    cabecera = "(Lo último que explicó el tutor, que es de lo que habla el alumno)\n" if alcance == "ultimo" else ""
    return cabecera + "\n\n".join(reversed(lineas))


async def _fragmentos(buscador: Buscador, version_ids: list[int], peticion: str, maximo: int) -> tuple[list[Recuperado], bool]:
    """Los fragmentos de lo adjuntado: todos si el conjunto es corto (`maximo` caracteres), y si no los primeros de cada
    documento y los más relevantes para la petición. El segundo valor dice si entra entero."""
    enteros = await buscador.fragmentos_completos(version_ids, maximo) if maximo > 0 else None
    if enteros:
        return enteros, True
    salida: list[Recuperado] = []
    vistos: set[int] = set()
    primeros = await buscador.primeros_fragmentos(version_ids, 4)
    buscados = (await buscador.buscar(peticion, FRAGMENTOS_BUSCADOS, Filtros(version_ids=version_ids), None,
                                      consulta_original=peticion)).recuperados
    for r in [*primeros, *buscados]:
        if r.fragmento_id not in vistos:
            vistos.add(r.fragmento_id)
            salida.append(r)
    return salida[:FRAGMENTOS_BUSCADOS], False


async def reunir_contexto(buscador: Buscador | None, version_ids: list[int], turnos: list[dict], peticion: str,
                          alcance: str = "todo", maximo: int | None = None) -> Contexto:
    """Todo lo que el modelo ve: de cada documento adjuntado su título, sus apartados y su texto (entero si es corto, si no
    los fragmentos que importan para lo pedido), todo marcado como externo; y la conversación."""
    from magister.seguridad.entrada import AVISO, marcar_externo

    maximo = ajustes.documento_contexto_max if maximo is None else maximo
    partes: list[str] = []
    titulos: list[str] = []
    entero = False
    if buscador is not None and version_ids:
        try:
            resumen = await buscador.resumen_versiones(list(version_ids))
            fragmentos, entero = await _fragmentos(buscador, list(version_ids), peticion, maximo)
        except Exception:  # noqa: BLE001  (sin lo adjuntado, el documento sale de la conversación)
            registro.warning("no se pudo leer lo adjuntado para el documento", exc_info=True)
            resumen, fragmentos = [], []
        titulos = [r.titulo for r in resumen]
        for r in resumen:
            apartados = "; ".join(r.secciones)
            partes.append(marcar_externo(f"Documento: {r.titulo}" + (f". Apartados: {apartados}" if apartados else ""),
                                         r.version_id, "adjunto"))
        for f in fragmentos:
            partes.append(marcar_externo(f.texto, f.fragmento_id, "adjunto"))
        if partes:
            partes.insert(0, AVISO)
    docs = "\n\n".join(partes)
    historial = historial_para(turnos, peticion, alcance)
    texto = ""
    if docs:
        texto += f"<documentos_adjuntos>\n{docs}\n</documentos_adjuntos>\n\n"
    if historial:
        texto += f"<conversacion>\n{historial}\n</conversacion>"
    return Contexto(texto.strip(), titulos, entero, vacio=not (docs or historial))


# --- Generar y montar ---------------------------------------------------------------------------------------------


def _idioma_prompt(idioma: str) -> str:
    return IDIOMA_INGLES if idioma == "en" else "Escribe todo el contenido en español de España."


def _sistema(tipo: str, contexto: Contexto, peticion: str, idioma: str) -> tuple[str, str]:
    p = cargar(PROMPTS[tipo])
    from magister.seguridad.entrada import neutralizar_etiquetas

    return p.rellenar(contexto=contexto.texto or "(vacío)", peticion=neutralizar_etiquetas(peticion)[:2000],
                      idioma=_idioma_prompt(idioma)), p.etiqueta


def _sistema_video(contexto: Contexto, peticion: str, idioma: str, minutos: int) -> tuple[str, str]:
    """El prompt del guion gráfico de las lecciones, con el contexto del chat como material, y detrás lo que cambia: de
    dónde sale, seguir el guion adjuntado y lo que pide el alumno (`documento_video`, que se carga el último)."""
    from magister.seguridad.entrada import neutralizar_etiquetas

    base = cargar("guion_grafico")
    cola = cargar("documento_video")
    sistema = base.rellenar(palabras=minutos * gg.PALABRAS_MINUTO, minutos=minutos,
                            conceptos="los de lo adjuntado y lo hablado, en el orden en que salen", titulo="este tema",
                            estilo=ESTILOS_VIDEO["clase"], apuntes=contexto.texto or "(vacío)")
    cola_texto = cola.rellenar(peticion=neutralizar_etiquetas(peticion)[:2000], idioma=_idioma_prompt(idioma))
    return f"{sistema}\n\n{cola_texto}", f"{base.etiqueta}+{cola.etiqueta}"


@dataclass
class Resultado:
    titulo: str
    ficheros: dict[str, str]
    versiones: dict
    avisos: list[dict] = field(default_factory=list)
    error: str | None = None


def _definiciones(lista: list[Definicion]) -> list[dict]:
    return [{"termino": d.termino, "ingles": d.ingles, "definicion": d.definicion} for d in lista]


def _nombre_pie(idioma: str) -> str:
    return "Magister · Chat"


async def generar(tipo: str, contexto: Contexto, peticion: str, idioma: str, carpeta: Path,
                  progreso: Progreso | None = None) -> Resultado:
    """Escribe y monta el documento de `tipo` dentro de `carpeta`. Lanza `SinMaterial` si no hay de dónde sacarlo; los
    errores del modelo (ErrorEstructura, ErrorModelo) los trata quien lo llama, que decide si reintentar."""
    if tipo not in PROMPTS:
        raise ValueError(f"tipo de documento desconocido: {tipo}")
    if contexto.vacio:
        raise SinMaterial("no hay de dónde sacar el documento")

    async def paso(nodo: str, n: int) -> None:
        if progreso is not None:
            await progreso(nodo, n, 3)

    minutos = minutos_pedidos(peticion) if tipo == "video" else 0
    sistema, etiqueta = _sistema_video(contexto, peticion, idioma, minutos) if tipo == "video" else _sistema(tipo, contexto, peticion, idioma)
    versiones: dict = {"prompt": etiqueta, "montaje": VERSION_MONTAJE}
    await paso("escribir", 1)
    pie = _nombre_pie(idioma)
    pdf = carpeta / "documento.pdf"
    avisos: list[dict] = []
    ficheros: dict[str, str] = {}
    error: str | None = None
    if tipo == "apuntes":
        a = await estructurar(sistema, "Devuelve los apuntes.", ApuntesChat)
        titulo = a.titulo.strip()[:200]
        md = montar_apuntes(titulo, pie, str(pdf), _definiciones(a.definiciones), [(b.titulo, b.texto) for b in a.bloques],
                            [{"id": i, "enunciado": p.enunciado, "fantasma": p.fantasma} for i, p in enumerate(a.repaso, 1)],
                            clave="", objetivos=[], tema="", estilo="libro", idioma=idioma)
        await paso("pintar", 2)
        r = await pintar(md, None, "chat", nombre="documento", estilo="libro", carpeta=carpeta)
        ficheros["md"] = str(carpeta / "documento.md")
        if r.pdf:
            ficheros["pdf"] = str(r.pdf)
        avisos, error = r.avisos, r.error
    elif tipo == "fichas":
        f = await estructurar(sistema, "Devuelve las fichas.", FichasChat)
        titulo = f.titulo.strip()[:200]
        md = montar_fichas(titulo, pie, str(pdf), _definiciones(f.definiciones),
                           [{"id": i, "enunciado": p.enunciado, "fantasma": p.fantasma} for i, p in enumerate(f.tarjetas, 1)],
                           idioma=idioma)
        await paso("pintar", 2)
        r = await pintar(md, None, "chat", nombre="documento", estilo="libro", carpeta=carpeta)
        ficheros["md"] = str(carpeta / "documento.md")
        if r.pdf:
            ficheros["pdf"] = str(r.pdf)
        avisos, error = r.avisos, r.error
    elif tipo == "video":
        presupuesto = minutos * gg.PALABRAS_MINUTO
        # Mismo esquema y mismas reglas que el vídeo de una lección; lleva datos del alumno, así que tarea «explicar».
        g = await estructurar(sistema, "Escribe el guion gráfico.", gg.GuionGraficoModelo,
                              reglas=lambda x: gg.reglas(x, presupuesto), tarea="explicar")
        titulo = g.titulo.strip()[:200] or "Vídeo"
        await paso("pintar", 2)
        destino = carpeta / "guion.json"
        # El idioma de la narración va con el guion: el reproductor elige con él la voz (no con el idioma de la app).
        montado = {**gg.montar(g), "idioma": "en" if idioma == "en" else "es"}
        await asyncio.to_thread(destino.write_text, json.dumps(montado, ensure_ascii=False), "utf-8")
        ficheros["json"] = str(destino)
        versiones["minutos"] = minutos
    else:
        p = await estructurar(sistema, "Devuelve las diapositivas.", PresentacionChat)
        titulo = p.titulo.strip()[:200] or "Diapositivas"
        marp = montar_marp(p, titulo, "", "Magister")
        hallazgos = auditar_diapositivas(marp) + lint.revisar(marp, "diapositivas")
        await paso("pintar", 2)
        rutas = await pintar_marp(marp, None, "chat", carpeta, idioma)
        error = rutas.pop("error", None)
        ficheros = {k: v for k, v in rutas.items() if k in ("md", "html", "pdf")}
        avisos = [{"regla": h.regla, "detalle": h.por_que, "gravedad": h.gravedad} for h in hallazgos]
    if not SALIDAS_VALIDAS & set(ficheros) and not error:
        error = "no salió ningún fichero"
    if not SALIDAS_VALIDAS & set(ficheros):
        return Resultado(titulo, ficheros, versiones, avisos, error)
    return Resultado(titulo, ficheros, versiones, avisos, None)


# --- El borrador de un proyecto -----------------------------------------------------------------------------------


async def borrador_proyecto(contexto: Contexto, peticion: str, idioma: str) -> BorradorProyecto:
    """El nombre y la idea de un proyecto paso a paso, a partir de lo adjuntado y de la conversación. No crea nada: el
    alumno pulsa «Crear este proyecto» y entonces la app llama a `POST /api/proyectos`."""
    if contexto.vacio:
        raise SinMaterial("no hay de dónde sacar el proyecto")
    sistema, _ = _sistema_proyecto(contexto, peticion, idioma)
    b = await estructurar(sistema, "Devuelve el borrador del proyecto.", BorradorProyecto)
    return BorradorProyecto(nombre=" ".join(b.nombre.split())[:200], idea=b.idea.strip())


def _sistema_proyecto(contexto: Contexto, peticion: str, idioma: str) -> tuple[str, str]:
    from magister.seguridad.entrada import neutralizar_etiquetas

    p = cargar("documento_proyecto")
    return p.rellenar(contexto=contexto.texto or "(vacío)", peticion=neutralizar_etiquetas(peticion)[:2000],
                      idioma=_idioma_prompt(idioma)), p.etiqueta
