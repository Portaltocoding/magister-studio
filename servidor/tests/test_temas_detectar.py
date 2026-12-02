"""La detección sin modelo de «haz un tema», «mételos en X», «organiza por tema» y «repártemelos en el calendario»."""

import pytest

from magister.flujo.temas import PeticionTema, detectar

CASOS = [
    # Crear un tema
    ("haz un tema de harness", PeticionTema("crear", "Harness")),
    ("Créame un tema nuevo llamado «Agentes y harness»", PeticionTema("crear", "Agentes y harness")),
    ("crea un tema sobre evals con estos pdf", PeticionTema("crear", "Evals")),
    ("haz un tema con esto", PeticionTema("crear", None)),
    ("hazme un tema", PeticionTema("crear", None)),
    ("make a topic called Context engineering", PeticionTema("crear", "Context engineering")),
    ("hazme una carpeta de papers de memoria", PeticionTema("crear", "Papers de memoria")),
    ("quiero un tema de RAG", PeticionTema("crear", "RAG")),
    ("¿puedes crear un tema de inferencia?", PeticionTema("crear", "Inferencia")),
    # Meter documentos en un tema
    ("mete estos PDF en el tema harness", PeticionTema("meter", "Harness")),
    ("mete estos papers en harness", PeticionTema("meter", "Harness")),
    ("mételos en el tema Agentes", PeticionTema("meter", "Agentes")),
    ("añade este documento al tema RAG", PeticionTema("meter", "RAG")),
    ("put these files in the evals topic", PeticionTema("meter", "Evals")),
    ("move them into the topic Memory", PeticionTema("meter", "Memory")),
    # Organizar por tema
    ("organiza mis papers por tema", PeticionTema("organizar")),
    ("ordena todos los documentos por temas", PeticionTema("organizar", todos=True)),
    ("clasifícame las fuentes en temas", PeticionTema("organizar")),
    ("sort my sources by topic", PeticionTema("organizar")),
    # Repartir lecturas en el calendario
    ("repártemelos en el calendario como mejor veas", PeticionTema("calendario")),
    ("pon los papers del tema harness en el calendario, uno al día, a las 18:00",
     PeticionTema("calendario", "Harness", hora="18:00")),
    ("pon estos papers en el calendario", PeticionTema("calendario")),
    ("distribuye las lecturas en la agenda a las 9", PeticionTema("calendario", hora="09:00")),
    ("schedule these papers in my calendar at 7pm", PeticionTema("calendario", hora="19:00")),
]

NADA = [
    "¿cómo creo un tema?",
    "¿puedo crear un tema sin plan?",
    "explícame el tema de la atención",
    "hazme fichas del tema harness",
    "dame un resumen del tema 3",
    "ponlo en el calendario",
    "hazme un plan de estudio y ponlo en el calendario",
    "organízame el estudio en el calendario",
    "reparte los papers en un plan con calendario",
    "no crees ningún tema todavía",
    "cambiemos de tema",
    "mete esto en mis notas",
    "pon el tema en modo oscuro",
    "",
]


@pytest.mark.parametrize(("mensaje", "esperado"), CASOS)
def test_reconoce_la_peticion(mensaje: str, esperado: PeticionTema) -> None:
    assert detectar(mensaje) == esperado


@pytest.mark.parametrize("mensaje", NADA)
def test_lo_demas_sigue_al_tutor(mensaje: str) -> None:
    assert detectar(mensaje) is None


# Casos de la revisión: frases normales que no pueden quedarse sin respuesta del tutor ni del plan.
REVISION = [
    "Organízame un calendario de estudio de 4 semanas para aprender RAG con estos papers",
    "Please add a cosine schedule to this file",
    "Explain the learning rate schedule spread across this paper",
    "Let's move on to the next topic",
    "Pon los apuntes en limpio",
    "put the paper in simple terms",
    "Añade un ejemplo en el tema de derivadas",
    "Prepárame el tema de derivadas para mañana",
    "Quiero el tema 3 resumido",
    "I need the topic of this paper explained",
    "Resume el paper y agrúpalo por temas",
    "Split the explanation into topics",
]


@pytest.mark.parametrize("mensaje", REVISION)
def test_frases_normales_siguen_al_tutor(mensaje: str) -> None:
    assert detectar(mensaje) is None


@pytest.mark.parametrize("mensaje", ["reparte en el calendario los papers " + "a" * 20000,
                                     "haz un tema de a" + " " * 19000 + "b",
                                     "mete estos pdf en " + "x " * 10000])
def test_un_mensaje_enorme_se_mira_deprisa(mensaje: str) -> None:
    import time

    t0 = time.perf_counter()
    detectar(mensaje)
    assert time.perf_counter() - t0 < 0.2
