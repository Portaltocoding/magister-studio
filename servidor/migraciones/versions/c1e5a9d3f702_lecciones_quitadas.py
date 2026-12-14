"""una lección se puede quitar de su plan sin borrarla (lecciones.quitada)

Quitar una lección (desde el asesor) no borra su fila: borrarla se llevaría en cascada sus conceptos, sus preguntas, sus
apuntes y tus intentos (que no se borran nunca). Queda marcada y fuera de todo lo que se lee del plan, y se puede
recuperar. Las de antes, ninguna quitada.

Revision ID: c1e5a9d3f702
Revises: b8d2f4a6c913
Create Date: 2026-12-10 12:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c1e5a9d3f702'
down_revision: Union[str, Sequence[str], None] = 'b8d2f4a6c913'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("lecciones", sa.Column("quitada", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("lecciones", "quitada")
