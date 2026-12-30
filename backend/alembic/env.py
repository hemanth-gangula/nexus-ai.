from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.core.database import Base
# Import all model modules so they register on Base.metadata before autogenerate runs.
from app.models import (  # noqa: F401
    agent_chat,
    ai_eval_schedule,
    report_schedule,
    ai_observability,
    alert,
    api_key,
    chat,
    audit_log,
    dashboard,
    dataset,
    document,
    invitation,
    membership,
    ml_model,
    notification,
    organization,
    password_reset,
    rag_evaluation,
    refresh_token,
    report,
    saved_analysis,
    stored_file,
    user,
    workflow,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
# Alembic needs a sync driver; DATABASE_URL_SYNC must be a psycopg (not asyncpg) URL.
db_url = settings.database_url_sync or settings.database_url.replace("+asyncpg", "")
config.set_main_option("sqlalchemy.url", db_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL_SYNC (or DATABASE_URL) is not configured. Set it in backend/.env "
            "to a real Neon Postgres connection string before running migrations."
        )
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
