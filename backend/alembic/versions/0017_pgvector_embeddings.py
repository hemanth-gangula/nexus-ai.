"""pgvector embeddings

Moves document_chunks.embedding from a JSON list to a pgvector
vector(384), with an HNSW index for cosine distance and a GIN full-text
index for the keyword half of hybrid search. Postgres only.

Revision ID: 0017_pgvector_embeddings
Revises: 0016_ai_retention
Create Date: 2026-12-25

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0017_pgvector_embeddings"
down_revision: Union[str, None] = "0016_ai_retention"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # A JSON array's text form ("[0.1, 0.2, ...]") is valid vector input.
    op.execute(
        "ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector(384) USING (embedding::text)::vector(384)"
    )
    op.execute(
        "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    op.execute(
        "CREATE INDEX ix_document_chunks_text_fts ON document_chunks "
        "USING gin (to_tsvector('simple', text))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_text_fts")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_hnsw")
    op.execute(
        "ALTER TABLE document_chunks ALTER COLUMN embedding TYPE jsonb USING (embedding::text)::jsonb"
    )
