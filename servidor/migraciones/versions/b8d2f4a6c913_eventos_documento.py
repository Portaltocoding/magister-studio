"""las lecturas del calendario saben qué documento leer (eventos.documento_id)

ADR-0026. Columna opcional: un evento que apuntas tú no tiene documento. Las lecturas que ya estaban (repartidas antes
de esta columna) se enlazan por el título: el del documento, quitando el «(1/2)», y del mismo tema si el evento lo
tiene. Solo cuando hay un único documento así; si no cuadra, se quedan sin enlazar como antes.

Revision ID: b8d2f4a6c913
Revises: a7c3e91b5d28
Create Date: 2026-12-02 12:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b8d2f4a6c913'
down_revision: Union[str, Sequence[str], None] = 'a7c3e91b5d28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ENLAZAR_POR_TITULO = r"""
UPDATE eventos e SET documento_id = m.documento_id
FROM (
    SELECT e2.id AS evento_id, min(d.id) AS documento_id, count(*) AS n
    FROM eventos e2
    JOIN documentos d ON d.titulo = regexp_replace(e2.titulo, ' \(\d+/\d+\)$', '')
                     AND (e2.tema_id IS NULL OR d.tema_id = e2.tema_id)
    WHERE e2.tipo = 'deber' AND e2.documento_id IS NULL
    GROUP BY e2.id
) m
WHERE e.id = m.evento_id AND m.n = 1
"""


def upgrade() -> None:
    op.add_column("eventos", sa.Column("documento_id", sa.BigInteger(),
                                       sa.ForeignKey("documentos.id", ondelete="SET NULL"), nullable=True))
    op.execute(ENLAZAR_POR_TITULO)


def downgrade() -> None:
    op.drop_column("eventos", "documento_id")
