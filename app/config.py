from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    base_url: str = "http://localhost:8000"
    session_secret: str
    cookie_secure: bool = False
    site_dir: Path
    protected_pages: str = "profile.html"
    # Folder that the "file" paths in site/data/skills.json are relative to. Book PDFs stay here,
    # outside SITE_DIR, and are served one page range at a time by /api/books/{id}/pages.
    books_dir: Path | None = None

    entra_client_id: str = ""
    entra_client_secret: str = ""
    entra_authority_tenant: str = "common"
    entra_allowed_tenants: str = ""

    external_tenant_name: str = ""
    external_client_id: str = ""
    external_client_secret: str = ""

    # Supabase Auth (email-code sign-in). Project URL and publishable key from Project Settings > API.
    supabase_url: str = ""
    supabase_publishable_key: str = ""

    @property
    def protected_list(self) -> list[str]:
        return _split(self.protected_pages)

    @property
    def allowed_tenants(self) -> set[str]:
        return {t.lower() for t in _split(self.entra_allowed_tenants)}


@lru_cache
def get_settings() -> Settings:
    return Settings()
