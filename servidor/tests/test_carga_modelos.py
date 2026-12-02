"""El modelo de embeddings, el tokenizador y el reranker no se cargan a la vez: transformers importado a medias desde
dos hilos falla con «cannot import name AutoTokenizer» (pasó al arrancar con un PDF pendiente de indexar)."""

import sys
import threading
import time
import types

from magister.fuentes import embeber, reranker


def test_las_tres_cargas_no_se_solapan(monkeypatch):
    dentro = 0
    maximo = 0
    cuenta = threading.Lock()

    def cargar(*_args: object, **_kwargs: object) -> object:
        nonlocal dentro, maximo
        with cuenta:
            dentro += 1
            maximo = max(maximo, dentro)
        time.sleep(0.05)
        with cuenta:
            dentro -= 1
        return object()

    falso_st = types.ModuleType("sentence_transformers")
    setattr(falso_st, "SentenceTransformer", cargar)
    setattr(falso_st, "CrossEncoder", cargar)
    falso_tf = types.ModuleType("transformers")
    setattr(falso_tf, "AutoTokenizer", types.SimpleNamespace(from_pretrained=cargar))
    monkeypatch.setitem(sys.modules, "sentence_transformers", falso_st)
    monkeypatch.setitem(sys.modules, "transformers", falso_tf)
    monkeypatch.setattr(embeber, "_modelos", {})
    monkeypatch.setattr(reranker, "_modelos", {})
    embeber._tokenizador.cache_clear()

    hilos = [
        threading.Thread(target=embeber._modelo, args=("e5-prueba",)),
        threading.Thread(target=reranker._modelo, args=("reranker-prueba",)),
        threading.Thread(target=embeber._tokenizador, args=("e5-prueba",)),
    ]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    embeber._tokenizador.cache_clear()

    assert maximo == 1
