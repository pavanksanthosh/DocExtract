"""OCR Pipeline module for modular, configurable image processing."""
from .base import StageResult, PipelineContext, PipelineStage, Pipeline
from .config import PipelineConfig
from .quality import QualityCheck, QualityStage
from .preprocessing import PreprocessingStage
from .ocr import OCRStage
from .postprocessing import PostProcessingStage

__all__ = [
    "StageResult",
    "PipelineContext",
    "PipelineStage",
    "Pipeline",
    "PipelineConfig",
    "QualityCheck",
    "QualityStage",
    "PreprocessingStage",
    "OCRStage",
    "PostProcessingStage",
]
