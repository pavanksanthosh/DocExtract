"""Configuration management for config service."""
import os


class Settings:
    """Application settings loaded from environment variables."""

    # Internal Service Security
    INTERNAL_SERVICE_TOKEN: str = os.getenv("INTERNAL_SERVICE_TOKEN")
    if not INTERNAL_SERVICE_TOKEN:
        raise ValueError("INTERNAL_SERVICE_TOKEN environment variable is required")

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL")
    if not DATABASE_URL:
        raise ValueError("DATABASE_URL environment variable is required")

    # Encryption
    ENCRYPTION_KEY: str = os.getenv("ENCRYPTION_KEY")
    if not ENCRYPTION_KEY:
        raise ValueError("ENCRYPTION_KEY environment variable is required")

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Service Info
    SERVICE_NAME: str = "config-service"
    SERVICE_VERSION: str = "1.0.0"


settings = Settings()
