"""La mascota asesora (09-12-2026): «quiero que cambies en este roadmap…» la mandaba a la entrevista de un plan nuevo
(«¿qué tema quieres aprender?») y, sin poder quitar lecciones, contestaba «fuera las dos» sin haber hecho nada."""
from magister.flujo.comun import ASESOR
from magister.flujo.grafo import enrutar_entrada

PIDE_CAMBIO = ("quiero que cambies en este roadmap un par de cosas, puedes borrar la leccion de guardar cambios con git "
               "que no me interesa?")


def test_la_mascota_no_entra_en_la_entrevista_de_un_plan_nuevo():
    assert enrutar_entrada({"fase": "estudio", "mensaje": PIDE_CAMBIO, "asesor": True}) == "estudio"
    # Una conversación de la mascota que ya se quedó en la entrevista vuelve a ser la mascota.
    assert enrutar_entrada({"fase": "diagnostico", "mensaje": "pero las has eliminado o no ?", "asesor": True}) == "estudio"
    # Fuera de la mascota, pedir un plan sigue abriendo la entrevista.
    assert enrutar_entrada({"fase": "estudio", "mensaje": "hazme un plan de estudio de estadística para 3 semanas"}) == "a_diagnostico"


def test_la_mascota_no_da_por_hecho_lo_que_no_ha_hecho():
    assert "nunca digas que ya está hecho" in ASESOR
    assert "dile claro que eso no lo puedes hacer" in ASESOR
    assert "quitar una lección del plan" in ASESOR
