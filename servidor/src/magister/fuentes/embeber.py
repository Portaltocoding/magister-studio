"""Embeddings locales con sentence-transformers (e5) y el contador de tokens del chunker.

Con `MAGISTER_EMBEDDINGS=falso` (las pruebas) no se carga ningún modelo: vectores
deterministas por hash de palabras y tokens contados por palabras.
"""

import hashlib
import math
import re
import threading
from collections.abc import Callable
from functools import cache

from magister.config import ajustes

DIMENSION = 384

# Cargar e5 lleva unos 20 s. Con un candado se carga una sola vez aunque lo pidan a la vez el calentamiento del
# arranque y la primera búsqueda (sin él se cargaba dos veces en paralelo y la búsqueda tardaba hasta 38 s).
# El mismo candado lo usan el tokenizador y el reranker: transformers importado a la vez desde dos hilos se queda a
# medias y falla con «cannot import name AutoTokenizer».
_modelos: dict[str, object] = {}
candado_carga = threading.Lock()


def _modelo(nombre: str):
    if (m := _modelos.get(nombre)) is not None:
        return m
    with candado_carga:
        if nombre not in _modelos:
            from sentence_transformers import SentenceTransformer

            _modelos[nombre] = SentenceTransformer(nombre, device="cpu")
        return _modelos[nombre]


def modelo_listo(nombre: str | None = None) -> bool:
    """¿Está ya cargado el modelo de embeddings? (Con embeddings falsos, siempre.)"""
    return ajustes.embeddings == "falso" or (nombre or ajustes.embeddings_modelo) in _modelos


@cache
def _tokenizador(nombre: str):
    with candado_carga:
        from transformers import AutoTokenizer

        return AutoTokenizer.from_pretrained(nombre)


def contar_tokens(texto: str, modelo: str | None = None) -> int:
    if ajustes.embeddings == "falso":
        return len(re.findall(r"\w+|[^\w\s]", texto))
    return len(_tokenizador(modelo or ajustes.embeddings_modelo).encode(texto, add_special_tokens=False))


def inicios_tokens(texto: str, modelo: str | None = None) -> list[int]:
    """Dónde empieza cada token del texto (en caracteres), tokenizándolo una sola vez. Contar los de un tramo es
    entonces restar posiciones: lo usa el troceador para no tokenizar 12 veces un libro entero."""
    if ajustes.embeddings == "falso":
        return [m.start() for m in re.finditer(r"\w+|[^\w\s]", texto)]
    cod = _tokenizador(modelo or ajustes.embeddings_modelo)(
        texto, add_special_tokens=False, return_offsets_mapping=True, verbose=False
    )
    return [ini for ini, _ in cod["offset_mapping"]]


def _falso(texto: str) -> list[float]:
    v = [0.0] * DIMENSION
    for palabra in re.findall(r"\w+", texto.lower()):
        h = int.from_bytes(hashlib.blake2b(palabra.encode(), digest_size=4).digest(), "big")
        v[h % DIMENSION] += 1.0
    norma = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norma for x in v]


def embeber(textos: list[str], tipo: str, params: dict | None = None,
            al_avanzar: Callable[[int, int], None] | None = None, tanda: int = 64) -> list[list[float]]:
    """`tipo` es `pasaje` o `consulta`. Prefijos y modelo salen de la configuración del índice. Con `al_avanzar`, va
    por tandas de `tanda` textos y tras cada una dice cuántos lleva de cuántos (un libro son ~1.000 trozos y minutos
    de CPU: así se ve avanzar). Los vectores son los mismos."""
    params = params or {}
    prefijo = params.get("prefijo_pasaje", "passage: ") if tipo == "pasaje" else params.get("prefijo_consulta", "query: ")
    con_prefijo = [prefijo + t for t in textos]
    if ajustes.embeddings == "falso":
        uno = lambda ts: [_falso(t[len(prefijo):]) for t in ts]  # noqa: E731
    else:
        modelo = _modelo(params.get("modelo", ajustes.embeddings_modelo))
        normalizar = params.get("normalizar", True)

        def uno(ts: list[str]) -> list[list[float]]:
            return [list(map(float, v)) for v in modelo.encode(ts, batch_size=32, normalize_embeddings=normalizar)]

    if al_avanzar is None:
        return uno(con_prefijo)
    vectores: list[list[float]] = []
    for i in range(0, len(con_prefijo), tanda):
        vectores += uno(con_prefijo[i : i + tanda])
        al_avanzar(len(vectores), len(con_prefijo))
    return vectores
