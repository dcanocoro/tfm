from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field


class Settings(BaseSettings):
    OPENAI_API_KEY: str = Field(..., env='MY_API_KEY') 
    SECRET_KEY: str = "secret"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    PORT: int = 8000

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

settings = Settings()
