"""Configuration management for job service."""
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

    # Redis
    REDIS_HOST: str = os.getenv("REDIS_HOST", "redis")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))

    # MinIO/S3
    S3_ENDPOINT: str = os.getenv("S3_ENDPOINT", "http://minio:9000")
    S3_ACCESS_KEY: str = os.getenv("S3_ACCESS_KEY", "minioadmin")
    S3_SECRET_KEY: str = os.getenv("S3_SECRET_KEY", "minioadmin")
    S3_BUCKET: str = os.getenv("S3_BUCKET", "docextract-invoices")
    S3_REGION: str = os.getenv("S3_REGION", "us-east-1")

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Service Info
    SERVICE_NAME: str = "job-service"
    SERVICE_VERSION: str = "1.0.0"


settings = Settings()
