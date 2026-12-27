from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret_key: str
    row_token_key: str                     # signs import row tokens; never the JWT secret (4a-R3)
    frontend_url: str = "http://localhost:5180"
    allowed_email_domains: str
    token_days_default: int = 1
    token_days_remember: int = 30
    max_body_bytes: int = 1_048_576
    # H1: the anonymous first-run setup exists only where this is switched on (local dev).
    # Cloud environments create the first admin with `python -m seeds.create_admin`.
    allow_first_run_setup: bool = False
    enable_api_docs: bool = False
    vb_instance_id: str | None = None
    vb_installation_kind: str | None = None
    vb_archive_dir: str | None = None
    vb_archive_key_dir: str | None = None

    @property
    def email_domains(self) -> set[str]:
        return {d.strip().lower() for d in self.allowed_email_domains.split(",") if d.strip()}


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if len(s.jwt_secret_key) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters")
    if len(s.row_token_key) < 32 or s.row_token_key == s.jwt_secret_key:
        raise RuntimeError("ROW_TOKEN_KEY must be at least 32 characters and differ from JWT_SECRET_KEY")
    if not s.email_domains:
        raise RuntimeError("ALLOWED_EMAIL_DOMAINS must name at least one FTC domain")
    return s
