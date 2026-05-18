from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://admin_pos:oskar8937@localhost:5433/pos_pinturas"
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    model_config = {"extra": "ignore", "env_file": ".env"}

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()