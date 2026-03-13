"""Configuration management for API server."""
import os
from typing import List


class Settings:
    """Application settings loaded from environment variables."""

    # JWT Configuration
    JWT_SECRET: str = os.getenv("JWT_SECRET")
    if not JWT_SECRET:
        raise ValueError("JWT_SECRET environment variable is required")
    
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "15"))

    # Internal Service Security
    INTERNAL_SERVICE_TOKEN: str = os.getenv("INTERNAL_SERVICE_TOKEN")
    if not INTERNAL_SERVICE_TOKEN:
        raise ValueError("INTERNAL_SERVICE_TOKEN environment variable is required")

    # Service URLs
    AUTH_SERVICE_URL: str = os.getenv("AUTH_SERVICE_URL", "http://auth-service:8001")
    UPLOAD_SERVICE_URL: str = os.getenv("UPLOAD_SERVICE_URL", "http://upload-service:8002")
    JOB_SERVICE_URL: str = os.getenv("JOB_SERVICE_URL", "http://job-service:8003")
    CONFIG_SERVICE_URL: str = os.getenv("CONFIG_SERVICE_URL", "http://config-service:8004")

    # CORS
    CORS_ORIGINS: List[str] = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Service Info
    SERVICE_NAME: str = "api-server"
    SERVICE_VERSION: str = "1.0.0"


settings = Settings()
