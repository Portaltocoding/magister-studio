"""Repartir lecturas en el calendario sin plan (spec 2026-12-02): «repártemelos en el calendario como mejor veas».

Un documento detrás de otro, desde el día que se diga, con una sesión por día. Un documento largo ocupa varios días
seguidos (una lectura por día, numeradas al aplicar). Puro: ni base de datos, ni reloj; el día de inicio entra como
argumento.
"""

from dataclasses import dataclass
from datetime import date, time, timedelta


@dataclass(frozen=True)
class DocumentoALeer:
    documento_id: int
    titulo: str
    caracteres: int  # la longitud del texto extraído (0 si aún no se ha leído)
    tema: str | None = None


@dataclass(frozen=True)
class LecturaRepartida:
    fecha: date
    documento_id: int
    titulo: str
    tema: str | None
    hora: time | None


def dias_de_lectura(caracteres: int) -> int:
    """Cuántos días seguidos ocupa un documento de `caracteres` de texto, con una sesión al día de una hora de lectura y
    una de comprensión. Siempre al menos 1.

    Referencia: una página de un paper de arXiv son unos 3.000–3.500 caracteres; ReAct (33 págs.) ronda los 100.000,
    The Scaffold Effect (7 págs.) unos 25.000 y DeepSeek-R1 (86 págs., la mayoría apéndices) unos 280.000.
    """
    # TODO(usuario): la regla de cuántos días toca cada documento.
    return 1


def repartir(documentos: list[DocumentoALeer], desde: date, hora: time | None = None) -> list[LecturaRepartida]:
    """Las lecturas, en el orden de `documentos`, una por día a partir de `desde` (incluido)."""
    salida: list[LecturaRepartida] = []
    dia = desde
    for d in documentos:
        for _ in range(max(1, dias_de_lectura(d.caracteres))):
            salida.append(LecturaRepartida(dia, d.documento_id, d.titulo, d.tema, hora))
            dia += timedelta(days=1)
    return salida
