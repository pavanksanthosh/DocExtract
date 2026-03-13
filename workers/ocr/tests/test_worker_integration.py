"""Integration tests for enhanced OCR worker."""
import pytest
import numpy as np
import cv2
import json

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import EnhancedOCRResult, should_flag_for_review
from quality_assessor import ImageQualityMetrics
from structure_scorer import StructureQualityScore
from validation_checker import ValidationResult, ValidationCheck
from anchor_extractor import TextBlock, AnchorMatch
from table_parser import TableResult, TableRow
from preprocessor import PreprocessingMetadata


class TestEnhancedOCRResult:
    """Tests for EnhancedOCRResult and Redis serialization."""

    @pytest.fixture
    def basic_result(self):
        """Create a basic OCR result."""
        return EnhancedOCRResult(
            job_id="test-job-123",
            text="Invoice #: INV-001\nTotal: $100.00",
            confidence=0.95
        )

    @pytest.fixture
    def full_result(self):
        """Create a full OCR result with all metadata."""
        text_blocks = [
            TextBlock(
                text="Invoice #:",
                confidence=0.95,
                bounding_box=[[0, 0], [100, 0], [100, 20], [0, 20]],
                page_number=1,
                region_type="header"
            ),
            TextBlock(
                text="INV-001",
                confidence=0.98,
                bounding_box=[[110, 0], [200, 0], [200, 20], [110, 20]],
                page_number=1,
                region_type="header"
            )
        ]

        anchors = {
            "invoice_number": AnchorMatch(
                field_name="invoice_number",
                anchor_text="Invoice #:",
                anchor_box=[[0, 0], [100, 0], [100, 20], [0, 20]],
                value_text="INV-001",
                value_box=[[110, 0], [200, 0], [200, 20], [110, 20]],
                confidence=0.95
            )
        }

        preprocessing = PreprocessingMetadata(
            grayscale_applied=True,
            clahe_applied=True,
            denoising_applied=True,
            deskew_applied=False,
            deskew_angle=0.0
        )

        image_quality = ImageQualityMetrics(
            blur_score=150.0,
            skew_angle=0.5,
            contrast_level=50.0,
            glare_detected=False,
            crop_complete=True,
            perspective_distortion=1.0,
            needs_review=False
        )

        structure_score = StructureQualityScore(
            overall_score=0.85,
            anchor_coverage=0.9,
            table_coherence=0.8,
            spatial_consistency=0.85,
            needs_review=False
        )

        validation_result = ValidationResult(
            passed=True,
            checks=[
                ValidationCheck(
                    name="total_calculation",
                    passed=True,
                    expected=100.0,
                    actual=100.0,
                    message="Calculated total matches grand total"
                )
            ]
        )

        return EnhancedOCRResult(
            job_id="test-job-456",
            text="Invoice #: INV-001\nTotal: $100.00",
            confidence=0.95,
            text_blocks=text_blocks,
            tables=[],
            preprocessing=preprocessing,
            image_quality=image_quality,
            structure_quality_score=structure_score,
            validation_results=validation_result,
            anchors=anchors,
            perspective_corrected=False,
            needs_review=False,
            review_reasons=[]
        )

    def test_basic_result_to_redis_dict(self, basic_result):
        """Test basic result serialization to Redis dict."""
        redis_dict = basic_result.to_redis_dict()

        assert "job_id" in redis_dict
        assert "text" in redis_dict
        assert "confidence" in redis_dict
        assert redis_dict["job_id"] == "test-job-123"
        assert redis_dict["confidence"] == "0.95"

    def test_backward_compatibility(self, basic_result):
        """Test that basic fields are always present for backward compatibility."""
        redis_dict = basic_result.to_redis_dict()

        required_fields = ["job_id", "text", "confidence"]
        for field in required_fields:
            assert field in redis_dict

    def test_full_result_to_redis_dict(self, full_result):
        """Test full result serialization includes all enhanced fields."""
        redis_dict = full_result.to_redis_dict()

        assert "text_blocks" in redis_dict
        assert "preprocessing" in redis_dict
        assert "image_quality" in redis_dict
        assert "structure_quality_score" in redis_dict
        assert "validation_results" in redis_dict
        assert "anchors" in redis_dict
        assert "needs_review" in redis_dict

    def test_text_blocks_serialization(self, full_result):
        """Test text blocks are properly serialized to JSON."""
        redis_dict = full_result.to_redis_dict()
        text_blocks = json.loads(redis_dict["text_blocks"])

        assert isinstance(text_blocks, list)
        assert len(text_blocks) == 2
        assert text_blocks[0]["text"] == "Invoice #:"
        assert "bounding_box" in text_blocks[0]

    def test_anchors_serialization(self, full_result):
        """Test anchors are properly serialized to JSON."""
        redis_dict = full_result.to_redis_dict()
        anchors = json.loads(redis_dict["anchors"])

        assert "invoice_number" in anchors
        assert anchors["invoice_number"]["value_text"] == "INV-001"

    def test_validation_results_serialization(self, full_result):
        """Test validation results are properly serialized."""
        redis_dict = full_result.to_redis_dict()
        validation = json.loads(redis_dict["validation_results"])

        assert validation["passed"] is True
        assert len(validation["checks"]) == 1
        assert validation["checks"][0]["name"] == "total_calculation"

    def test_needs_review_serialization(self, full_result):
        """Test needs_review is serialized as lowercase string."""
        redis_dict = full_result.to_redis_dict()
        assert redis_dict["needs_review"] == "false"

    def test_all_values_are_strings(self, full_result):
        """Test all Redis dict values are strings."""
        redis_dict = full_result.to_redis_dict()
        for key, value in redis_dict.items():
            assert isinstance(value, str), f"Value for {key} is not a string"


class TestShouldFlagForReview:
    """Tests for review flagging logic."""

    @pytest.fixture
    def good_quality(self):
        """Create good quality metrics."""
        return ImageQualityMetrics(
            blur_score=150.0, skew_angle=0.5, contrast_level=50.0,
            glare_detected=False, crop_complete=True,
            perspective_distortion=1.0, needs_review=False
        )

    @pytest.fixture
    def poor_quality(self):
        """Create poor quality metrics."""
        return ImageQualityMetrics(
            blur_score=50.0, skew_angle=10.0, contrast_level=20.0,
            glare_detected=True, crop_complete=False,
            perspective_distortion=15.0, needs_review=True
        )

    @pytest.fixture
    def good_structure(self):
        """Create good structure score."""
        return StructureQualityScore(
            overall_score=0.85, anchor_coverage=0.9,
            table_coherence=0.8, spatial_consistency=0.85,
            needs_review=False
        )

    @pytest.fixture
    def poor_structure(self):
        """Create poor structure score."""
        return StructureQualityScore(
            overall_score=0.4, anchor_coverage=0.3,
            table_coherence=0.5, spatial_consistency=0.4,
            needs_review=True
        )

    @pytest.fixture
    def passed_validation(self):
        """Create passed validation result."""
        return ValidationResult(passed=True, checks=[])

    @pytest.fixture
    def failed_validation(self):
        """Create failed validation result."""
        return ValidationResult(passed=False, checks=[
            ValidationCheck(
                name="total_calculation", passed=False,
                expected=100.0, actual=90.0,
                message="Mismatch"
            )
        ])

    def test_no_review_when_all_good(self, good_quality, good_structure, passed_validation):
        """Test no review needed when all metrics are good."""
        needs_review, reasons = should_flag_for_review(
            good_quality, good_structure, passed_validation, 0.95
        )
        assert not needs_review
        assert len(reasons) == 0

    def test_review_for_poor_quality(self, poor_quality, good_structure, passed_validation):
        """Test review flagged for poor image quality."""
        needs_review, reasons = should_flag_for_review(
            poor_quality, good_structure, passed_validation, 0.95
        )
        assert needs_review
        assert "low_image_quality" in reasons

    def test_review_for_poor_structure(self, good_quality, poor_structure, passed_validation):
        """Test review flagged for poor structure score."""
        needs_review, reasons = should_flag_for_review(
            good_quality, poor_structure, passed_validation, 0.95
        )
        assert needs_review
        assert "low_structure_quality" in reasons

    def test_review_for_failed_validation(self, good_quality, good_structure, failed_validation):
        """Test review flagged for failed validation."""
        needs_review, reasons = should_flag_for_review(
            good_quality, good_structure, failed_validation, 0.95
        )
        assert needs_review
        assert "validation_failed" in reasons

    def test_review_for_confidence_structure_mismatch(self, good_quality, passed_validation):
        """Test review flagged when high OCR confidence but low structure score."""
        low_structure = StructureQualityScore(
            overall_score=0.5, anchor_coverage=0.4,
            table_coherence=0.5, spatial_consistency=0.6,
            needs_review=False
        )
        needs_review, reasons = should_flag_for_review(
            good_quality, low_structure, passed_validation, 0.95
        )
        assert needs_review
        assert "confidence_structure_mismatch" in reasons

    def test_multiple_reasons(self, poor_quality, poor_structure, failed_validation):
        """Test multiple review reasons can be flagged."""
        needs_review, reasons = should_flag_for_review(
            poor_quality, poor_structure, failed_validation, 0.95
        )
        assert needs_review
        assert len(reasons) >= 3

    def test_handles_none_values(self):
        """Test graceful handling of None values."""
        needs_review, reasons = should_flag_for_review(None, None, None, 0.95)
        assert not needs_review
        assert len(reasons) == 0


class TestGracefulDegradation:
    """Tests for graceful degradation when components fail."""

    def test_result_with_no_text_blocks(self):
        """Test result can be created with no text blocks."""
        result = EnhancedOCRResult(
            job_id="test", text="", confidence=0.0,
            text_blocks=None
        )
        redis_dict = result.to_redis_dict()
        assert "text_blocks" not in redis_dict

    def test_result_with_no_tables(self):
        """Test result can be created with no tables."""
        result = EnhancedOCRResult(
            job_id="test", text="Some text", confidence=0.9,
            tables=None
        )
        redis_dict = result.to_redis_dict()
        assert "tables" not in redis_dict

    def test_result_with_no_anchors(self):
        """Test result can be created with no anchors."""
        result = EnhancedOCRResult(
            job_id="test", text="Some text", confidence=0.9,
            anchors=None
        )
        redis_dict = result.to_redis_dict()
        assert "anchors" not in redis_dict

    def test_result_with_empty_tables(self):
        """Test result with empty tables list."""
        result = EnhancedOCRResult(
            job_id="test", text="Some text", confidence=0.9,
            tables=[]
        )
        redis_dict = result.to_redis_dict()
        assert "tables" not in redis_dict or json.loads(redis_dict.get("tables", "[]")) == []
