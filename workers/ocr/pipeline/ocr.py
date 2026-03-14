"""OCR execution stage for the pipeline."""
from typing import Dict, Any, List
import tempfile
import os
import cv2
import numpy as np
import structlog

from .base import PipelineStage, PipelineContext, StageResult

logger = structlog.get_logger()


class OCRStage(PipelineStage):
    """
    OCR execution stage using PaddleOCR.

    Uses context.preprocessed_image if available, otherwise context.image.
    Stores results in context.ocr_result, context.text_blocks, context.confidence.
    """

    @property
    def name(self) -> str:
        return "ocr"

    def __init__(self, ocr_engine, config: Dict[str, Any]):
        """
        Initialize OCR stage.

        Args:
            ocr_engine: Initialized PaddleOCR instance
            config: Stage configuration
        """
        self.ocr_engine = ocr_engine
        self.config = config

    def is_enabled(self, config: Dict[str, Any]) -> bool:
        """OCR stage is always enabled when pipeline runs."""
        return True

    def execute(self, context: PipelineContext) -> StageResult:
        """Execute OCR on the image."""
        # Use preprocessed image if available, otherwise original
        image = context.preprocessed_image
        if image is None:
            image = context.image
            # Convert to grayscale if color
            if len(image.shape) == 3:
                image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        # PaddleOCR requires a file path, so write to temp file
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp_file:
            cv2.imwrite(tmp_file.name, image)
            tmp_path = tmp_file.name

        try:
            ocr_result = self.ocr_engine.ocr(tmp_path, cls=True)
        finally:
            os.unlink(tmp_path)

        # Extract text blocks from OCR result
        text_blocks = self._extract_text_blocks(ocr_result)

        # Calculate average confidence
        confidences = [b["confidence"] for b in text_blocks]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        # Store results in context
        context.ocr_result = ocr_result
        context.text_blocks = text_blocks
        context.confidence = avg_confidence

        logger.info(
            "ocr_complete",
            text_blocks=len(text_blocks),
            confidence=avg_confidence,
            job_id=context.job_id,
        )

        return StageResult.CONTINUE

    def _extract_text_blocks(self, ocr_result: list) -> List[Dict[str, Any]]:
        """
        Convert PaddleOCR result to list of text block dicts.

        Args:
            ocr_result: Raw PaddleOCR output

        Returns:
            List of text block dictionaries
        """
        text_blocks = []
        if not ocr_result or not ocr_result[0]:
            return text_blocks

        for line in ocr_result[0]:
            if line and len(line) >= 2:
                bbox = line[0]
                text = line[1][0]
                confidence = line[1][1]
                text_blocks.append({
                    "text": text,
                    "confidence": confidence,
                    "bounding_box": bbox,
                    "page_number": 1,
                    "region_type": None,
                })

        return text_blocks
