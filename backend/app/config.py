from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (or the repo's .env file)."""

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    db_host: str = "localhost"
    db_port: int = 5433
    db_sslmode: str = "prefer"  # "require" for a managed Postgres such as Neon
    app_db_password: str
    demo_owner_password: str
    demo_reader_password: str

    llm_provider: str = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:3b"
    llm_api_base_url: str = ""
    llm_api_key: str = ""
    llm_api_model: str = ""

    # Encrypts the credentials of databases users connect (a Fernet key). Empty: connecting is turned off.
    connection_encryption_key: str = ""
    # Development and tests only: allow user databases on localhost and private networks.
    allow_private_db_hosts: bool = False
    max_connections_per_user: int = 5
    connects_per_minute: int = 5  # connection tests per user; also stops the API being used as a port scanner

    # Email (verification and password reset) through Resend. Without a key, email_log=true writes the
    # message to the log instead (local development only); otherwise email features are off.
    resend_api_key: str = ""
    email_from: str = "Chat with your database <onboarding@resend.dev>"
    email_log: bool = False

    daily_questions: int = 50  # per signed-up user per UTC day; a user's own LLM key lifts it
    guest_daily_questions: int = 15

    sentry_dsn: str = ""  # error tracking; empty = off
    sentry_environment: str = "production"
    admin_emails: str = ""  # comma-separated; these signed-up users can open /admin

    cookie_secure: bool = False  # set true when served over HTTPS
    allowed_origins: str = "http://localhost:3000"  # comma-separated; checked on state-changing requests
    auth_per_minute: int = 10  # login/register attempts per IP and email
    guests_per_minute: int = 10  # demo accounts created per IP
    asks_per_minute: int = 20
    guest_asks_per_minute: int = 6

    def _dsn(self, user: str, password: str, db: str) -> str:
        return f"postgresql://{user}:{password}@{self.db_host}:{self.db_port}/{db}?sslmode={self.db_sslmode}"

    @property
    def app_dsn(self) -> str:
        return self._dsn("app_user", self.app_db_password, "app_db")

    @property
    def demo_owner_dsn(self) -> str:
        return self._dsn("demo_owner", self.demo_owner_password, "demo_db")

    @property
    def demo_reader_dsn(self) -> str:
        return self._dsn("demo_reader", self.demo_reader_password, "demo_db")


settings = Settings()
