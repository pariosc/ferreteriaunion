from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    WHATSAPP_ENABLED: bool = False
    WHATSAPP_MODE: str = "manual"
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_API_VERSION: str = "v20.0"
    WHATSAPP_TEMPLATE_PREPARADO_LISTO: str = "preparado_listo"
    WHATSAPP_TEMPLATE_LANGUAGE: str = "es"
    WHATSAPP_DEFAULT_COUNTRY_CODE: str = "591"
    ALLOWED_ORIGINS: str = "http://localhost:4200,http://127.0.0.1:4200,https://localhost:4200,https://127.0.0.1:4200"
    ENABLE_DB_RESTORE: bool = False
    BACKUP_ALLOWED_ROOTS: str = "/app/backups"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def backup_allowed_roots_list(self) -> list[str]:
        return [path.strip() for path in self.BACKUP_ALLOWED_ROOTS.split(",") if path.strip()]

    model_config = {"extra": "ignore", "env_file": ".env"}

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()
