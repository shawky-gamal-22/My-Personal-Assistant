from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    CHAT_MODEL_NAME: str
    TEMPERATURE: float
    MAX_RETRIES: int

    GROQ_API_KEY: str

    LLM_TYPE: str

    DATABASE_PATH: str


def get_settings() -> Settings:
    return Settings()
