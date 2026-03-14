"""Data models for OCR worker components.

This module re-exports all dataclasses from component modules for convenience.
"""
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any
import json
import numpy as np


class NumpyJSONEncoder(json.JSONEncoder):
    """JSON encoder that handles NumPy types."""

    def default(self, obj):
        if isinstance(obj, np.bool_):
            return bool(obj)
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)

# Re-export from quality_assessor
from quality_assessor import ImageQualityMetrics

# Re-export from layout_analyzer
from layout_analyzer import Region, TableStructure, TableCell as LayoutTableCell, LayoutResult

# Re-export from anchor_extractor
from anchor_extractor import TextBlock, AnchorMatch

# Re-export from table_parser
from table_parser import TableResult, TableRow, TableCell

# Re-export from structure_scorer
from structure_scorer import StructureQualityScore

# Re-export from validation_checker
from validation_checker import ValidationResult, ValidationCheck, LineItem

# Re-export from preprocessor
from preprocessor import PreprocessingMetadata


@dataclass
class EnhancedOCRResult:
    """Complete enhanced OCR result with all metadata."""
    job_id: str
    text: str  # Legacy flattened text for backward compatibility
    confidence: float

    # Structure-aware text output
    structured_text: Optional[str] = None

    # Enhanced metadata (optional)
    text_blocks: Optional[List[TextBlock]] = None
    tables: Optional[List[TableResult]] = None
    preprocessing: Optional[PreprocessingMetadata] = None
    image_quality: Optional[ImageQualityMetrics] = None
    structure_quality_score: Optional[StructureQualityScore] = None
    validation_results: Optional[ValidationResult] = None
    anchors: Optional[Dict[str, AnchorMatch]] = None
    layout: Optional[LayoutResult] = None
    perspective_corrected: bool = False
    needs_review: bool = False
    review_reasons: List[str] = field(default_factory=list)

    # Quality assessment fields (from pipeline)
    quality_metrics: Optional[Dict[str, float]] = None
    quality_issues: Optional[List[Dict[str, Any]]] = None
    quality_passed: bool = True

    def to_redis_dict(self) -> Dict[str, str]:
        """
        Convert to dictionary suitable for Redis stream.

        Returns:
            Dictionary with string values for Redis compatibility
        """
        result = {
            "job_id": self.job_id,
            "text": self.text,
            "confidence": str(self.confidence)
        }

        # Add structured text (preferred for downstream processing)
        if self.structured_text:
            result["structured_text"] = self.structured_text

        if self.text_blocks:
            result["text_blocks"] = json.dumps([
                {
                    "text": b.text,
                    "confidence": b.confidence,
                    "bounding_box": b.bounding_box,
                    "page_number": b.page_number,
                    "region_type": b.region_type
                }
                for b in self.text_blocks
            ])

        if self.tables:
            result["tables"] = json.dumps([
                {
                    "headers": t.headers,
                    "num_rows": t.num_rows,
                    "num_cols": t.num_cols,
                    "bounding_box": t.bounding_box,
                    "rows": [
                        {
                            "row_index": row.row_index,
                            "y_position": row.y_position,
                            "cells": [
                                {
                                    "row": cell.row,
                                    "col": cell.col,
                                    "text": cell.text,
                                    "bounding_box": cell.bounding_box,
                                    "confidence": cell.confidence
                                }
                                for cell in row.cells
                            ]
                        }
                        for row in t.rows
                    ]
                }
                for t in self.tables
            ])

        if self.preprocessing:
            result["preprocessing"] = json.dumps(asdict(self.preprocessing), cls=NumpyJSONEncoder)

        if self.image_quality:
            result["image_quality"] = json.dumps(asdict(self.image_quality), cls=NumpyJSONEncoder)

        if self.structure_quality_score:
            result["structure_quality_score"] = str(self.structure_quality_score.overall_score)

        if self.validation_results:
            result["validation_results"] = json.dumps({
                "passed": self.validation_results.passed,
                "checks": [
                    {
                        "name": c.name,
                        "passed": c.passed,
                        "expected": c.expected,
                        "actual": c.actual,
                        "message": c.message
                    }
                    for c in self.validation_results.checks
                ]
            })

        if self.anchors:
            result["anchors"] = json.dumps({
                field_name: {
                    "field_name": match.field_name,
                    "anchor_text": match.anchor_text,
                    "value_text": match.value_text,
                    "confidence": match.confidence
                }
                for field_name, match in self.anchors.items()
            })

        result["needs_review"] = str(self.needs_review).lower()

        if self.review_reasons:
            result["review_reasons"] = json.dumps(self.review_reasons)

        # Quality assessment fields
        if self.quality_metrics:
            result["quality_metrics"] = json.dumps(self.quality_metrics, cls=NumpyJSONEncoder)

        if self.quality_issues:
            result["quality_issues"] = json.dumps(self.quality_issues, cls=NumpyJSONEncoder)

        result["quality_passed"] = str(self.quality_passed).lower()

        return result


def should_flag_for_review(
    image_quality: Optional[ImageQualityMetrics],
    structure_score: Optional[StructureQualityScore],
    validation: Optional[ValidationResult],
    ocr_confidence: float
) -> tuple[bool, List[str]]:
    """
    Determine if job should be flagged for manual review.

    Args:
        image_quality: Image quality assessment results
        structure_score: Structure quality score
        validation: Validation check results
        ocr_confidence: Average OCR confidence

    Returns:
        Tuple of (needs_review, reasons)
    """
    reasons = []

    if image_quality and image_quality.needs_review:
        reasons.append("low_image_quality")

    if structure_score and structure_score.needs_review:
        reasons.append("low_structure_quality")

    if validation and not validation.passed:
        reasons.append("validation_failed")

    if structure_score and ocr_confidence > 0.9 and structure_score.overall_score < 0.7:
        reasons.append("confidence_structure_mismatch")

    return len(reasons) > 0, reasons
