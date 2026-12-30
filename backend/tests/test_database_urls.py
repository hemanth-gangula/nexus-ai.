"""DATABASE_URL accepts the connection string as hosts show it."""

from app.core.config import Settings, postgres_urls

NEON = "postgresql://owner:pa%40ss@ep-x-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"


def test_neon_string_as_copied():
    async_url, sync_url = postgres_urls(NEON)
    assert async_url == "postgresql+asyncpg://owner:pa%40ss@ep-x-pooler.ap-southeast-1.aws.neon.tech/neondb?ssl=require"
    assert sync_url == (
        "postgresql+psycopg://owner:pa%40ss@ep-x-pooler.ap-southeast-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )


def test_urls_already_in_driver_form_keep_working():
    async_url, sync_url = postgres_urls("postgresql+asyncpg://u:p@h/db?ssl=require")
    assert async_url == "postgresql+asyncpg://u:p@h/db?ssl=require"
    assert sync_url == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert postgres_urls("postgres://u:p@localhost:5432/db") == (
        "postgresql+asyncpg://u:p@localhost:5432/db",
        "postgresql+psycopg://u:p@localhost:5432/db",
    )


def test_other_databases_are_left_alone():
    assert postgres_urls("sqlite+aiosqlite:///:memory:") == ("sqlite+aiosqlite:///:memory:", None)


def test_settings_fill_in_the_sync_url_only_when_unset():
    settings = Settings(DATABASE_URL=NEON, DATABASE_URL_SYNC="")
    assert settings.database_url.startswith("postgresql+asyncpg://") and settings.database_url.endswith("?ssl=require")
    assert settings.database_url_sync.startswith("postgresql+psycopg://")
    explicit = Settings(DATABASE_URL=NEON, DATABASE_URL_SYNC="postgresql+psycopg://other/db")
    assert explicit.database_url_sync == "postgresql+psycopg://other/db"
