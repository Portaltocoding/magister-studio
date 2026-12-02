"""documentos que el chat de Estudio libre genera a petición (PDF de apuntes, fichas, diapositivas)

Una fila por documento, con su conversación, tipo, ficheros (rutas dentro de MAGISTER_SALIDAS), versiones de los
prompts y el trabajo de la cola que lo prepara. Borrar la conversación borra sus documentos.

Revision ID: d9b3f1a7c2e4
Revises: c7a1e9d3b5f2
Create Date: 2026-11-20 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'd9b3f1a7c2e4'
down_revision: Union[str, Sequence[str], None] = 'c7a1e9d3b5f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "documentos_chat",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("conversacion_id", sa.BigInteger(), nullable=False),
        sa.Column("mensaje_id", sa.BigInteger(), nullable=True),
        sa.Column("tipo", sa.String(length=15), nullable=False),
        sa.Column("titulo", sa.String(length=200), server_default="", nullable=False),
        sa.Column("peticion", sa.Text(), server_default="", nullable=False),
        sa.Column("idioma", sa.String(length=2), server_default="es", nullable=False),
        sa.Column("estado", sa.String(length=10), server_default="pendiente", nullable=False),
        sa.Column("ficheros", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("versiones", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("trabajo_id", sa.BigInteger(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("tipo in ('apuntes', 'fichas', 'diapositivas')", name="ck_documentos_chat_tipo"),
        sa.CheckConstraint("estado in ('pendiente', 'listo', 'fallido')", name="ck_documentos_chat_estado"),
        sa.ForeignKeyConstraint(["conversacion_id"], ["conversaciones.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mensaje_id"], ["mensajes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_documentos_chat_conversacion", "documentos_chat", ["conversacion_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_documentos_chat_conversacion", table_name="documentos_chat")
    op.drop_table("documentos_chat")
