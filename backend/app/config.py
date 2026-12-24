from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://relay:relay@localhost:55432/relay"
    rabbitmq_url: str = "amqp://relay:relay@localhost:5672/"
    api_token: str = "dev-token"
    request_timeout_seconds: float = 10.0
    allow_private_destinations: bool = True
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
