"""Application settings loaded from environment variables or .env."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = (
        "postgresql+asyncpg://claimdesk:claimdesk@localhost:5433/claimdesk"
    )
    JWT_SECRET: str = "dev-only-change-me"
    ACCESS_TOKEN_MINUTES: int = 30
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


settings = Settings()

