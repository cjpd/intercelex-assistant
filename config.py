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

    @property
    def recipient_list(self) -> list[str]:
        return [e.strip() for e in self.notify_emails.split(",") if e.strip()]


settings = Settings()
