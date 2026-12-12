import base64
from functools import lru_cache
import json
import os
from pathlib import Path
import tempfile
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_URL = f"sqlite:///{(BASE_DIR / 'riseon.db').as_posix()}"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    app_name: str = "Riseon Event Planners"
    database_url: str = DEFAULT_SQLITE_URL

    owner_username: str = "owner"
    owner_password: str = "riseon123"
    jwt_secret: str = "riseon-dev-jwt-secret-key-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 525600

    letterhead_image_path: str = "./app/assets/letterhead.jpg"
    agreements_dir: str = "./generated_agreements"
    fixed_terms_path: str = "./app/assets/agreement_fixed_terms.json"
    fonts_dir: str = "./app/assets/fonts"
    cors_origins: str = "*"

    # Automatic Google Drive backup settings
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""
    google_refresh_token: str = ""
    google_drive_folder_id: str = ""
    google_backup_interval_hours: int = 24
    google_backup_keep_count: int = 3

    # Google Firebase (Cloud Firestore) storage settings
    firebase_service_account_json: str = ""
    firebase_credentials_path: str = ""
    firebase_project_id: str = ""
    firebase_client_email: str = ""
    firebase_private_key: str = ""
    firebase_database_id: str = "(default)"

    # Optional Meta WhatsApp Cloud API settings for silent background confirmation
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_template_name: str = ""
    whatsapp_template_lang: str = "en"

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def model_post_init(self, __context) -> None:
        # Support Vercel Marketplace Postgres integrations that inject POSTGRES_URL.
        if self.database_url in (DEFAULT_SQLITE_URL, "sqlite:///./riseon.db"):
            fallback_pg = os.getenv("POSTGRES_URL") or os.getenv("POSTGRES_PRISMA_URL")
            if fallback_pg and fallback_pg.strip():
                self.database_url = fallback_pg.strip()

    @property
    def is_serverless(self) -> bool:
        return bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))

    @property
    def firebase_credentials(self) -> dict[str, str] | None:
        raw_json = self.firebase_service_account_json.strip()
        if raw_json:
            if not raw_json.startswith("{"):
                raw_json = base64.b64decode(raw_json).decode("utf-8")
            parsed = json.loads(raw_json)
            if (
                parsed.get("project_id")
                and parsed.get("client_email")
                and parsed.get("private_key")
            ):
                return {
                    "project_id": str(parsed["project_id"]).strip(),
                    "client_email": str(parsed["client_email"]).strip(),
                    "private_key": str(parsed["private_key"]).replace("\\n", "\n"),
                }

        if self.firebase_credentials_path.strip():
            cred_path = self.resolve_path(self.firebase_credentials_path.strip())
            if cred_path.exists():
                parsed = json.loads(cred_path.read_text(encoding="utf-8"))
                return {
                    "project_id": str(parsed["project_id"]).strip(),
                    "client_email": str(parsed["client_email"]).strip(),
                    "private_key": str(parsed["private_key"]).replace("\\n", "\n"),
                }

        if (
            self.firebase_project_id.strip()
            and self.firebase_client_email.strip()
            and self.firebase_private_key.strip()
        ):
            return {
                "project_id": self.firebase_project_id.strip(),
                "client_email": self.firebase_client_email.strip(),
                "private_key": self.firebase_private_key.replace("\\n", "\n"),
            }
        return None

    @property
    def firebase_enabled(self) -> bool:
        return self.firebase_credentials is not None

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(
            self.whatsapp_access_token.strip()
            and self.whatsapp_phone_number_id.strip()
        )

    @property
    def cors_origins_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def resolved_letterhead_path(self) -> Path:
        return self.resolve_path(self.letterhead_image_path)

    @property
    def resolved_agreements_dir(self) -> Path:
        if self.is_serverless and self.agreements_dir == "./generated_agreements":
            return Path(tempfile.gettempdir()) / "riseon_generated_agreements"
        return self.resolve_path(self.agreements_dir)

    @property
    def resolved_fixed_terms_path(self) -> Path:
        return self.resolve_path(self.fixed_terms_path)

    @property
    def resolved_fonts_dir(self) -> Path:
        return self.resolve_path(self.fonts_dir)

    @property
    def sqlite_db_file(self) -> Path | None:
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            return None
        raw = self.database_url[len(prefix):]
        p = Path(raw)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
