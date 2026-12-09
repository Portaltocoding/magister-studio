"""Trocear un libro largo cuenta los tokens una vez (el contador) y no tramo a tramo: un PDF de 400 páginas tardaba
71 s solo en trocearse (09-12-2026). Sin red ni base: embeddings falsos, un token por palabra o signo."""

import random

import magister.fuentes.trocear as tr
from magister.fuentes.embeber import contar_tokens
from magister.fuentes.trocear import Contador, trocear

PALABRAS = "la media muestral, varianza; desviación típica. contraste de hipótesis p-valor ANOVA regresión ñandú é".split()


def _libro(lineas: int, semilla: int = 7) -> str:
    """Un texto como el de un PDF: muchas líneas cortas, algún párrafo en blanco y ningún encabezado."""
    r = random.Random(semilla)
    out = []
    for i in range(lineas):
        out.append(" ".join(r.choice(PALABRAS) for _ in range(r.randint(4, 14))))
        if i % 37 == 36:
            out.append("")
    return "\n".join(out)


def test_contador_aproxima_a_la_cuenta_exacta():
    texto = _libro(120)
    c = Contador(texto, None)
    r = random.Random(1)
    for _ in range(200):
        a = r.randrange(0, len(texto) - 1)
        b = r.randrange(a + 1, len(texto) + 1)
        assert abs(c.tokens(a, b) - contar_tokens(texto[a:b])) <= 2


def test_libro_sin_encabezados_ningun_trozo_pasa_del_maximo():
    # El tope es el de siempre: los tokens de la configuración más dos solapes (se añaden por delante).
    texto = _libro(2000)
    trozos = trocear(texto, "Libro", "pdf", {"tokens": 60, "solape": 10})
    assert len(trozos) > 100
    assert all(contar_tokens(t.texto) <= 80 for t in trozos)
    assert all(texto[t.inicio : t.fin] == t.texto for t in trozos)


def test_trocear_largo_cuenta_pocas_veces(monkeypatch):
    texto = _libro(2000)
    llamadas = {"n": 0}

    def contando(t, modelo=None):
        llamadas["n"] += 1
        return contar_tokens(t, modelo)

    monkeypatch.setattr(tr, "contar_tokens", contando)
    trozos = trocear(texto, "Libro", "pdf", {"tokens": 60, "solape": 10})
    assert llamadas["n"] <= len(trozos) + 5
