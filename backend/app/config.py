from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://relay:relay@localhost:55432/relay"
    rabbitmq_url: str = "amqp://relay:relay@localhost:5672/"
    api_token: SecretStr | None = None
    dashboard_password: SecretStr | None = Field(default=None, min_length=32)
    dashboard_secure_cookie: bool = True
    simulator_token: SecretStr | None = None
    simulator_origin: str | None = None
    request_timeout_seconds: float = 10.0
    allow_private_destinations: bool = True
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
