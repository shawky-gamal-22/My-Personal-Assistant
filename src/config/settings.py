from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):

    CHAT_MODEL_NAME: str
    TEMPERATURE: float
    MAX_RETRIES: int

    GROQ_API_KEY: str

    LLM_TYPE: str

    DATABASE_PATH: str

    class Config:
        env_file = ".env"


def get_settings() -> Settings:
    return Settings()
