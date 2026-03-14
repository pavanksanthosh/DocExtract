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

    # Job Processing Timeout (seconds)
    JOB_TIMEOUT_SECONDS: int = int(os.getenv("JOB_TIMEOUT_SECONDS", "300"))  # 5 minutes
    
    # LLM Inference Timeout (seconds) - timeout for a single model.generate() call
    INFERENCE_TIMEOUT_SECONDS: int = int(os.getenv("INFERENCE_TIMEOUT_SECONDS", "180"))  # 3 minutes

    # Retry and Dead-Letter Queue Configuration
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))
    DLQ_STREAM_NAME: str = os.getenv("DLQ_STREAM_NAME", "invoice:llm_dlq")

    # Pending Message Recovery Configuration
    PENDING_IDLE_TIME_MS: int = int(os.getenv("PENDING_IDLE_TIME_MS", "60000"))  # 60 seconds
    PENDING_CHECK_INTERVAL: int = int(os.getenv("PENDING_CHECK_INTERVAL", "10"))

    # Orphan Consumer Cleanup Configuration
    ORPHAN_CONSUMER_IDLE_MS: int = int(os.getenv("ORPHAN_CONSUMER_IDLE_MS", "300000"))  # 5 minutes
    ORPHAN_CLEANUP_INTERVAL_SECONDS: int = int(os.getenv("ORPHAN_CLEANUP_INTERVAL_SECONDS", "60"))

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Worker Info
    WORKER_NAME: str = "llm-worker"
    WORKER_VERSION: str = "1.0.0"


settings = Settings()
