"""El avance de cada documento mientras se lee: en cola, sacando el texto, troceando y «340 de 1.035». Vive en la
memoria de la API (sin base): el chat lo pide con la versión."""

from pathlib import Path

import pytest

from magister.datos import repositorio_fuentes as rf
from magister.datos.sesion import nueva_sesion
from magister.fuentes import ingesta, progreso

DATOS = Path(__file__).parent / "datos"
pytestmark = pytest.mark.anyio


def test_registro_etapas():
    progreso.marcar(1, "vectores", 64, 150)
    a = progreso.leer(1)
    assert (a["etapa"], a["hechos"], a["total"]) == ("vectores", 64, 150) and a["segundos"] >= 0
    progreso.quitar(1)
    assert progreso.leer(1) is None


async def _subir() -> tuple[int, int]:
    async with nueva_sesion() as s:
        fid = (await rf.crear_fuente(s, "Adjuntos del chat", "pdf", 3)).id
    crudo = (DATOS / "indices.md").read_bytes()
    return fid, await ingesta.recibir(fid, crudo, "indices.md", "subida/indices.md", None, "md")


async def test_indexar_deja_sin_avance_al_terminar(base, monkeypatch):
    _, vid = await _subir()
    assert progreso.leer(vid)["etapa"] == "cola"  # nada más llegar, ya se ve que espera
    etapas: list[str] = []
    original = progreso.marcar
    monkeypatch.setattr(progreso, "marcar", lambda v, e, *a, **k: (etapas.append(e), original(v, e, *a, **k)))
    await ingesta.procesar_pendientes()
    assert {"texto", "troceando", "vectores"} <= set(etapas)
    assert progreso.leer(vid) is None


async def test_si_falla_al_indexar_no_se_queda_el_avance(base, monkeypatch):
    _, vid = await _subir()

    def revienta(*a, **k):
        raise RuntimeError("sin memoria")

    monkeypatch.setattr(ingesta, "embeber", revienta)
    await ingesta.procesar_pendientes()
    assert progreso.leer(vid) is None


async def test_ruta_version_devuelve_progreso(cliente):
    _, vid = await _subir()
    progreso.marcar(vid, "troceando")
    r = await cliente.get(f"/api/versiones/{vid}")
    assert r.status_code == 200 and r.json()["progreso"]["etapa"] == "troceando"
    progreso.quitar(vid)
    assert (await cliente.get(f"/api/versiones/{vid}")).json()["progreso"] is None
