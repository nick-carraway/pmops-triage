from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://pmops:pmops_dev_password@127.0.0.1:5432/pmops_triage"
    webhook_hmac_secret: str = "replace-with-strong-dev-secret"
    webhook_max_skew_seconds: int = 300


settings = Settings()
