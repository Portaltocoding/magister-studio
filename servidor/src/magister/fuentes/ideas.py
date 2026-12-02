"""Cortar un documento en ideas para el modo foco (ADR-0024): cada apartado es una idea con su texto literal.

Puro: ni base de datos, ni red, ni modelo. El texto que sale es un trozo de `version.texto` tal cual (solo se le quitan
los espacios y saltos de línea de los extremos y, si la hay, la línea del encabezado, que pasa a ser el título de la
idea): nunca se reescribe. Sin encabezados, se corta por párrafos en trozos de más o menos una página.
"""

import re
from dataclasses import dataclass

# Sin nada opcional detrás del título: la versión con `(.+?)[ \t]*#*[ \t]*$` volvía atrás de forma cúbica con una línea
# llena de blancos (unos 40 s con 1.000). El cierre de almohadillas lo quita `_titulo`, en Python.
ENCABEZADO = re.compile(r"^(#{1,6})[ \t]+([^\n]+)$", re.M)
# Un apartado con menos texto que esto (un encabezado seguido de otro encabezado) se junta con el que viene detrás.
MINIMO_APARTADO = 120
# Un apartado más largo que esto (en veces la página) se parte por párrafos.
VECES_PAGINA_MAX = 2.5


@dataclass(frozen=True)
class Idea:
    clave: str  # i1, i2…: estable mientras la versión no cambie
    titulo: str
    texto: str  # literal
    inicio: int  # texto_version[inicio:fin] contiene `texto` (salvo el encabezado y los espacios de los extremos)
    fin: int


def _fuera_de_codigo(texto: str) -> list[re.Match]:
    """Los encabezados que no están dentro de un bloque de código (un `# comentario` no es un apartado)."""
    cercas = [m.start() for m in re.finditer(r"^```|^~~~", texto, re.M)]
    cerrados = [(a, b) for a, b in zip(cercas[0::2], cercas[1::2] + [len(texto)], strict=False)]
    return [m for m in ENCABEZADO.finditer(texto) if not any(a <= m.start() < b for a, b in cerrados)]


def _titulo(m: re.Match) -> str:
    """El título de un encabezado sin el cierre opcional de almohadillas, que en Markdown va separado por un blanco
    («## Instalar ##»); el «#» de «C#» es parte del título."""
    t = m.group(2).strip()
    sin_cierre = t.rstrip("#")
    if sin_cierre != t and (not sin_cierre or sin_cierre[-1] in " \t"):
        t = sin_cierre.strip()
    return t


def _sin_encabezado(trozo: str) -> str:
    """El trozo sin sus primeras líneas si son encabezados seguidos (un «# Título» y debajo un «## Sección»: el título no
    tiene cuerpo), y sin los blancos de los extremos."""
    t = trozo.strip()
    while (m := ENCABEZADO.match(t)) is not None:
        t = t[m.end():].strip()
    return t


SEPARADORES = (r"\n[ \t]*\n", r"\n", r"(?<=[.!?])\s+")


def _partir(texto: str, inicio: int, fin: int, pagina: int, nivel: int = 0) -> list[tuple[int, int]]:
    """Corta [inicio, fin) en tramos de unos `pagina` caracteres, entre párrafos (línea en blanco); un tramo que sigue
    pasándose mucho (un párrafo enorme) se corta entre líneas y, si tampoco, entre frases."""
    if fin - inicio <= pagina or nivel >= len(SEPARADORES):
        return [(inicio, fin)]
    cortes = [inicio + m.end() for m in re.finditer(SEPARADORES[nivel], texto[inicio:fin]) if inicio + m.end() < fin]
    if not cortes:
        return _partir(texto, inicio, fin, pagina, nivel + 1)
    tramos: list[tuple[int, int]] = []
    a, previo = inicio, None
    for c in [*cortes, fin]:
        if c - a > pagina and previo is not None and previo > a:
            tramos.append((a, previo))
            a = previo
        previo = c
    tramos.append((a, fin))
    salida: list[tuple[int, int]] = []
    for x, y in tramos:
        salida += _partir(texto, x, y, pagina, nivel + 1) if y - x > pagina * VECES_PAGINA_MAX else [(x, y)]
    return salida


def _apartados(texto: str) -> list[tuple[int, int, str | None]]:
    """(inicio, fin, título) de cada apartado Markdown; lo anterior al primer encabezado va con título None."""
    marcas = _fuera_de_codigo(texto)
    if not marcas:
        return []
    salida: list[tuple[int, int, str | None]] = []
    if texto[: marcas[0].start()].strip():
        salida.append((0, marcas[0].start(), None))
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        salida.append((m.start(), fin, _titulo(m)))
    return salida


def cortar_en_ideas(texto: str, titulo_documento: str = "", pagina: int = 3500, etiqueta_parte: str = "Parte") -> list[Idea]:
    """Las ideas del documento, en orden. Con encabezados, un apartado es una idea (los muy cortos se juntan con el
    siguiente y los muy largos se parten por párrafos); sin ellos, trozos de `pagina` caracteres entre párrafos."""
    texto = texto or ""
    if not texto.strip():
        return []
    pagina = max(500, pagina)
    trozos: list[tuple[int, int, str | None]] = []  # (inicio, fin, título)
    apartados = _apartados(texto)
    if apartados:
        # Juntar el apartado casi vacío con el siguiente (un «# Título» seguido de «## Sección»): el texto sigue contiguo.
        i = 0
        while i < len(apartados):
            a, b, t = apartados[i]
            while i + 1 < len(apartados) and len(_sin_encabezado(texto[a:b])) < MINIMO_APARTADO:
                i += 1
                b = apartados[i][1]
                t = apartados[i][2] or t
            trozos.append((a, b, t))
            i += 1
        # El último, si quedó corto, se pega al anterior.
        if len(trozos) > 1 and len(_sin_encabezado(texto[trozos[-1][0]:trozos[-1][1]])) < MINIMO_APARTADO:
            a, _, t = trozos[-2]
            trozos[-2:] = [(a, trozos[-1][1], t)]
        # Los muy largos, por párrafos: «Título (1/3)», «Título (2/3)»…
        largos: list[tuple[int, int, str | None]] = []
        for a, b, t in trozos:
            partes = _partir(texto, a, b, pagina) if b - a > pagina * VECES_PAGINA_MAX else [(a, b)]
            base = t or titulo_documento or etiqueta_parte
            for k, (x, y) in enumerate(partes, start=1):
                largos.append((x, y, base if len(partes) == 1 else f"{base} ({k}/{len(partes)})"))
        trozos = largos
    else:
        partes = _partir(texto, 0, len(texto), pagina)
        trozos = [(a, b, None) for a, b in partes]
        # Sin encabezados, un último tramo muy corto se pega al anterior.
        if len(trozos) > 1 and len(texto[trozos[-1][0]:trozos[-1][1]].strip()) < MINIMO_APARTADO:
            trozos[-2:] = [(trozos[-2][0], trozos[-1][1], None)]
    ideas: list[Idea] = []
    for n, (a, b, t) in enumerate(trozos, start=1):
        cuerpo = _sin_encabezado(texto[a:b])
        if not cuerpo:
            continue
        nombre = t or (f"{etiqueta_parte} {n}" if not apartados else (titulo_documento or f"{etiqueta_parte} {n}"))
        ideas.append(Idea(f"i{len(ideas) + 1}", nombre[:200], cuerpo, a, b))
    return ideas
