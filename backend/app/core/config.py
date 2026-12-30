import secrets
import warnings
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def postgres_urls(url: str) -> tuple[str, str | None]:
    """(async URL, sync URL) for a PostgreSQL connection string in any of the
    usual forms; other databases (SQLite in tests) come back unchanged."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in ("postgres", "postgresql", "postgresql+asyncpg", "postgresql+psycopg"):
        return url, None
    query = dict(parse_qsl(parts.query))
    needs_ssl = query.get("sslmode", "").lower() in ("require", "verify-ca", "verify-full") or query.get("ssl") in (
        "require",
        "true",
    )
    # asyncpg: only ssl=require; libpq options such as channel_binding aren't accepted.
    async_query = urlencode({"ssl": "require"}) if needs_ssl else ""
    # psycopg (libpq) understands sslmode and channel_binding.
    sync_params = {k: v for k, v in query.items() if k != "ssl"}
    if needs_ssl:
        sync_params.setdefault("sslmode", "require")
    async_url = urlunsplit(("postgresql+asyncpg", parts.netloc, parts.path, async_query, ""))
    sync_url = urlunsplit(("postgresql+psycopg", parts.netloc, parts.path, urlencode(sync_params), ""))
    return async_url, sync_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", alias="APP_ENV")
    app_debug: bool = Field(default=True, alias="APP_DEBUG")
    app_secret_key: str = Field(default="", alias="APP_SECRET_KEY")
    api_v1_prefix: str = Field(default="/api/v1", alias="API_V1_PREFIX")
    cors_allowed_origins: str = Field(default="http://localhost:3000", alias="CORS_ALLOWED_ORIGINS")

    database_url: str = Field(default="", alias="DATABASE_URL")
    database_url_sync: str = Field(default="", alias="DATABASE_URL_SYNC")
    db_pool_size: int = Field(default=10, alias="DB_POOL_SIZE")
    db_pool_max_overflow: int = Field(default=20, alias="DB_POOL_MAX_OVERFLOW")

    jwt_secret_key: str = Field(default="", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_access_token_expire_minutes: int = Field(default=30, alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES")
    jwt_refresh_token_expire_days: int = Field(default=7, alias="JWT_REFRESH_TOKEN_EXPIRE_DAYS")

    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model: str = Field(default="openai/gpt-oss-120b", alias="GROQ_MODEL")
    groq_api_base: str = Field(default="https://api.groq.com", alias="GROQ_API_BASE")
    # Tried in order when GROQ_MODEL is rate-limited (Groq limits each model
    # separately). Comma-separated; empty disables fallback.
    groq_fallback_models: str = Field(
        default="openai/gpt-oss-20b,qwen/qwen3.8-27b", alias="GROQ_FALLBACK_MODELS"
    )

    embedding_provider: str = Field(default="", alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field(default="", alias="EMBEDDING_MODEL")
    embedding_dimensions: int = Field(default=384, alias="EMBEDDING_DIMENSIONS")
    # "int8" runs the 8-bit (quantized) exports of the embedding and reranker
    # models: about half the memory, for 512 MB servers. "full" (default) is
    # the original weights. Keep one precision per database.
    rag_model_precision: str = Field(default="full", alias="RAG_MODEL_PRECISION")
    # ONNX Runtime threads per model; 0 = one per CPU core.
    rag_model_threads: int = Field(default=0, alias="RAG_MODEL_THREADS")
    # Load the RAG models and Plotly at startup, so the first upload or chart
    # isn't slow. Off on small servers: startup (and waking from sleep) is
    # quicker, and the first document question pays the load instead.
    warm_up_on_start: bool = Field(default=True, alias="WARM_UP_ON_START")

    rag_chunk_size: int = Field(default=800, alias="RAG_CHUNK_SIZE")
    rag_chunk_overlap: int = Field(default=120, alias="RAG_CHUNK_OVERLAP")
    rag_top_k: int = Field(default=8, alias="RAG_TOP_K")

    n8n_base_url: str = Field(default="http://localhost:5678", alias="N8N_BASE_URL")
    n8n_webhook_secret: str = Field(default="", alias="N8N_WEBHOOK_SECRET")

    max_upload_size_mb: int = Field(default=100, alias="MAX_UPLOAD_SIZE_MB")
    # Relative to backend/ - every real invocation (uvicorn, pytest, Playwright's
    # webServer) runs with that as cwd. A "./backend/..." default here silently
    # created a nested backend/backend/app/uploads/ the first time this ran for
    # real against a live upload (see BUG_FIX_LOG.md).
    upload_storage_path: str = Field(default="./app/uploads", alias="UPLOAD_STORAGE_PATH")
    # "database" also keeps a copy of every uploaded or generated file in the
    # database and restores missing files from it: for hosts that wipe their
    # disk on restart (Render's free plan). "disk" (default) keeps files on
    # disk only.
    file_store: str = Field(default="disk", alias="FILE_STORE")
    # Importing from a database or a web API makes the server connect where a
    # user says. Addresses on private networks (localhost, 10.x, 192.168.x,
    # cloud metadata at 169.254.x) are refused in production so the server
    # can't be used to reach its own network; unset means allowed only
    # outside production, for importing from a database on your own machine.
    import_allow_private_hosts: bool | None = Field(default=None, alias="IMPORT_ALLOW_PRIVATE_HOSTS")
    # Most rows one database or API import may bring in.
    import_max_rows: int = Field(default=500_000, alias="IMPORT_MAX_ROWS")

    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    # Default for every endpoint, per signed-in user (or per IP when anonymous).
    rate_limit_per_minute: int = Field(default=120, alias="RATE_LIMIT_PER_MINUTE")
    # Login/register, per IP - the brute-force/credential-stuffing surface.
    auth_rate_limit_per_minute: int = Field(default=10, alias="AUTH_RATE_LIMIT_PER_MINUTE")
    # Endpoints that call the LLM (Groq), per user - protects the API quota.
    ai_rate_limit_per_minute: int = Field(default=20, alias="AI_RATE_LIMIT_PER_MINUTE")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def database_configured(self) -> bool:
        return bool(self.database_url)

    @property
    def groq_fallback_models_list(self) -> list[str]:
        return [m.strip() for m in self.groq_fallback_models.split(",") if m.strip()]

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key)

    # Seconds between automatic evaluations of every active alert rule.
    # 0 turns the background scheduler off (tests, single-shot scripts).
    alert_check_interval_seconds: int = Field(default=900, alias="ALERT_CHECK_INTERVAL_SECONDS")
    # How often each organization's AI data retention policy is applied (0 = never).
    retention_check_interval_seconds: int = Field(default=3600, alias="RETENTION_CHECK_INTERVAL_SECONDS")
    # How often due report schedules are looked for (a schedule runs within this long of its time).
    report_schedule_check_interval_seconds: int = Field(default=300, alias="REPORT_SCHEDULE_CHECK_INTERVAL_SECONDS")
    eval_schedule_check_interval_seconds: int = Field(default=300, alias="EVAL_SCHEDULE_CHECK_INTERVAL_SECONDS")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Outgoing email (password reset). Without a key, development logs the
    # message instead; production sends nothing.
    resend_api_key: str = Field(default="", alias="RESEND_API_KEY")
    email_from: str = Field(default="NEXUS AI <onboarding@resend.dev>", alias="EMAIL_FROM")
    # Where links in emails point (the frontend's public address).
    frontend_base_url: str = Field(default="http://localhost:3000", alias="FRONTEND_BASE_URL")
    # Key for secrets stored in the database (e.g. Slack webhook URLs): any
    # string; unset = derived from JWT_SECRET_KEY, so changing that key then
    # means reconnecting Slack.
    data_encryption_key: str = Field(default="", alias="DATA_ENCRYPTION_KEY")
    # Hosts a Slack webhook URL may point at (comma-separated). Limits where
    # the server can be made to send requests.
    slack_webhook_hosts: str = Field(default="hooks.slack.com", alias="SLACK_WEBHOOK_HOSTS")
    password_reset_expire_minutes: int = Field(default=60, alias="PASSWORD_RESET_EXPIRE_MINUTES")
    # The refresh token lives in an HttpOnly cookie. Secure defaults to on in
    # production. SameSite "lax" needs the frontend and API on the same site
    # (e.g. app.example.com and api.example.com); use "none" only if they
    # can't be, and expect browsers that block third-party cookies to sign
    # users out when their access token expires.
    refresh_cookie_secure: bool | None = Field(default=None, alias="REFRESH_COOKIE_SECURE")
    refresh_cookie_samesite: str = Field(default="lax", alias="REFRESH_COOKIE_SAMESITE")
    refresh_cookie_domain: str | None = Field(default=None, alias="REFRESH_COOKIE_DOMAIN")

    @property
    def private_hosts_allowed(self) -> bool:
        if self.import_allow_private_hosts is None:
            return not self.is_production
        return self.import_allow_private_hosts

    @property
    def refresh_cookie_is_secure(self) -> bool:
        return self.is_production if self.refresh_cookie_secure is None else self.refresh_cookie_secure

    @model_validator(mode="after")
    def _normalize_database_urls(self) -> "Settings":
        # Accept the connection string exactly as Neon (or any Postgres host)
        # shows it, "postgresql://...?sslmode=require&channel_binding=require",
        # in DATABASE_URL alone: the async URL gets the asyncpg driver (which
        # takes ssl=require and no channel_binding), and DATABASE_URL_SYNC,
        # when unset, is the same database through psycopg.
        if self.database_url:
            async_url, sync_url = postgres_urls(self.database_url)
            self.database_url = async_url
            if not self.database_url_sync and sync_url:
                self.database_url_sync = sync_url
        return self

    @model_validator(mode="after")
    def _cookie_samesite(self) -> "Settings":
        value = self.refresh_cookie_samesite.lower()
        if value not in ("lax", "strict", "none"):
            raise ValueError("REFRESH_COOKIE_SAMESITE must be lax, strict or none")
        if value == "none" and not self.refresh_cookie_is_secure:
            raise ValueError("REFRESH_COOKIE_SAMESITE=none needs REFRESH_COOKIE_SECURE (browsers drop it otherwise)")
        self.refresh_cookie_samesite = value
        return self

    @model_validator(mode="after")
    def _rag_model_precision(self) -> "Settings":
        value = self.rag_model_precision.strip().lower()
        if value not in ("full", "int8"):
            raise ValueError("RAG_MODEL_PRECISION must be full or int8")
        self.rag_model_precision = value
        return self

    @model_validator(mode="after")
    def _file_store(self) -> "Settings":
        value = self.file_store.strip().lower()
        if value not in ("disk", "database"):
            raise ValueError("FILE_STORE must be disk or database")
        if value == "database" and not self.database_url_sync:
            raise ValueError("FILE_STORE=database needs DATABASE_URL_SYNC (files are restored over it)")
        self.file_store = value
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in ("production", "prod")

    @model_validator(mode="after")
    def _production_requirements(self) -> "Settings":
        # Fail fast at startup instead of running a production server with
        # an ephemeral signing key or a wildcard CORS policy.
        if self.is_production:
            problems = []
            if len(self.jwt_secret_key) < 32:
                problems.append("JWT_SECRET_KEY must be set to a random value of at least 32 characters")
            if "*" in self.cors_origins_list:
                problems.append("CORS_ALLOWED_ORIGINS must list exact origins, not '*'")
            if not self.database_url:
                problems.append("DATABASE_URL must be set")
            if self.refresh_cookie_secure is False:
                problems.append("REFRESH_COOKIE_SECURE can't be false in production")
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self

    @model_validator(mode="after")
    def _ensure_jwt_secret(self) -> "Settings":
        # Never sign tokens with an empty key. If JWT_SECRET_KEY wasn't set in
        # .env, generate an ephemeral per-process secret so auth still works
        # in dev, with a clear warning rather than silent insecurity. Tokens
        # issued before a restart will not validate after one - expected for
        # an ephemeral key, and resolved by setting a real JWT_SECRET_KEY.
        if not self.jwt_secret_key:
            object.__setattr__(self, "jwt_secret_key", secrets.token_urlsafe(64))
            warnings.warn(
                "JWT_SECRET_KEY is not set - using an ephemeral per-process secret. "
                "Set JWT_SECRET_KEY in .env for any persistent or production use.",
                stacklevel=2,
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
