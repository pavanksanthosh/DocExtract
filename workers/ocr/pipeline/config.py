"""Pipeline configuration loaded from environment variables."""
import os
from dataclasses import dataclass


@dataclass
class PipelineConfig:
    """Configuration for the OCR pipeline."""

    # Pipeline feature toggles
    pipeline_enabled: bool
    quality_assessment_enabled: bool
    preprocessing_enabled: bool

    # Catastrophic thresholds (trigger short-circuit)
    blur_critical: float
    glare_critical: float
    crop_critical: float

    # Warning thresholds
    blur_threshold: float
    contrast_min: float
    contrast_critical: float
    glare_threshold: float
    skew_max: float
    perspective_max: float

    @classmethod
    def from_env(cls) -> "PipelineConfig":
        """Load configuration from environment variables."""
        return cls(
            # Pipeline feature toggles
            pipeline_enabled=os.getenv(
                "OCR_PIPELINE_ENABLED", "true"
            ).lower() == "true",
            quality_assessment_enabled=os.getenv(
                "OCR_QUALITY_ASSESSMENT_ENABLED", "true"
            ).lower() == "true",
            preprocessing_enabled=os.getenv(
                "OCR_IMAGE_PREPROCESSING_ENABLED", "true"
            ).lower() == "true",

            # Catastrophic thresholds (trigger short-circuit)
            blur_critical=float(os.getenv("IMAGE_QUALITY_BLUR_CRITICAL", "30")),
            glare_critical=float(os.getenv("IMAGE_QUALITY_GLARE_CRITICAL", "0.20")),
            crop_critical=float(os.getenv("IMAGE_QUALITY_CROP_CRITICAL", "0.2")),

            # Warning thresholds
            blur_threshold=float(os.getenv("IMAGE_QUALITY_BLUR_THRESHOLD", "100")),
            contrast_min=float(os.getenv("IMAGE_QUALITY_CONTRAST_MIN", "30")),
            contrast_critical=float(os.getenv("IMAGE_QUALITY_CONTRAST_CRITICAL", "10")),
            glare_threshold=float(os.getenv("IMAGE_QUALITY_GLARE_THRESHOLD", "0.05")),
            skew_max=float(os.getenv("IMAGE_QUALITY_SKEW_MAX", "5")),
            perspective_max=float(os.getenv("IMAGE_QUALITY_PERSPECTIVE_MAX", "10")),
        )

    def to_dict(self) -> dict:
        """Convert config to dictionary for stage consumption."""
        return {
            "pipeline_enabled": self.pipeline_enabled,
            "quality_assessment_enabled": self.quality_assessment_enabled,
            "preprocessing_enabled": self.preprocessing_enabled,
            "blur_critical": self.blur_critical,
            "glare_critical": self.glare_critical,
            "crop_critical": self.crop_critical,
            "blur_threshold": self.blur_threshold,
            "contrast_min": self.contrast_min,
            "contrast_critical": self.contrast_critical,
            "glare_threshold": self.glare_threshold,
            "skew_max": self.skew_max,
            "perspective_max": self.perspective_max,
        }
