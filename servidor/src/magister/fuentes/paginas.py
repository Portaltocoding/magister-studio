"""Un PDF tal cual, para leerlo en el modo foco con sus diagramas (ADR-0027): cada página como imagen y, encima, los
bloques que se leen de uno en uno (párrafos, títulos, pies y figuras) con su sitio en la página.

Puro: ni base de datos, ni red, ni modelo. `ordenar` no usa PyMuPDF (tiene pruebas con bloques escritos a mano);
`maqueta_pdf` y `pagina_png` sí, y como pintan y leen el PDF entero, se llaman fuera del bucle (`asyncio.to_thread`).
"""

from dataclasses import dataclass, field

# Una figura vectorial (un diagrama dibujado con líneas, no una imagen) cuenta si ocupa al menos esto de la página.
AREA_MIN_FIGURA = 0.02
# Un bloque está en una columna si no pasa del centro de la página más que esto (en fracción del ancho).
HOLGURA_COLUMNA = 0.05
# A dos columnas si hay al menos tantos bloques de texto altos a cada lado del centro.
MIN_BLOQUES_POR_COLUMNA = 2
ALTO_BLOQUE_COLUMNA = 40  # en puntos del PDF: un párrafo, no un título suelto


@dataclass
class Bloque:
    x0: float
    y0: float
    x1: float
    y1: float
    tipo: str  # "texto" o "figura"
    texto: str = ""


@dataclass
class Pagina:
    ancho: float
    alto: float
    bloques: list[Bloque] = field(default_factory=list)


def _lado(b: Bloque, ancho: float) -> str:
    centro = ancho / 2
    holgura = ancho * HOLGURA_COLUMNA
    if b.x1 <= centro + holgura:
        return "izquierda"
    if b.x0 >= centro - holgura:
        return "derecha"
    return "ancho"


def ordenar(bloques: list[Bloque], ancho: float) -> list[Bloque]:
    """El orden de lectura de una página. A una columna, de arriba abajo. A dos columnas, por franjas: lo que ocupa todo
    el ancho (el título, una figura grande) corta la página, y entre dos cortes se lee la columna izquierda entera y
    luego la derecha."""
    altos = [b for b in bloques if b.tipo == "texto" and b.y1 - b.y0 >= ALTO_BLOQUE_COLUMNA]
    dos_columnas = (sum(1 for b in altos if _lado(b, ancho) == "izquierda") >= MIN_BLOQUES_POR_COLUMNA
                    and sum(1 for b in altos if _lado(b, ancho) == "derecha") >= MIN_BLOQUES_POR_COLUMNA)
    por_altura = sorted(bloques, key=lambda b: (round(b.y0), b.x0))
    if not dos_columnas:
        return por_altura
    salida: list[Bloque] = []
    franja: list[Bloque] = []

    def volcar() -> None:
        salida.extend(b for b in franja if _lado(b, ancho) == "izquierda")
        salida.extend(b for b in franja if _lado(b, ancho) == "derecha")
        franja.clear()

    for b in por_altura:
        if _lado(b, ancho) == "ancho":
            volcar()
            salida.append(b)
        else:
            franja.append(b)
    volcar()
    return salida


# Dos bloques de texto seguidos y con menos hueco que esto (en puntos) son el mismo párrafo: la segunda línea de un
# punto de una lista, una ecuación que el PDF parte en trozos. Entre párrafos de un paper suele haber 8-12 puntos.
HUECO_MISMO_PARRAFO = 4


def fusionar(bloques: list[Bloque], ancho: float) -> list[Bloque]:
    """Junta, en orden de lectura, el texto que va en la misma línea o pegado al anterior, en la misma columna."""
    salida: list[Bloque] = []
    for b in bloques:
        a = salida[-1] if salida else None
        if a is not None and a.tipo == b.tipo == "texto" and _lado(a, ancho) == _lado(b, ancho):
            solape = min(a.y1, b.y1) - max(a.y0, b.y0)
            misma_linea = solape > 0.5 * min(a.y1 - a.y0, b.y1 - b.y0)
            if misma_linea or 0 <= b.y0 - a.y1 <= HUECO_MISMO_PARRAFO:
                a.x0, a.y0, a.x1, a.y1 = min(a.x0, b.x0), min(a.y0, b.y0), max(a.x1, b.x1), max(a.y1, b.y1)
                a.texto = f"{a.texto} {b.texto}".strip()
                continue
        salida.append(Bloque(b.x0, b.y0, b.x1, b.y1, b.tipo, b.texto))
    return salida


def _dentro(b: Bloque, f: Bloque, margen: float = 2) -> bool:
    return b.x0 >= f.x0 - margen and b.y0 >= f.y0 - margen and b.x1 <= f.x1 + margen and b.y1 <= f.y1 + margen


def _se_tocan(a: Bloque, b: Bloque) -> bool:
    return a.x0 < b.x1 and b.x0 < a.x1 and a.y0 < b.y1 and b.y0 < a.y1


def juntar_figuras(figuras: list[Bloque]) -> list[Bloque]:
    """Las figuras que se solapan son una (una imagen con flechas dibujadas encima, un diagrama en trozos)."""
    salida: list[Bloque] = []
    for f in sorted(figuras, key=lambda x: (x.y0, x.x0)):
        for g in salida:
            if _se_tocan(f, g):
                g.x0, g.y0, g.x1, g.y1 = min(g.x0, f.x0), min(g.y0, f.y0), max(g.x1, f.x1), max(g.y1, f.y1)
                break
        else:
            salida.append(Bloque(f.x0, f.y0, f.x1, f.y1, "figura"))
    return salida


def componer(textos: list[Bloque], figuras: list[Bloque], ancho: float) -> list[Bloque]:
    """Los bloques de una página: las figuras juntas, sin el texto que va dentro de ellas (las etiquetas de un diagrama
    son parte del diagrama) y en orden de lectura."""
    figs = juntar_figuras(figuras)
    sueltos = [b for b in textos if b.texto.strip() and not any(_dentro(b, f) for f in figs)]
    return fusionar(ordenar(sueltos + figs, ancho), ancho)


def _texto_de(bloque: dict) -> str:
    lineas = []
    for linea in bloque.get("lines", []):
        # El texto de lado (el sello vertical de arXiv) no se lee.
        if abs(linea.get("dir", (1, 0))[1]) > 0.5:
            continue
        lineas.append("".join(s.get("text", "") for s in linea.get("spans", [])))
    # Fuera los caracteres de control que dejan algunas fuentes de fórmulas (los paréntesis grandes salen como \x00).
    return " ".join("".join(c for c in " ".join(lineas) if c.isprintable()).split())


def maqueta_pdf(crudo: bytes) -> list[Pagina]:
    """Por página, su tamaño y sus bloques en orden de lectura, con las coordenadas del PDF (puntos)."""
    import pymupdf

    paginas: list[Pagina] = []
    with pymupdf.open(stream=crudo, filetype="pdf") as doc:
        for p in doc:
            ancho, alto = p.rect.width, p.rect.height
            textos: list[Bloque] = []
            figuras: list[Bloque] = []
            for b in p.get_text("dict")["blocks"]:
                x0, y0, x1, y1 = b["bbox"]
                if b["type"] == 1:
                    figuras.append(Bloque(x0, y0, x1, y1, "figura"))
                elif b["type"] == 0 and (t := _texto_de(b)) and not t.isdigit():  # un número suelto: la página
                    textos.append(Bloque(x0, y0, x1, y1, "texto", t))
            for r in p.cluster_drawings():
                if r.width * r.height >= AREA_MIN_FIGURA * ancho * alto:
                    figuras.append(Bloque(r.x0, r.y0, r.x1, r.y1, "figura"))
            paginas.append(Pagina(ancho, alto, componer(textos, figuras, ancho)))
    return sin_cabeceras(paginas)


# Lo que se repite arriba o abajo en tantas páginas o más es la cabecera o el pie del PDF («Published as a conference
# paper at ICLR 2023»): no se lee.
REPETICIONES_CABECERA = 3
MARGEN_CABECERA = 0.08  # en fracción del alto: la franja de arriba y la de abajo


def sin_cabeceras(paginas: list[Pagina]) -> list[Pagina]:
    def en_margen(b: Bloque, p: Pagina) -> bool:
        return b.tipo == "texto" and (b.y1 <= p.alto * MARGEN_CABECERA or b.y0 >= p.alto * (1 - MARGEN_CABECERA))

    veces: dict[str, int] = {}
    for p in paginas:
        for t in {b.texto for b in p.bloques if en_margen(b, p)}:
            veces[t] = veces.get(t, 0) + 1
    repetidas = {t for t, n in veces.items() if n >= REPETICIONES_CABECERA}
    for p in paginas:
        p.bloques = [b for b in p.bloques if not (en_margen(b, p) and b.texto in repetidas)]
    return paginas


def pagina_png(crudo: bytes, n: int, escala: float) -> bytes:
    """La página n (desde 0) pintada a `escala` puntos por píxel. IndexError si no existe."""
    import pymupdf

    with pymupdf.open(stream=crudo, filetype="pdf") as doc:
        if not 0 <= n < doc.page_count:
            raise IndexError(n)
        return doc[n].get_pixmap(matrix=pymupdf.Matrix(escala, escala), alpha=False).tobytes("png")
