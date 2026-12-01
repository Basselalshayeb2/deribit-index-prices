from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr
    postgres_host: str = "db"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    deribit_url: str = "https://www.deribit.com/api/v2"
    deribit_timeout: float = Field(default=8, gt=0, le=15)

    # Escape credentials through SQLAlchemy's URL builder.
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
