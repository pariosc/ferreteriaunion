from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8
    WHATSAPP_ENABLED: bool = False
    WHATSAPP_MODE: str = "manual"
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_API_VERSION: str = "v20.0"
    WHATSAPP_TEMPLATE_PREPARADO_LISTO: str = "preparado_listo"
    WHATSAPP_TEMPLATE_LANGUAGE: str = "es"
    WHATSAPP_DEFAULT_COUNTRY_CODE: str = "591"

    model_config = {"extra": "ignore", "env_file": ".env"}

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()
