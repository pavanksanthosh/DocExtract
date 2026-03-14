"""Base classes and interfaces for the OCR pipeline."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum
import structlog

logger = structlog.get_logger()


class StageResult(Enum):
    """Result of a pipeline stage execution."""
    CONTINUE = "continue"  # Proceed to next stage
    SHORT_CIRCUIT = "short_circuit"  # Stop pipeline, critical failure
    SKIP = "skip"  # Skip this stage (disabled)


@dataclass
class PipelineContext:
    """Shared context passed through all pipeline stages."""
    job_id: str
    image: Any  # numpy array
    image_bytes: bytes

    # Quality assessment results
    quality_metrics: Optional[Dict[str, float]] = None
    quality_issues: List[Dict[str, Any]] = field(default_factory=list)
    quality_passed: bool = True

    # Preprocessing results
    preprocessed_image: Any = None
    preprocessing_applied: List[str] = field(default_factory=list)

    # OCR results
    ocr_result: Any = None
    text_blocks: List[Any] = field(default_factory=list)
    confidence: float = 0.0

    # Post-processing results
    layout_result: Any = None
    table_results: List[Any] = field(default_factory=list)
    structured_text: str = ""
    anchors: Dict[str, Any] = field(default_factory=dict)

    # Flags
    short_circuited: bool = False
    short_circuit_reason: str = ""


class PipelineStage(ABC):
    """Base class for pipeline stages."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stage name for logging."""
        pass

    @abstractmethod
    def execute(self, context: PipelineContext) -> StageResult:
        """Execute this stage. Modifies context in place."""
        pass

    def is_enabled(self, config: Dict[str, Any]) -> bool:
        """Check if this stage is enabled in config."""
        return True


class Pipeline:
    """Orchestrates execution of pipeline stages."""

    def __init__(self, stages: List[PipelineStage], config: Dict[str, Any]):
        self.stages = stages
        self.config = config

    def execute(self, context: PipelineContext) -> PipelineContext:
        """Run all stages in order, respecting short-circuits."""
        for stage in self.stages:
            if not stage.is_enabled(self.config):
                logger.info(
                    "stage_skipped",
                    stage=stage.name,
                    job_id=context.job_id
                )
                continue

            logger.info(
                "stage_starting",
                stage=stage.name,
                job_id=context.job_id
            )

            result = stage.execute(context)

            if result == StageResult.SHORT_CIRCUIT:
                context.short_circuited = True
                logger.warning(
                    "pipeline_short_circuited",
                    stage=stage.name,
                    reason=context.short_circuit_reason,
                    job_id=context.job_id
                )
                break

            logger.info(
                "stage_completed",
                stage=stage.name,
                job_id=context.job_id
            )

        return context
