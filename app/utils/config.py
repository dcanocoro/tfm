from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, computed_field


class Settings(BaseSettings):
    """Configuration settings for the application."""
    OPENAI_API_KEY: str = Field(..., env='OPENAI_API_KEY')

    SECRET_KEY: str = Field("secret", env="SECRET_KEY")
    NEWSAPI_KEY: str = Field(..., env='NEWSAPI_KEY')
    TAVILY_API_KEY: str = Field(..., env='TAVILY_API_KEY')
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 3600

    PORT: int = 8000

    # Database connection parameters
    DB_USER: str = Field("", env="DB_USER")
    DB_PASSWORD: str = Field("", env="DB_PASSWORD")
    DB_HOST: str = Field("", env="DB_HOST")
    DB_PORT: int = Field(5432, env="DB_PORT")
    DB_NAME: str = Field("app.db", env="DB_NAME")
    LOG_DB_NAME: str = Field("log.db", env="LOG_DB_NAME")
    ttl_output_dir: str = Field("data/memory", env="ttl_output_dir")

    @computed_field
    @property
    def DATABASE_URL(self) -> str:
        """Constructs the database URL from individual components."""
        if self.DB_HOST:
            return f"postgresql+psycopg2://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        return f"sqlite:///{self.DB_NAME}"

    @computed_field
    @property
    def LOG_DATABASE_URL(self) -> str:
        """Connection URL for the logging database."""
        if self.DB_HOST:
            return f"postgresql+psycopg2://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.LOG_DB_NAME}"
        return f"sqlite:///{self.LOG_DB_NAME}"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
