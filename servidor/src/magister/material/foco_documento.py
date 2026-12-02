"""El modo foco sobre un documento cualquiera (ADR-0024): las preguntas de comprobación por idea y la ayuda con un párrafo.

El documento no se reescribe: sus ideas (`fuentes/ideas.py`) se enseñan tal cual. Aquí solo está lo que llama al modelo:

- `generar_preguntas`: una pregunta con su respuesta de referencia por idea, a partir del texto literal de la idea.
- `explicar_parrafo`: la ayuda de «No lo entiendo». Primero con el propio documento; si el modelo dice que el documento no
  lo cubre (contesta solo con `NO_CUBRE`), con las demás fuentes del alumno; si tampoco, con una búsqueda en la web, y si
  no hay nada, un texto fijo que lo dice. Quien busca (las fuentes, la web) llega inyectado: este módulo no importa de
  `fuentes` ni de `research` (CLAUDE.md, «Fuentes y RAG» 7).
"""

import hashlib
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from magister.cerebro.contratos import titulo_para_atributo
from magister.cerebro.estructura import estructurar
from magister.cerebro.modelo import Turno, generar
from magister.cerebro.prompts import cargar
from magister.material.preferencias import IDIOMA_INGLES

# La marca con la que el modelo dice «esto no está en lo que me das». Es la regla de «insuficiente» (ADR-0024): si la
# respuesta la contiene (o viene vacía), se pasa al siguiente escalón.
NO_CUBRE = "[[NO_CUBRE]]"
LOTE_PREGUNTAS = 6
MAX_IDEA_PROMPT = 6000

TEXTOS_NADA = {
    "es": "Esto no lo cubre el documento y no he encontrado nada que lo aclare en tus otras fuentes ni en la web. "
          "Cuéntame qué parte exacta se te escapa y lo intento de otra manera.",
    "en": "The document doesn't cover this and I found nothing in your other sources or on the web that clarifies it. "
          "Tell me which exact part escapes you and I'll try another way.",
}


class PreguntaIdea(BaseModel):
    clave: str = Field(max_length=20)
    enunciado: str = Field(min_length=8, max_length=800)
    fantasma: str = Field(min_length=15, max_length=1500, description="La respuesta de referencia, solo con lo que dice la idea")


class PreguntasDocumento(BaseModel):
    preguntas: list[PreguntaIdea] = Field(min_length=1, max_length=LOTE_PREGUNTAS * 2)


def _idioma_prompt(idioma: str) -> str:
    return IDIOMA_INGLES if idioma == "en" else "Escribe todo en español de España."


def lotes(ideas: list[dict], n: int = LOTE_PREGUNTAS) -> list[list[dict]]:
    return [ideas[i:i + n] for i in range(0, len(ideas), n)]


async def generar_preguntas(ideas: list[dict], idioma: str = "es") -> list[PreguntaIdea]:
    """Una pregunta por idea (`ideas`: dicts con clave, titulo y texto literal). Si el modelo se deja una idea o inventa una
    clave, `estructurar` lo devuelve como fallo de la regla y reintenta."""
    from magister.seguridad.entrada import marcar_externo

    claves = [i["clave"] for i in ideas]
    bloque = "\n\n".join(
        f'<idea clave="{i["clave"]}" titulo="{titulo_para_atributo(i["titulo"])}">\n'
        f'{marcar_externo(i["texto"][:MAX_IDEA_PROMPT], i["clave"], "documento")}\n</idea>' for i in ideas)
    sistema = cargar("foco_preguntas").rellenar(ideas=bloque, idioma=_idioma_prompt(idioma))

    def reglas(r: PreguntasDocumento) -> list[str]:
        vistas = [p.clave for p in r.preguntas]
        errores = [f"falta la pregunta de la idea {c}" for c in claves if c not in vistas]
        errores += [f"«{c}» no es una de las ideas ({', '.join(claves)})" for c in dict.fromkeys(vistas) if c not in claves]
        errores += [f"la idea {c} tiene más de una pregunta" for c in dict.fromkeys(vistas) if vistas.count(c) > 1]
        return errores

    lista = await estructurar(sistema, "Devuelve una pregunta por idea.", PreguntasDocumento, reglas)
    por_clave = {p.clave: p for p in lista.preguntas}
    return [por_clave[c] for c in claves if c in por_clave]


# ---- «No lo entiendo»: el documento, luego tus fuentes, luego la web ----


@dataclass
class Origen:
    """De dónde sale una marca de la respuesta: un fragmento de otra fuente del alumno o una página web."""

    marca: str  # «123» o «w1»
    titulo: str
    tipo: str  # fuente | web
    url: str | None = None


@dataclass
class Explicacion:
    texto: str
    origen: str  # documento | fuentes | web | nada
    fuentes: list[Origen] = field(default_factory=list)

    def a_dict(self) -> dict:
        return {"texto": self.texto, "origen": self.origen,
                "fuentes": [{"marca": o.marca, "titulo": o.titulo, "tipo": o.tipo, "url": o.url} for o in self.fuentes]}


# Quien busca en las demás fuentes del alumno: consulta -> [{id, texto, titulo, tipo, externo?}] ya sin el propio documento.
BuscarFuentes = Callable[[str], Awaitable[list[dict]]]
# Quien busca en la web: consulta -> [{titulo, url, extracto}].
BuscarWeb = Callable[[str], Awaitable[list[dict]]]


def insuficiente(texto: str) -> bool:
    """La regla de «el documento (o lo que se le dio) no basta»: el modelo contestó con la marca, o con nada."""
    return NO_CUBRE in texto or not texto.strip()


def _etiquetar(texto: str, origenes: dict[str, Origen]) -> tuple[str, list[Origen]]:
    """Cambia cada marca [123] o [w1] por el título de donde sale, y quita las que no estaban en lo que se dio al modelo.
    Devuelve el texto y los orígenes que de verdad se citan, en orden de aparición."""
    usados: list[Origen] = []

    def cambiar(m: re.Match) -> str:
        o = origenes.get(m.group(1))
        if o is None:
            return ""
        if o not in usados:
            usados.append(o)
        return f"[{o.titulo[:60]}]" if o.tipo == "fuente" else f"[{o.titulo[:60]}, web]"

    limpio = re.sub(r"\[(w?\d+)\]", cambiar, texto)
    return re.sub(r"[ \t]{2,}", " ", limpio).strip(), usados


def _bloque_fuentes(frags: list[dict]) -> tuple[str, dict[str, Origen]]:
    from magister.seguridad.entrada import AVISO, marcar_externo

    origenes: dict[str, Origen] = {}
    partes = []
    for f in frags:
        marca = str(f["id"])
        origenes[marca] = Origen(marca, f.get("titulo") or "fuente", "fuente")
        partes.append(f'<fragmento id="{marca}" fuente="{titulo_para_atributo(f.get("titulo") or "")}">\n'
                      f'{marcar_externo(f["texto"][:2500], marca, f.get("externo") or "fuente")}\n</fragmento>')
    return AVISO + "\n\n<fragmentos_de_tus_fuentes>\n" + "\n\n".join(partes) + "\n</fragmentos_de_tus_fuentes>", origenes


def _bloque_web(paginas: list[dict]) -> tuple[str, dict[str, Origen]]:
    from magister.seguridad.entrada import AVISO, marcar_externo

    origenes: dict[str, Origen] = {}
    partes = []
    for n, p in enumerate(paginas, start=1):
        marca = f"w{n}"
        origenes[marca] = Origen(marca, p.get("titulo") or p.get("url") or "web", "web", p.get("url"))
        partes.append(f'<pagina_web id="{marca}" url="{titulo_para_atributo(p.get("url") or "")}" '
                      f'titulo="{titulo_para_atributo(p.get("titulo") or "")}">\n'
                      f'{marcar_externo(p.get("extracto") or "", marca, "web")}\n</pagina_web>')
    return AVISO + "\n\n<resultados_de_la_web>\n" + "\n\n".join(partes) + "\n</resultados_de_la_web>", origenes


async def _llamar(titulo: str, apartado: str, parrafo: str, pedido: str, pregunta: str | None, alumno: str, idioma: str,
                  permitidas: tuple[str, str], extra: str) -> str:
    from magister.seguridad.entrada import neutralizar_etiquetas

    sistema = cargar("foco_explicar").rellenar(
        pedido=pedido, fuentes_permitidas=permitidas[0], fuentes_permitidas_corto=permitidas[1], marcador=NO_CUBRE,
        alumno=alumno, idioma=_idioma_prompt(idioma), titulo=titulo_para_atributo(titulo),
        apartado=neutralizar_etiquetas(apartado[:8000]), parrafo=neutralizar_etiquetas(parrafo[:3000]), extra=extra)
    return "".join([t async for t in generar(sistema, [Turno("usuario", pregunta or pedido)])]).strip()


async def explicar_parrafo(*, titulo_idea: str, apartado: str, parrafo: str, accion: str, pregunta: str | None, alumno: str,
                           idioma: str, pedidos: dict[str, str], buscar_fuentes: BuscarFuentes | None,
                           buscar_web: BuscarWeb | None) -> Explicacion:
    """La ayuda con un párrafo de un documento. Escalones: 1) el propio documento, 2) las demás fuentes del alumno, 3) la
    web; en cada uno el modelo contesta con `NO_CUBRE` si no basta (`insuficiente`). Sin nada, un texto fijo. «Comprobar»
    (explicarlo con tus palabras) se corrige con el documento y no escala."""
    from magister.seguridad.entrada import neutralizar_etiquetas

    pedido = pedidos.get(accion) or (
        f"Ha explicado con sus palabras lo que acaba de leer: «{neutralizar_etiquetas(pregunta or '')}». Dile si lo ha entendido (sé concreto) y, si "
        "le falta algo esencial o se equivoca, qué en una frase. Si está bien, díselo y añade un matiz que lo enriquezca."
        if accion == "comprobar" else f"Su pregunta sobre el párrafo: {neutralizar_etiquetas(pregunta or '')}")
    pregunta = neutralizar_etiquetas(pregunta) if pregunta else pregunta

    def ll(permitidas: tuple[str, str], extra: str) -> Awaitable[str]:
        return _llamar(titulo_idea, apartado, parrafo, pedido, pregunta, alumno, idioma, permitidas, extra)

    texto = await ll(("Apóyate solo en el documento (el apartado y el párrafo)", "el documento"), "")
    if accion == "comprobar":
        return Explicacion(texto.replace(NO_CUBRE, "").strip(), "documento")
    if not insuficiente(texto):
        return Explicacion(_etiquetar(texto, {})[0], "documento")

    consulta = (pregunta or f"{titulo_idea}: {parrafo}")[:300]
    origenes: dict[str, Origen] = {}
    extra = ""
    if buscar_fuentes is not None:
        frags = await buscar_fuentes(consulta)
        if frags:
            bloque, origenes = _bloque_fuentes(frags)
            extra = bloque
            texto = await ll(("Apóyate en el documento y en los fragmentos de otras fuentes del alumno", "el documento y esos fragmentos"), extra)
            if not insuficiente(texto):
                limpio, usados = _etiquetar(texto, origenes)
                return Explicacion(limpio, "fuentes", usados)
    if buscar_web is not None:
        try:
            paginas = await buscar_web(consulta)
        except Exception:  # noqa: BLE001  (sin red o sin buscador: se sigue con el texto fijo)
            paginas = []
        if paginas:
            bloque_web, origenes_web = _bloque_web(paginas)
            extra = f"{extra}\n\n{bloque_web}" if extra else bloque_web
            origenes = {**origenes, **origenes_web}
            texto = await ll(("Apóyate en el documento, en los fragmentos de otras fuentes del alumno (si los hay) y en los resultados de la web",
                              "el documento, esos fragmentos y esos resultados"), extra)
            if not insuficiente(texto):
                limpio, usados = _etiquetar(texto, origenes)
                return Explicacion(limpio, "web", usados)
    return Explicacion(TEXTOS_NADA["en" if idioma == "en" else "es"], "nada")


def huella(accion: str, parrafo: str) -> str:
    return hashlib.sha256(f"{accion}|{parrafo}".encode()).hexdigest()[:16]
