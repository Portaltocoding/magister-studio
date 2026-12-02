"""Reconocer, sin modelo, cuándo el chat de Estudio libre pide un documento («dame el PDF», «la ficha», «unas
diapositivas») o un proyecto («un proyecto paso a paso de esto»), en español y en inglés.

Una heurística sobre el mensaje, no una llamada al modelo: es instantánea, gratis, no se equivoca de formas nuevas y se
prueba con una tabla de frases. Lo que haría un modelo (decidir en cada mensaje si «dame el PDF» va en serio) costaría
una llamada por mensaje del chat para acertar casos que ya cubren los verbos y los objetos de abajo; y en cuanto algo se
pide con otras palabras, el tutor sigue contestando en texto y puede sugerir cómo pedirlo (ver `comun.DOCUMENTOS_EN_CHAT`).

Reglas:
- Hace falta un verbo de pedir («dame», «pásame», «genera», «give me») y un objeto de documento en la misma frase. Con
  los verbos flojos («quiero», «necesito», «I want»), un artículo indefinido: «quiero unas diapositivas» sí, «quiero
  entender las diapositivas» no.
- «PDF» es el documento pedido solo si es el formato de salida («resumen en PDF», «pásalo a PDF») o lo que se pide
  («dame el PDF»); «dame un resumen del PDF» habla del PDF adjuntado, no pide uno.
- Lo ambiguo («hazme algo de esto», «un documento de esto») no se adivina: se ofrecen tres botones.
«Vídeo» (ADR-0023) es un tipo más: «hazme un vídeo de esto», «make a video of this».
«Modo foco» (ADR-0024): «estudiémoslo en modo foco», «quiero que lo estudiemos con el tutor» abren lo adjuntado en el modo
foco (`pide_foco`); un documento o un vídeo pedido en la misma frase manda sobre esto.
Puro: ni base de datos, ni red, ni reloj.
"""

import re
import unicodedata
from dataclasses import dataclass

TIPOS = ("apuntes", "fichas", "diapositivas", "video")

# Los verbos de pedir que valen por sí solos (con el objeto en la misma frase) y los que piden artículo indefinido.
_FUERTES = (
    r"dame|damela|damelo|dame[ns]?|darme|dar|me das|me daria[ns]?|me pasas|pasame|pasamelo|pasamela|pasarme|pasa|pasalo|pasala|"
    r"pasar|genera|generame|generar|generalo|generala|hazme|hazmelo|hazmela|haz|hacerme|hacer|hacemelo|haceme|prepara|preparame|"
    r"preparar|preparamelo|crea|creame|crear|creamelo|monta|montame|montar|mandame|mandamelo|enviame|enviamelo|exporta|exportalo|"
    r"exportala|exportar|descargar|descargo|bajame|saca|sacame|sacar|redacta|redactame|elabora|elaborame|ponme|"
    r"give me|give us|give|make me|make us|make|create|generate|produce|export|send me|send|prepare|get me|turn|convert|"
    r"put (this|that|it) (in|into|as|on)|can i have|could i have|can you (give|make|create|generate|prepare|send|export)|"
    r"could you (give|make|create|generate|prepare|send|export)|please (give|make|create|generate|prepare|send|export)"
)
_FLOJOS = (
    r"quiero|quisiera|queria|necesito|me gustaria|me vendria bien|me hace falta|me hacen falta|"
    r"i want|i need|i'd like|id like|i would like|i'll need|ill need"
)
_INDEFINIDO = r"(un|una|unos|unas|mi|mis|some|a|an|my)"

_OBJETOS = {
    "fichas": r"fichas?|flashcards?|flash cards?|tarjetas?( de (repaso|estudio))?|study cards?",
    "diapositivas": r"diapositivas?|slides?|slide deck|presentacion(es)?|presentation|powerpoint|ppt|pptx|deck|marp",
    # Un vídeo animado de lo adjuntado (típicamente un guion) y de lo hablado (ADR-0023).
    "video": r"videos?|videoclips?|video clips?|clips? de video|animated videos?",
}
# Apuntes: solo con una marca de documento detrás o delante («resumen en pdf», «esquema descargable»).
_APUNTES = (r"apuntes?|resumen(es)?|esquemas?|guia de estudio|guia|documento|ficha de resumen|summary|summaries|notes|outline|"
            r"study guide|cheat ?sheet|handout|one-?pager|resumen|chuleta")
_MARCA_DOC = (r"descargables?|imprimibles?|para (descargar|imprimir)|en documento|downloadable|printable|to download|to print|"
              r"as a (document|file)|en un fichero|en un archivo")
# El PDF como formato de salida: «en PDF», «a PDF», «as a PDF», «to pdf», «en formato PDF».
_PDF_SALIDA = re.compile(r"\b(en|a|como|in|as|into|to)\s+(formato\s+|format\s+)?(un\s+|el\s+|a\s+|the\s+)?pdf\b")
_PDF_PEDIDO = re.compile(rf"\b(?:{_FUERTES})\b\s+(?:me\s+|nos\s+|us\s+)?(?:(?:el|la|un|una|the|a|mi|my|some)\s+)?(?:(?!de\b|del\b|of\b|from\b|sobre\b|about\b)\w+\s+){{0,2}}pdfs?\b")
_PIDE_AMBIGUO = re.compile(
    r"\b(algo|un documento|(un|unos) material(es)?|algun material|algo descargable|something|a document|some material|a file)\b"
    r"[^.?!]{0,30}\b(de|sobre|con|about|from|on|with|for)\s+(esto|eso|estos|esos|lo anterior|lo ultimo|this|that|these|it)\b"
)
_VERBO_PIDE_AMBIGUO = re.compile(rf"\b(?:{_FUERTES}|{_FLOJOS})\b")
_ULTIMO = re.compile(r"\b(lo ultimo|lo anterior|lo que (acabas|me acabas) de|lo de antes|ultima respuesta|ultimo mensaje|"
                     r"the last (thing|answer|message|reply)|what you (just|have just)|your last (answer|reply|message)|above)\b")
_NEGADO = re.compile(r"\b(no|sin|nunca|tampoco|don'?t|do not|never|without)\b[^.?!]{0,18}\b(quiero|necesito|des|hagas|generes|"
                     r"prepares|crees|want|need|give|make|create|generate)\b")

_PROYECTO = re.compile(
    r"\b(proyecto|proyectos|project|projects)\b[^.?!]{0,40}\b(paso a paso|practico|practica|para practicar|guiado|step by step|"
    r"step-by-step|hands-on|guided|de esto|de eso|de estos|con esto|a partir de|about this|from this|based on|out of)\b"
    r"|\b(paso a paso|step by step|step-by-step)\b[^.?!]{0,30}\b(proyecto|project)\b"
    r"|\b(proyecto|project)\b[^.?!]{0,25}\b(esto|eso|estos|estas|this|these|it)\b"
)
_VERBO_PROYECTO = re.compile(
    r"\b(haz|hazme|hagamos|hacer|crea|creame|crear|monta|montame|prepara|preparame|disena|disename|proponme|propon|quiero|necesito|"
    r"me gustaria|plantea|planteame|dame|dime|sugiere|sugiereme|make|make me|create|build|design|propose|suggest|give me|i want|i need|"
    r"i'd like|id like|let's|lets|can you|could you)\b"
)


def _norm(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if not unicodedata.combining(c) or c == "̃")


@dataclass(frozen=True)
class Peticion:
    """Lo que el alumno pide: un documento de un tipo, un documento sin decir cuál (se ofrecen botones) o un proyecto."""

    clase: str  # «documento», «ambiguo», «proyecto» o «foco»
    tipo: str | None = None  # apuntes, fichas, diapositivas o video (solo con «documento»)
    alcance: str = "todo"  # «ultimo» si pide de lo último explicado; «todo» el hilo y los adjuntos


def _frases(t: str) -> list[str]:
    return [f for f in re.split(r"[.?!;\n]+", t) if f.strip()]


def _alcance(t: str) -> str:
    return "ultimo" if _ULTIMO.search(t) else "todo"


def _tipos_de(frase: str) -> list[str]:
    """Los tipos de documento que nombra la frase, en orden de prioridad (el verbo se comprueba después)."""
    tipos = [t for t in ("fichas", "diapositivas", "video") if re.search(rf"\b({_OBJETOS[t]})\b", frase)]
    if _PDF_SALIDA.search(frase) or _PDF_PEDIDO.search(frase):
        tipos.append("apuntes")
    elif re.search(rf"\b({_APUNTES})\b", frase) and re.search(rf"\b({_MARCA_DOC})\b", frase):
        tipos.append("apuntes")
    return tipos


# Entre el verbo y el objeto no puede haber «de», «of», «sobre»…: «dame un ejemplo de fichas» pide un ejemplo, no fichas.
_COLGANTE = re.compile(r"\b(de|del|of|sobre|about|con|with|como|like|que|that)\b")


def _pide(frase: str, tipo: str) -> bool:
    """La frase pide el tipo: un verbo fuerte con el objeto a continuación, o uno flojo con artículo indefinido delante."""
    if tipo == "apuntes":
        objeto = rf"({_APUNTES}|pdf|{_MARCA_DOC})"
    else:
        objeto = rf"({_OBJETOS[tipo]})"
    for v in re.finditer(rf"\b({_FUERTES})\b", frase):
        o = re.search(rf"\b{objeto}\b", frase[v.end():])
        if o is not None and not _COLGANTE.search(frase[v.end():][:o.start()]):
            return True
    return bool(re.search(rf"\b({_FLOJOS})\b[^.?!]{{0,12}}\b{_INDEFINIDO}\s+(\w+\s+){{0,3}}\b{objeto}\b", frase)
                or re.search(rf"\b({_FLOJOS})\b[^.?!]{{0,12}}\b(en|as|in)\s+(un\s+|el\s+|a\s+)?pdf\b", frase))


def detectar(mensaje: str) -> Peticion | None:
    """La petición del mensaje, o None si es una pregunta o una charla normal (que sigue su camino al tutor)."""
    t = _norm(mensaje)
    if not t.strip() or _NEGADO.search(t):
        return None
    for frase in _frases(t):
        # El primero que de verdad se pide: «hazme un vídeo de las diapositivas» es un vídeo, no unas diapositivas.
        tipo = next((x for x in _tipos_de(frase) if _pide(frase, x)), None)
        if tipo:
            return Peticion("documento", tipo, _alcance(t))
    for frase in _frases(t):
        if _PIDE_AMBIGUO.search(frase) and _VERBO_PIDE_AMBIGUO.search(frase):
            return Peticion("ambiguo", None, _alcance(t))
    return None


def pide_proyecto(mensaje: str) -> bool:
    """«Un proyecto paso a paso de esto», «hazme un proyecto práctico»: el chat redacta el borrador (nombre e idea) y
    ofrece el botón «Crear este proyecto»; nunca lo crea solo. Quien además pide un plan o un roadmap sigue por el flujo
    del plan, como siempre (lo decide quien llama: `intencion.pide_plan`)."""
    t = _norm(mensaje)
    if _NEGADO.search(t):
        return False
    return any(_PROYECTO.search(f) and _VERBO_PROYECTO.search(f) for f in _frases(t))


# El modo foco sobre un documento (ADR-0024). Sin modelo, como el resto: o dice «modo foco» y señala algo («esto», «lo»,
# «el documento») o es corto («modo foco», «a modo foco»), o dice «estudiar» + «con el tutor» + qué.
_FOCO_MODO = re.compile(r"\b(modo foco|modo de foco|focus mode|focus-mode)\b")
_FOCO_PREGUNTA = re.compile(r"\b(que es|que son|como funciona|como se usa|como uso|para que sirve|what is|what's|how does|how do i|what does)\b")
_ESTUDIAR = re.compile(r"\b(estudi\w*|study\w*|studying)\b")
_CON_TUTOR = re.compile(r"\b(con (el|la) tutor(a)?|con magister|with (the )?tutor|with magister|con tu ayuda|with your help)\b")
_ESTE = re.compile(
    r"\b(esto|eso|este|esta|ese|esa|estos|estas|aquello|lo adjunto|lo que (te )?(he |acabo de )?(adjunt|sub|pas)\w+|"
    r"el (documento|pdf|archivo|fichero|texto|libro|articulo|apunte|apuntes)|mis apuntes|it|this|that|these|"
    r"the (document|file|pdf|text|article|book|notes))\b"
    r"|\bestudi\w*(lo|la|los|las|selo|sela)\b|\b(lo|la|los|las)\s+estudi\w*|\bstudy\s+(it|this|that)\b"
)


def pide_foco(mensaje: str) -> bool:
    """«Estudiémoslo en modo foco», «quiero que lo estudiemos con el tutor», «modo foco»: abrir lo adjuntado en el modo foco
    del tutor (el texto del documento tal cual, idea a idea). «¿Qué es el modo foco?» o «no quiero estudiar esto con el
    tutor» no lo piden. Quien pide un documento, un vídeo, un plan o un proyecto lo decide quien llama (`atajo`)."""
    t = _norm(mensaje)
    if not t.strip() or _NEGADO.search(t):
        return False
    for f in _frases(t):
        if _FOCO_MODO.search(f):
            if _FOCO_PREGUNTA.search(f):
                continue
            if _ESTE.search(f) or len(re.findall(r"\w+", f)) <= 6:
                return True
        elif _ESTUDIAR.search(f) and _CON_TUTOR.search(f) and _ESTE.search(f):
            return True
    return False


# ===== Los textos fijos de lo que contesta la app sin modelo, en el idioma del alumno =====

TEXTOS = {
    "es": {
        "preparando": {
            "apuntes": "Te preparo el PDF de apuntes con lo que hemos hablado. Sale en un par de minutos; aquí abajo ves cómo va.",
            "fichas": "Te preparo las fichas de repaso en PDF. Sale en un par de minutos; aquí abajo ves cómo va.",
            "diapositivas": "Te preparo las diapositivas (HTML y PDF). Salen en un par de minutos; aquí abajo ves cómo van.",
            "video": "Te preparo el vídeo con lo que hemos hablado y lo que has adjuntado. Tarda unos minutos; aquí abajo ves cómo va.",
        },
        "ambiguo": "Puedo preparártelo como documento descargable. ¿Cuál quieres?",
        "sin_contexto": "Aún no tengo de dónde sacarlo: cuéntame de qué tema o adjunta el documento con «+», y te lo preparo.",
        "borrador": "Te propongo este proyecto, sacado de lo que hemos hablado:\n\n**{nombre}**\n\n{idea}\n\n"
                    "Si te encaja, pulsa «Crear este proyecto» y se prepara su roadmap paso a paso (gasta un poco de cuota).",
        "borrador_fallo": "No he conseguido redactar el borrador del proyecto. Inténtalo otra vez, o créalo a mano en «Proyectos».",
        "foco_uno": "Vale, lo estudiamos en modo foco: te enseño el texto de «{titulo}» tal cual, idea a idea, con una pregunta al final de cada una. Pulsa el botón para abrirlo.",
        "foco_varios": "Tienes varios documentos adjuntos. Elige cuál quieres estudiar en modo foco: te enseño su texto tal cual, idea a idea, con una pregunta al final de cada una.",
        "foco_sin_adjunto": "Para estudiar un documento en modo foco, adjúntalo antes con «+» y vuelve a pedírmelo: te enseñaré su texto tal cual, idea a idea.",
        "foco_sin_texto": "Aún no he podido leer lo que adjuntaste (puede que se esté procesando). Dame un momento y vuelve a pedírmelo.",
        "etiquetas": {"apuntes": "PDF de apuntes", "fichas": "Fichas", "diapositivas": "Diapositivas", "video": "Vídeo"},
        "pedido": {"apuntes": "Dame un PDF de apuntes de esto", "fichas": "Dame las fichas de repaso de esto",
                   "diapositivas": "Dame unas diapositivas de esto", "video": "Hazme un vídeo de esto"},
    },
    "en": {
        "preparando": {
            "apuntes": "I'm preparing the PDF notes from what we've covered. It takes a couple of minutes; you can follow it below.",
            "fichas": "I'm preparing the review flashcards as a PDF. It takes a couple of minutes; you can follow it below.",
            "diapositivas": "I'm preparing the slides (HTML and PDF). They take a couple of minutes; you can follow them below.",
            "video": "I'm preparing the video from what we've discussed and what you attached. It takes a few minutes; you can follow it below.",
        },
        "ambiguo": "I can prepare that as a downloadable document. Which one do you want?",
        "sin_contexto": "I have nothing to build it from yet: tell me the topic or attach the document with «+», and I'll prepare it.",
        "borrador": "Here is a project I'd suggest, drawn from what we've discussed:\n\n**{nombre}**\n\n{idea}\n\n"
                    "If it suits you, press «Create this project» and its step-by-step roadmap gets prepared (it uses a little quota).",
        "borrador_fallo": "I couldn't draft the project. Try again, or create it by hand in «Projects».",
        "foco_uno": "Done, let's study it in focus mode: I'll show you the text of «{titulo}» as it is, one idea at a time, with a question after each. Press the button to open it.",
        "foco_varios": "You have several attached documents. Pick the one you want to study in focus mode: I'll show you its text as it is, one idea at a time, with a question after each.",
        "foco_sin_adjunto": "To study a document in focus mode, attach it first with «+» and ask me again: I'll show you its text as it is, one idea at a time.",
        "foco_sin_texto": "I haven't been able to read what you attached yet (it may still be processing). Give me a moment and ask again.",
        "etiquetas": {"apuntes": "PDF notes", "fichas": "Flashcards", "diapositivas": "Slides", "video": "Video"},
        "pedido": {"apuntes": "Give me a PDF of notes on this", "fichas": "Give me review flashcards on this",
                   "diapositivas": "Give me slides on this", "video": "Make me a video of this"},
    },
}


def texto(idioma: str, clave: str, tipo: str | None = None, **valores) -> str:
    base = TEXTOS["en" if idioma == "en" else "es"][clave]
    s = base[tipo] if isinstance(base, dict) and tipo else base
    return s.format(**valores) if valores else s


def opciones_de_tipos(idioma: str) -> dict:
    """Las respuestas rápidas del caso ambiguo (el mismo formato que las del diagnóstico): al pulsarlas se envía un mensaje
    que ya dice qué documento es, así que pasa por la misma ruta que si lo hubieras escrito."""
    d = TEXTOS["en" if idioma == "en" else "es"]
    return {"campo": "documento", "opciones": [{"valor": d["pedido"][k], "etiqueta": d["etiquetas"][k]} for k in TIPOS]}
