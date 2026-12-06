from config.settings import get_settings
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI


class LLMFactory:
    def __init__(self):
        self.settings = get_settings()

    def create_llm(self, name):
        if name == "GROQ":
            return ChatGroq(
                api_key=self.settings.GROQ_API_KEY,
                model_name=self.settings.CHAT_MODEL_NAME,
                temperature=self.settings.TEMPERATURE,
                max_retries=self.settings.MAX_RETRIES,
            )
        elif name == "LOCAL":
            return ChatOpenAI(
                model_name=self.settings.CHAT_LOCAL_MODEL_NAME,
                base_url=self.settings.OPENAI_BASE_URL,
                api_key=self.settings.OPENAI_API_KEY,
                temperature=self.settings.TEMPERATURE,
                max_retries=self.settings.MAX_RETRIES,
            )
        raise ValueError(f"Unsupported LLM_TYPE: {name}")
