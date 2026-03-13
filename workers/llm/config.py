"""Configuration management for LLM worker."""
import os


class Settings:
    """Application settings loaded from environment variables."""

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL")
    if not DATABASE_URL:
        raise ValueError("DATABASE_URL environment variable is required")

    # Redis
    REDIS_HOST: str = os.getenv("REDIS_HOST", "redis")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))

    # Cloud LLM Configuration (optional - only used if configured in database)
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-3.5-turbo")
    LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.1"))
    LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "2000"))

    # Local SLM Configuration (default)
    # Using 0.5B model for lower memory footprint - can upgrade to 3B with more RAM
    SLM_MODEL: str = os.getenv("SLM_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
    SLM_TEMPERATURE: float = float(os.getenv("SLM_TEMPERATURE", "0.1"))
    SLM_MAX_TOKENS: int = int(os.getenv("SLM_MAX_TOKENS", "2000"))
    USE_QUANTIZATION: bool = os.getenv("USE_QUANTIZATION", "false").lower() == "true"

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Worker Info
    WORKER_NAME: str = "llm-worker"
    WORKER_VERSION: str = "1.0.0"


settings = Settings()
