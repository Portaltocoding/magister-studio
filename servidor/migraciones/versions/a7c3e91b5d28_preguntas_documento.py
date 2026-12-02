"""modo foco sobre un documento: las preguntas por idea (preguntas_documento)

Una pregunta con su respuesta de referencia por idea de una versión de documento (ADR-0024). Única por (versión, clave).

Revision ID: a7c3e91b5d28
Revises: e4a8c1d6b7f3
Create Date: 2026-11-27 23:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a7c3e91b5d28'
down_revision: Union[str, Sequence[str], None] = 'e4a8c1d6b7f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "preguntas_documento",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger(), sa.ForeignKey("versiones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("clave", sa.String(20), nullable=False),
        sa.Column("enunciado", sa.Text(), nullable=False),
        sa.Column("fantasma", sa.Text(), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("version_id", "clave", name="uq_preguntas_documento_version_clave"),
    )


def downgrade() -> None:
    op.drop_table("preguntas_documento")
