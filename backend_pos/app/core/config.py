from pathlib import Path

from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALLOWED_ORIGINS: str = "http://localhost:4300,http://127.0.0.1:4300"
    ENABLE_DB_RESTORE: bool = False
    BACKUP_ALLOWED_ROOTS: str = "/app/backups"
    BACKUP_PRODUCT_IMAGES_DIR: str = "/app/app/static/productos"
    BACKUP_ENCRYPTION_KEY: str = ""
    BACKUP_ENCRYPTION_KEY_FILE: str = ""
    BACKUP_RESTORE_MAX_BYTES: int = 2 * 1024 * 1024 * 1024
    BACKUP_SCHEDULER_ENABLED: bool = True
    # Licencia: tope de cuentas admin y hash de la clave del propietario (ver app/core/licencia.py).
    MAX_CUENTAS_ADMIN: int = 2
    CLAVE_PROPIETARIO_HASH: str = ""

    @property
    def docs_enabled(self) -> bool:
        return self.ENVIRONMENT.lower() not in {"production", "prod"}

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def backup_allowed_roots_list(self) -> list[str]:
        return [path.strip() for path in self.BACKUP_ALLOWED_ROOTS.split(",") if path.strip()]

    @property
    def backup_encryption_secret(self) -> str:
        if self.BACKUP_ENCRYPTION_KEY:
            return self.BACKUP_ENCRYPTION_KEY
        if self.BACKUP_ENCRYPTION_KEY_FILE:
            try:
                return Path(self.BACKUP_ENCRYPTION_KEY_FILE).read_text(encoding="utf-8").strip()
            except OSError as error:
                raise ValueError("No se pudo leer la clave de cifrado de backups") from error
        return ""

    model_config = {"extra": "ignore", "env_file": ".env"}

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()
