"""el chat también hace vídeos: el tipo «video» en documentos_chat

El guion gráfico del vídeo se guarda como un fichero más del documento (clave «json»); solo cambia la restricción del tipo.

Revision ID: e4a8c1d6b7f3
Revises: d9b3f1a7c2e4
Create Date: 2026-11-27 12:00:00

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e4a8c1d6b7f3'
down_revision: Union[str, Sequence[str], None] = 'd9b3f1a7c2e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_documentos_chat_tipo", "documentos_chat", type_="check")
    op.create_check_constraint("ck_documentos_chat_tipo", "documentos_chat", "tipo in ('apuntes', 'fichas', 'diapositivas', 'video')")


def downgrade() -> None:
    # Los vídeos del chat no caben en la restricción de antes: se quitan (y sus ficheros se quedan huérfanos en las salidas).
    op.execute("delete from documentos_chat where tipo = 'video'")
    op.drop_constraint("ck_documentos_chat_tipo", "documentos_chat", type_="check")
    op.create_check_constraint("ck_documentos_chat_tipo", "documentos_chat", "tipo in ('apuntes', 'fichas', 'diapositivas')")
