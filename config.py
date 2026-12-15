from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""  # only the agent needs it; ingest and tests do not
    model: str = "claude-sonnet-5-5"

    docs_dir: str = "./docs"
    index_path: str = "./data/index.pkl"

    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    notify_emails: str = ""  # comma-separated

    # Google Drive sync (knowledge/drive_sync.py)
    drive_folder_ids: str = ""  # comma-separated allowlist of folder (or file) IDs
    drive_sync_dir: str = "./drive_docs"
    drive_max_file_mb: float = 25  # larger downloads are skipped; 0 = no limit
    google_credentials_path: str = ".secrets/credentials.json"
    google_token_path: str = ".secrets/token.json"
    # Hosted servers: the service-account key JSON itself (not a path), from the
    # host's secrets. When set, Drive sync uses it instead of the browser sign-in.
    google_service_account_json: str = ""
    index_refresh_hours: float = 24  # hosted app re-syncs Drive when the index is older

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_user and self.smtp_password and self.recipient_list)

    @property
    def recipient_list(self) -> list[str]:
        return [e.strip() for e in self.notify_emails.split(",") if e.strip()]

    @property
    def drive_folder_list(self) -> list[str]:
        return [f.strip() for f in self.drive_folder_ids.split(",") if f.strip()]


settings = Settings()
