"""Configuration management for validation service."""
import os


class Settings:
    """Application settings loaded from environment variables."""

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL")
    if not DATABASE_URL:
        raise ValueError("DATABASE_URL environment variable is required")

    # Redis
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://redis:6379")
    REDIS_HOST: str = os.getenv("REDIS_HOST", "redis")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))

    # Validation Configuration
    OCR_CONFIDENCE_THRESHOLD: float = float(os.getenv("OCR_CONFIDENCE_THRESHOLD", "0.7"))
    LINE_ITEM_TOLERANCE_PERCENT: float = float(os.getenv("LINE_ITEM_TOLERANCE_PERCENT", "1.0"))
    VALIDATION_TIMEOUT_SECONDS: int = int(os.getenv("VALIDATION_TIMEOUT_SECONDS", "30"))

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Service Info
    SERVICE_NAME: str = "validation-service"
    SERVICE_VERSION: str = "1.0.0"


settings = Settings()
