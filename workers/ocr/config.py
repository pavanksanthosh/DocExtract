"""Configuration management for OCR worker."""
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

    # MinIO/S3
    S3_ENDPOINT: str = os.getenv("S3_ENDPOINT", "http://minio:9000")
    S3_ACCESS_KEY: str = os.getenv("S3_ACCESS_KEY", "minioadmin")
    S3_SECRET_KEY: str = os.getenv("S3_SECRET_KEY", "minioadmin")
    S3_BUCKET: str = os.getenv("S3_BUCKET", "docextract-invoices")
    S3_REGION: str = os.getenv("S3_REGION", "us-east-1")

    # OCR Configuration
    OCR_LANGUAGE: str = os.getenv("OCR_LANGUAGE", "en")
    OCR_DET_DB_THRESH: float = float(os.getenv("OCR_DET_DB_THRESH", "0.3"))
    OCR_USE_DILATION: bool = os.getenv("OCR_USE_DILATION", "true").lower() == "true"
    OCR_DET_DB_UNCLIP_RATIO: float = float(os.getenv("OCR_DET_DB_UNCLIP_RATIO", "1.8"))
    OCR_CONFIDENCE_WARN_THRESHOLD: float = float(os.getenv("OCR_CONFIDENCE_WARN_THRESHOLD", "0.85"))

    # Image Quality Warning Thresholds
    IMAGE_QUALITY_BLUR_THRESHOLD: float = float(os.getenv("IMAGE_QUALITY_BLUR_THRESHOLD", "100"))
    IMAGE_QUALITY_CONTRAST_MIN: float = float(os.getenv("IMAGE_QUALITY_CONTRAST_MIN", "30"))
    IMAGE_QUALITY_SKEW_MAX: float = float(os.getenv("IMAGE_QUALITY_SKEW_MAX", "5"))
    IMAGE_QUALITY_GLARE_THRESHOLD: float = float(os.getenv("IMAGE_QUALITY_GLARE_THRESHOLD", "0.05"))
    IMAGE_QUALITY_PERSPECTIVE_MAX: float = float(os.getenv("IMAGE_QUALITY_PERSPECTIVE_MAX", "10"))

    # Image Quality Catastrophic Thresholds (trigger short-circuit)
    IMAGE_QUALITY_BLUR_CRITICAL: float = float(os.getenv("IMAGE_QUALITY_BLUR_CRITICAL", "30"))
    IMAGE_QUALITY_CONTRAST_CRITICAL: float = float(os.getenv("IMAGE_QUALITY_CONTRAST_CRITICAL", "10"))
    IMAGE_QUALITY_GLARE_CRITICAL: float = float(os.getenv("IMAGE_QUALITY_GLARE_CRITICAL", "0.20"))
    IMAGE_QUALITY_CROP_CRITICAL: float = float(os.getenv("IMAGE_QUALITY_CROP_CRITICAL", "0.2"))

    # Structure Quality
    STRUCTURE_QUALITY_MIN: float = float(os.getenv("STRUCTURE_QUALITY_MIN", "0.6"))

    # Table Parsing Thresholds
    TABLE_ROW_THRESHOLD_MIN: float = float(os.getenv("TABLE_ROW_THRESHOLD_MIN", "5"))
    TABLE_ROW_THRESHOLD_MAX: float = float(os.getenv("TABLE_ROW_THRESHOLD_MAX", "50"))
    TABLE_COL_THRESHOLD_MIN: float = float(os.getenv("TABLE_COL_THRESHOLD_MIN", "10"))
    TABLE_COL_THRESHOLD_MAX: float = float(os.getenv("TABLE_COL_THRESHOLD_MAX", "100"))

    # Validation
    VALIDATION_TOLERANCE: float = float(os.getenv("VALIDATION_TOLERANCE", "0.01"))

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")

    # Debug Data Storage
    OCR_DEBUG_DATA_ENABLED: bool = os.getenv("OCR_DEBUG_DATA_ENABLED", "true").lower() == "true"
    OCR_DEBUG_DATA_RETENTION_DAYS: int = int(os.getenv("OCR_DEBUG_DATA_RETENTION_DAYS", "30"))

    # Pipeline Toggle - enables the new modular pipeline architecture
    OCR_PIPELINE_ENABLED: bool = os.getenv("OCR_PIPELINE_ENABLED", "true").lower() == "true"

    # Individual step toggles - each pipeline step can be enabled/disabled independently
    OCR_QUALITY_ASSESSMENT_ENABLED: bool = os.getenv("OCR_QUALITY_ASSESSMENT_ENABLED", "true").lower() == "true"
    OCR_IMAGE_PREPROCESSING_ENABLED: bool = os.getenv("OCR_IMAGE_PREPROCESSING_ENABLED", "true").lower() == "true"
    OCR_LAYOUT_ANALYSIS_ENABLED: bool = os.getenv("OCR_LAYOUT_ANALYSIS_ENABLED", "true").lower() == "true"
    OCR_PPSTRUCTURE_ENABLED: bool = os.getenv("OCR_PPSTRUCTURE_ENABLED", "false").lower() == "true"
    OCR_TABLE_PARSING_ENABLED: bool = os.getenv("OCR_TABLE_PARSING_ENABLED", "true").lower() == "true"
    OCR_ANCHOR_EXTRACTION_ENABLED: bool = os.getenv("OCR_ANCHOR_EXTRACTION_ENABLED", "true").lower() == "true"
    OCR_VALIDATION_ENABLED: bool = os.getenv("OCR_VALIDATION_ENABLED", "true").lower() == "true"

    # Worker Info
    WORKER_NAME: str = "ocr-worker"
    WORKER_VERSION: str = "1.0.0"


settings = Settings()
