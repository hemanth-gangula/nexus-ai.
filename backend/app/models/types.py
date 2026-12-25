"""Column types that differ between the Postgres database and the SQLite
test database."""

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON
from sqlalchemy.types import TypeDecorator

# Must match app/rag/embeddings.py (not imported here: that module loads the model library).
EMBEDDING_DIMENSIONS = 384


class Embedding(TypeDecorator):
    """A pgvector `vector(384)` on Postgres (indexed, compared in the
    database); a JSON float list elsewhere. Python always sees a list."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(EMBEDDING_DIMENSIONS))
        return dialect.type_descriptor(JSON())

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.tolist() if hasattr(value, "tolist") else list(value)
