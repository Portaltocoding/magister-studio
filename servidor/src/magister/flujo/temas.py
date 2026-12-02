"""Reconocer, sin modelo, cuándo el chat de Estudio libre pide trabajar con temas sin plan (spec 2026-12-02):
«haz un tema de harness», «mete estos PDF en harness», «organiza mis papers por tema» y «repártemelos en el calendario».

Como `flujo/documentos.py`: una heurística con una tabla de frases en los tests, no una llamada por mensaje. Lo que no
case sigue al tutor. El nombre del tema se saca del mensaje tal cual lo escribiste (con tildes y mayúsculas).

Reglas:
- Crear: verbo de hacer con «tema», «carpeta» o «topic» justo detrás (con artículo); «hazme fichas del tema X» no crea.
- Meter: verbo de llevar y «en el tema X», o un objeto de documento («estos PDF», «these files») y «en X».
- Organizar: verbo de ordenar y «por temas», «en temas», «by topic».
- Calendario: verbo de repartir, «calendario» o «agenda», y algo que hable de documentos («los papers», «repártemelos»,
  «uno al día»). Si nombra un plan, un roadmap o un temario, es el flujo del plan.
- Una pregunta sobre cómo se hace («¿puedo crear un tema?») o una negación no piden nada.
Puro: ni base de datos, ni red, ni reloj.
"""

import re
import unicodedata
from dataclasses import dataclass

ACCIONES = ("crear", "meter", "organizar", "calendario")


@dataclass(frozen=True)
class PeticionTema:
    accion: str  # crear, meter, organizar o calendario
    nombre: str | None = None  # el tema que nombra el mensaje, si nombra alguno
    todos: bool = False  # organizar también los documentos que ya tienen tema
    hora: str | None = None  # calendario: «HH:MM», si la dice


def _plano(t: str) -> str:
    """Minúsculas y sin tildes, letra a letra: misma longitud que el original, para recortar el nombre de él."""
    return "".join((unicodedata.normalize("NFD", c)[:1] or c).lower()[:1] for c in t)


_TEMA = r"(?:temas?|carpetas?|topics?|folders?)"
# Crear solo con artículo indefinido: «un tema», «a topic». «Prepárame el tema de derivadas» o «quiero el tema 3
# resumido» hablan de un tema que ya existe y siguen al tutor.
_ART = r"(?:un|una|otro|otra|nuevo|nueva|a|an|new|another)"
_CREAR = (r"haz|hazme|hagamos|hacer|hacerme|crea|creame|crear|creemos|monta|montame|montar|abre|abreme|abrir|"
          r"quiero|necesito|make|create|start|set up|open|i want|i need")
_CONECTOR = (r"(?:de|del|sobre|llamad[oa]|que se llame|con el nombre(?: de)?|para|called|named|on|about|for)\s+|:\s*")
_METER = (r"mete|meteme|metelo|metela|metelos|metelas|pon|ponlo|ponla|ponlos|ponlas|ponme|ponmelos|guarda|guardalo|guardalos|"
          r"anade|anadelo|anadelos|anademe|mueve|muevelo|muevelos|asigna|asignalo|asignalos|lleva|llevalo|llevalos|incluye|"
          r"incluyelos|archiva|archivalos|put|move|add|file|assign")
_DOCS = (r"(?:pdfs?|papers?|documentos?|articulos?|archivos?|ficheros?|adjuntos?|lecturas?|apuntes|documents?|files?|"
         r"articles?|readings?|sources|fuentes)")
_ORGANIZAR = (r"organiza\w*|ordena\w*|clasifica\w*|agrupa\w*|reparte\w*|separa\w*|distribuye\w*|organi[sz]e|sort|group|"
              r"classify|split|arrange")
_REPARTIR = (r"reparte\w*|repartir\w*|distribuy\w*|program\w*|pon|ponlos|ponlas|ponmelos|ponmelas|organiza\w*|planifica\w*|"
             r"mete\w*|anade\w*|schedule|spread|put|add|organi[sz]e|distribute")
# El calendario del alumno con todas las letras: «en el calendario», «a mi agenda», «in my calendar». «Un calendario de
# estudio de 4 semanas» es un plan y «a cosine schedule» no es una agenda.
_CALENDARIO = r"(?:en|a|al|in|into|to|on)\s+(?:el |la |mi |my |the |your |tu )?(?:calendario|agenda|calendar)"
_CLITICO_PLURAL = r"\b\w{1,25}(?:melos|melas|telos|selos|noslos)\b|\b(?:reparte|distribuye|programa|pon|organiza)(?:los|las)\b"
_UNO_AL_DIA = r"\buno (?:al|por|cada) dia\b|\bone (?:a|per) day\b"
_PLAN = re.compile(r"\b(plan|planes|roadmap|hoja de ruta|temario|cronograma|itinerario)\b")

# Lo que corta el nombre: «con estos pdf», «y mételos…», el final de la frase.
_CORTE = re.compile(
    r"(?:^|\s+)(?:con|with|usando|using|a partir de|from)\s+(?:esto|estos|estas|eso|esos|esas|lo|los|las|el|la|mis|this|these|"
    r"those|the|my|it|them)\b.*$"
    r"|\s+(?:y|e|and)\s+(?:mete|metelos|pon|ponlos|anade|guarda|reparte\w*|put|add|move|schedule|hazme|haz|dame)\b.*$"
    r"|\s+(?:en|a|in|into|to|on)\s+(?:el |la |mi |my |the )?(?:calendario|agenda|calendar|schedule)\b.*$"
    r"|\s*,.*$|\s+(?:por favor|please|como mejor veas|uno al dia)\b.*$"
)
_DEICTICOS = {"esto", "estos", "estas", "eso", "esos", "esas", "lo adjunto", "los adjuntos", "this", "these", "that", "it", "them"}
_NO_TEMA = re.compile(r"^(?:el |la |mis? |my |the )?(?:calendario|agenda|notas|apuntes|chat|modo \w+|calendar|notes|next|previous|"
                      r"siguiente|anterior|another|other|otro)\b")
# Meter exige señalar documentos: «estos PDF», «este documento», «mételos», «them». «Pon los apuntes en limpio» o
# «añade un ejemplo en el tema de derivadas» no mueven nada.
_SENALA_DOCS = re.compile(rf"\b(?:estos|estas|esos|esas|este|esta|ese|esa|these|those|this)\s+(?:\w+\s+)?{_DOCS}\b"
                          r"|\b(?:metelos|metelas|ponlos|ponlas|muevelos|guardalos|anadelos|asignalos|llevalos|archivalos|"
                          r"them)\b|\blo(?:s)? (?:que (?:te )?he )?adjunt\w*\b")

_PREGUNTA = re.compile(r"\b(como (se )?(puedo |podria )?(crea|crear|creo|hace|hacer|hago|mete|meter|meto|organiza|organizar|"
                       r"organizo)|se puede|puedo|podria yo|how (do|can|could) i|can i|is it possible)\b")
_NEGADO = re.compile(r"\b(no|nunca|tampoco|don'?t|do not|never)\b[^.?!]{0,18}\b(crees|hagas|metas|pongas|organices|ordenes|"
                     r"repartas|muevas|create|make|put|move|organi[sz]e|schedule)\b")

_P_CREAR = re.compile(rf"\b(?:{_CREAR})\b\s+(?:{_ART}\s+){{1,2}}{_TEMA}\b(?:\s+(?:nuevo|nueva|new)\b)?")
_P_METER_TEMA = re.compile(rf"\b(?:{_METER})\b[^.?!]{{0,40}}?\b(?:en|al|a|dentro de|in|into|to|under)\s+(?:(?:el|la|the)\s+)?"
                           rf"{_TEMA}\s+(?:de\s+|del\s+|llamad[oa]\s+|called\s+|named\s+)?")
_P_METER_TEMA_EN = re.compile(rf"\b(?:{_METER})\b[^.?!]{{0,40}}?\b(?:in|into|to|under)\s+(?:the\s+|my\s+)?(?!(?:the|my|a|an)\b)(?P<n>[\w-]+(?:\s[\w-]+)?)\s+{_TEMA}\b")
_P_METER_DOCS = re.compile(rf"\b(?:{_METER})\b\s+(?:(?:estos|estas|esos|esas|este|esta|these|those|this)\s+)"
                           rf"(?:\w+\s+)?{_DOCS}\s+(?:en|in|into)\s+")
_P_METER_CLITICO = re.compile(r"\b(?:metelos|metelas|ponlos|ponlas|muevelos|guardalos|anadelos|asignalos|llevalos|archivalos|"
                              r"put them|move them)\s+(?:en|in|into)\s+")
# Organizar nombra los documentos: «organiza mis papers por tema». «Agrúpalo por temas» habla de una explicación.
_P_ORGANIZAR = re.compile(rf"\b(?:{_ORGANIZAR})\b[^.?!]{{0,50}}\b{_DOCS}\b[^.?!]{{0,30}}\b(?:por|en|by|into)\s+(?:sus\s+|their\s+)?{_TEMA}\b")
_P_REPARTIR = re.compile(rf"\b(?:{_REPARTIR})\b[^.?!]{{0,60}}\b{_CALENDARIO}\b")
_P_DOCS = re.compile(rf"\b{_DOCS}\b|{_CLITICO_PLURAL}|{_UNO_AL_DIA}")
_P_TEMA_NOMBRADO = re.compile(rf"\b(?:del|de el|of the|from the|el|the)\s+{_TEMA}\s+(?:de\s+|llamado\s+)?")
_TODOS = re.compile(r"\b(todos|todas|all|tambien los que ya|incluso los que ya|even those)\b")
_HORA = re.compile(r"\ba las (\d{1,2})(?::(\d{2}))?\b|\b(\d{1,2}):(\d{2})\b|\bat (\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")


def _frases(t: str) -> list[tuple[int, int]]:
    """Los tramos [inicio, fin) de cada frase, para buscar en el texto plano y recortar del original."""
    tramos, inicio = [], 0
    for m in re.finditer(r"[.?!;\n]+", t):
        if t[inicio:m.start()].strip():
            tramos.append((inicio, m.start()))
        inicio = m.end()
    if t[inicio:].strip():
        tramos.append((inicio, len(t)))
    return tramos


def _nombre(original: str, plano: str, desde: int, hasta: int | None = None) -> str | None:
    """El nombre del tema a partir de `desde` en la frase: sin conectores, sin «con estos pdf» y sin comillas."""
    resto_plano = plano[desde:hasta]
    m = re.match(rf"\s*(?:{_CONECTOR})?", resto_plano)
    salto = m.end() if m else 0
    resto_plano = resto_plano[salto:]
    corte = _CORTE.search(resto_plano)
    fin = corte.start() if corte else len(resto_plano)
    inicio = desde + salto
    nombre = original[inicio:inicio + fin].strip(" \t«»\"'“”‘’:")
    nombre = re.sub(r"^(?:el|la|los|las|the)\s+", "", nombre, flags=re.I).strip(" «»\"'“”")
    if not nombre or _plano(nombre) in _DEICTICOS or _NO_TEMA.match(_plano(nombre)) or len(nombre) > 80:
        return None
    return nombre[0].upper() + nombre[1:]


def _hora(t: str) -> str | None:
    m = _HORA.search(t)
    if m is None:
        return None
    if m.group(1):
        h, mi, sufijo = int(m.group(1)), int(m.group(2) or 0), None
    elif m.group(3):
        h, mi, sufijo = int(m.group(3)), int(m.group(4)), None
    else:
        h, mi, sufijo = int(m.group(5)), int(m.group(6) or 0), m.group(7)
    if sufijo == "pm" and h < 12:
        h += 12
    elif sufijo == "am" and h == 12:
        h = 0
    return f"{h:02d}:{mi:02d}" if 0 <= h <= 23 and 0 <= mi <= 59 else None


_P_DEL_TEMA = re.compile(rf"\b(?:del|de el|sobre el|on the|about the|of the|from the|for the)\s+{_TEMA}\s+(?:de\s+|llamado\s+)?")


# Las peticiones van al principio y son cortas: se mira solo el comienzo del mensaje, con los espacios juntados, para que
# ningún patrón tenga que recorrer 20.000 caracteres (el máximo de un mensaje) dentro del bucle de la API.
MAX_CARACTERES = 600


def _preparar(mensaje: str | None) -> str:
    return re.sub(r"[ \t\r\f\v]+", " ", (mensaje or "")[: MAX_CARACTERES * 4])[:MAX_CARACTERES]


def tema_nombrado(mensaje: str) -> str | None:
    """El tema del que se pide algo: «hazme fichas del tema harness» → «Harness». None si no nombra ninguno."""
    original = _preparar(mensaje)
    t = _plano(original)
    for a, b in _frases(t):
        if m := _P_DEL_TEMA.search(t[a:b]):
            nombre = _nombre(original, t, a + m.end(), b)
            if nombre is not None:
                return nombre
    return None


def detectar(mensaje: str) -> PeticionTema | None:
    """La petición de temas del mensaje, o None si sigue su camino (al tutor, a un documento o al plan)."""
    original = _preparar(mensaje)
    t = _plano(original)
    if not t.strip() or _NEGADO.search(t) or _PREGUNTA.search(t):
        return None
    tramos = _frases(t)
    # El calendario primero: «pon estos papers en el calendario» reparte lecturas, no mete en un tema «el calendario».
    for a, b in tramos:
        f = t[a:b]
        if _P_REPARTIR.search(f) and _P_DOCS.search(f) and not _PLAN.search(t):
            m = _P_TEMA_NOMBRADO.search(f)
            nombre = _nombre(original, t, a + m.end(), b) if m else None
            return PeticionTema("calendario", nombre, hora=_hora(t))
    for a, b in tramos:
        f = t[a:b]
        if _P_ORGANIZAR.search(f):
            return PeticionTema("organizar", todos=bool(_TODOS.search(f)))
    for a, b in tramos:
        f = t[a:b]
        if not _SENALA_DOCS.search(f):
            continue
        if m := _P_METER_TEMA_EN.search(f):
            n = original[a + m.start("n"):a + m.end("n")]
            if not _NO_TEMA.match(_plano(n)):
                return PeticionTema("meter", n[0].upper() + n[1:])
        for patron in (_P_METER_TEMA, _P_METER_DOCS, _P_METER_CLITICO):
            if m := patron.search(f):
                nombre = _nombre(original, t, a + m.end(), b)
                if nombre is not None:
                    return PeticionTema("meter", nombre)
    for a, b in tramos:
        f = t[a:b]
        if m := _P_CREAR.search(f):
            return PeticionTema("crear", _nombre(original, t, a + m.end(), b))
    return None


# ===== Los textos fijos de lo que contesta la app, en el idioma del alumno =====

TEXTOS = {
    "es": {
        "nuevo": "Nuevo tema",
        "crear": "Te propongo crear el tema **{nombre}**{con_docs}. Revísalo y pulsa «Aplicar»: no se crea nada hasta entonces.",
        "crear_existe": "Ya tienes un tema **{nombre}**{con_docs_existe}. Pulsa «Aplicar» si te encaja.",
        "con_docs": " con {n} documento(s) que has adjuntado",
        "con_docs_existe": ": te propongo meter ahí {n} documento(s) que has adjuntado",
        "meter": "Te propongo meter {n} documento(s) en **{nombre}**{nuevo}. Pulsa «Aplicar» si te encaja.",
        "meter_nuevo": " (es un tema nuevo: se crea al aplicar)",
        "sin_adjuntos": "Para meter documentos en un tema, adjúntalos antes con «+» y vuelve a pedírmelo.",
        "sin_texto": "Aún no he podido leer lo que adjuntaste (puede que se esté procesando). Dame un momento y vuelve a pedírmelo.",
        "organizar": "Te propongo repartir {docs} documento(s) en {temas} temas ({nuevos} nuevo(s)). Revísalo: puedes quitar "
                     "documentos o renombrar los temas nuevos antes de pulsar «Aplicar».",
        "organizar_quedan": " Quedan {n} documento(s) más: aplica esto y vuelve a pedírmelo para seguir.",
        "organizar_vacio": "No tienes documentos sin tema. Si quieres que revise también los que ya tienen tema, dime «organiza todos mis documentos por tema».",
        "organizar_vacio_todos": "Aún no tienes documentos: súbelos en «Tus fuentes» o adjúntalos con «+» y vuelve a pedírmelo.",
        "organizar_fallo": "No he conseguido proponer el reparto. Inténtalo otra vez en un momento.",
        "calendario": "Te propongo {n} lectura(s) de {docs} documento(s), una al día del {desde} al {hasta}{hora}. Puedes quitar "
                      "las que no quieras antes de pulsar «Aplicar».",
        "a_las": ", a las {hora}",
        "calendario_saltados": " He dejado fuera {n} que ya tienes en la agenda.",
        "calendario_ya": "Todo eso ya lo tienes en la agenda.",
        "calendario_sin_tema": "No tienes ningún tema «{nombre}» con documentos. Adjunta los documentos con «+» o dime otro tema.",
        "calendario_sin_nada": "Aún no tienes documentos que repartir: súbelos en «Tus fuentes» o adjúntalos con «+».",
        "calendario_cual": "¿Qué quieres que te reparta en el calendario?",
        "calendario_pedido": "Repárteme los papers del tema {nombre} en el calendario",
        "del_tema": " Lo saco de los {n} documento(s) del tema «{nombre}».",
    },
    "en": {
        "nuevo": "New topic",
        "crear": "I suggest creating the topic **{nombre}**{con_docs}. Check it and press «Apply»: nothing is created until then.",
        "crear_existe": "You already have a topic **{nombre}**{con_docs_existe}. Press «Apply» if it suits you.",
        "con_docs": " with {n} document(s) you attached",
        "con_docs_existe": ": I suggest putting {n} document(s) you attached there",
        "meter": "I suggest putting {n} document(s) into **{nombre}**{nuevo}. Press «Apply» if it suits you.",
        "meter_nuevo": " (a new topic: it's created when you apply)",
        "sin_adjuntos": "To put documents into a topic, attach them first with «+» and ask me again.",
        "sin_texto": "I haven't been able to read what you attached yet (it may still be processing). Give me a moment and ask again.",
        "organizar": "I suggest splitting {docs} document(s) into {temas} topics ({nuevos} new). Check it: you can remove "
                     "documents or rename the new topics before pressing «Apply».",
        "organizar_quedan": " There are {n} more document(s): apply this and ask me again to continue.",
        "organizar_vacio": "You have no documents without a topic. If you want me to review the ones that have one too, say «organize all my documents by topic».",
        "organizar_vacio_todos": "You have no documents yet: upload them in «Your sources» or attach them with «+» and ask me again.",
        "organizar_fallo": "I couldn't suggest how to split them. Try again in a moment.",
        "calendario": "I suggest {n} reading(s) of {docs} document(s), one a day from {desde} to {hasta}{hora}. You can remove "
                      "any you don't want before pressing «Apply».",
        "a_las": ", at {hora}",
        "calendario_saltados": " I left out {n} that are already in your schedule.",
        "calendario_ya": "All of that is already in your schedule.",
        "calendario_sin_tema": "You have no topic «{nombre}» with documents. Attach the documents with «+» or name another topic.",
        "calendario_sin_nada": "You have no documents to schedule yet: upload them in «Your sources» or attach them with «+».",
        "calendario_cual": "What would you like me to schedule?",
        "calendario_pedido": "Schedule the papers from the topic {nombre} in my calendar",
        "del_tema": " I'm using the {n} document(s) of the topic «{nombre}».",
    },
}


def texto(idioma: str, clave: str, **valores) -> str:
    s = TEXTOS["en" if idioma == "en" else "es"][clave]
    return s.format(**valores) if valores else s
