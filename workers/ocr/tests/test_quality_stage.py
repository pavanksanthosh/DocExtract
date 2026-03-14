"""Unit tests for QualityStage pipeline component."""
import numpy as np
import pytest
import cv2

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.base import PipelineContext, StageResult
from pipeline.quality import QualityStage, QualityCheck


class TestQualityStage:
    """Tests for QualityStage class."""

    @pytest.fixture
    def default_config(self):
        """Default configuration for quality stage."""
        return {
            "quality_assessment_enabled": True,
            "blur_threshold": 100,
            "blur_critical": 30,
            "contrast_min": 30,
            "contrast_critical": 10,
            "glare_threshold": 0.05,
            "glare_critical": 0.20,
            "crop_critical": 0.2,
            "skew_max": 5,
            "perspective_max": 10,
        }

    @pytest.fixture
    def quality_stage(self, default_config):
        """Create quality stage with default config."""
        return QualityStage(default_config)

    @pytest.fixture
    def sharp_image(self):
        """Create a sharp test image with good quality (no glare)."""
        # Use mid-gray background to avoid glare detection
        img = np.full((500, 500), 128, dtype=np.uint8)
        # Add document-like content with good contrast but no bright spots
        img[50:450, 50:450] = 200  # Light gray document area
        # Add text-like lines for sharpness detection
        for i in range(15):
            cv2.line(img, (80, 80 + i * 25), (420, 80 + i * 25), 40, 2)
        cv2.rectangle(img, (60, 60), (440, 440), 60, 3)
        return img

    @pytest.fixture
    def very_blurry_image(self):
        """Create a very blurry image that should trigger short-circuit."""
        # Start with a sharp image
        img = np.full((500, 500), 128, dtype=np.uint8)
        img[50:450, 50:450] = 200
        for i in range(15):
            cv2.line(img, (80, 80 + i * 25), (420, 80 + i * 25), 40, 2)
        # Apply heavy blur
        return cv2.GaussianBlur(img, (71, 71), 0)

    @pytest.fixture
    def glare_image(self):
        """Create an image with excessive glare (>20% bright pixels at 251+)."""
        img = np.full((500, 500), 128, dtype=np.uint8)
        # Make 30% of image very bright (above 250 threshold)
        img[0:300, 0:250] = 252
        return img

    @pytest.fixture
    def low_contrast_image(self):
        """Create a low contrast image (correctable) but with good blur/crop."""
        # Create image with low contrast but enough texture for blur detection
        img = np.full((500, 500), 128, dtype=np.uint8)
        # Add subtle variations for low contrast
        img[50:450, 50:450] = 140
        # Add some texture to avoid blur short-circuit
        for i in range(20):
            cv2.line(img, (80, 60 + i * 20), (420, 60 + i * 20), 120, 2)
        cv2.rectangle(img, (60, 50), (440, 450), 115, 3)
        return img

    @pytest.fixture
    def skewed_image(self):
        """Create a skewed image (correctable) with good blur/contrast/crop."""
        # Create a document-like image with plenty of margin so rotation
        # doesn't push content to edges
        img = np.full((500, 500), 200, dtype=np.uint8)  # Light background
        img[80:420, 80:420] = 240  # Document area with large margins
        # Add text-like content for sharpness
        for i in range(12):
            cv2.line(img, (110, 100 + i * 25), (390, 100 + i * 25), 60, 2)
        cv2.rectangle(img, (90, 85), (410, 415), 80, 3)
        # Apply moderate rotation - small enough to keep content away from edges
        h, w = img.shape
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, 8, 1.0)
        rotated = cv2.warpAffine(img, rotation_matrix, (w, h), borderValue=200)
        return rotated

    def _create_context(self, image) -> PipelineContext:
        """Helper to create pipeline context."""
        return PipelineContext(
            job_id="test-job-123",
            image=image,
            image_bytes=b"",
        )

    def test_execute_returns_continue_for_good_image(self, quality_stage, sharp_image):
        """Test that good quality image continues processing."""
        context = self._create_context(sharp_image)
        result = quality_stage.execute(context)
        assert result == StageResult.CONTINUE
        assert context.quality_passed is True

    def test_execute_stores_all_metrics(self, quality_stage, sharp_image):
        """Test that all metrics are stored in context."""
        context = self._create_context(sharp_image)
        quality_stage.execute(context)
        
        assert context.quality_metrics is not None
        assert "blur" in context.quality_metrics
        assert "contrast" in context.quality_metrics
        assert "glare" in context.quality_metrics
        assert "crop" in context.quality_metrics
        assert "skew" in context.quality_metrics
        assert "perspective" in context.quality_metrics

    def test_short_circuit_on_catastrophic_blur(self, quality_stage, very_blurry_image):
        """Test short-circuit when blur is below critical threshold."""
        context = self._create_context(very_blurry_image)
        result = quality_stage.execute(context)
        
        assert result == StageResult.SHORT_CIRCUIT
        assert context.quality_passed is False
        assert "blur" in context.short_circuit_reason.lower()

    def test_short_circuit_on_catastrophic_glare(self, quality_stage, glare_image):
        """Test short-circuit when glare exceeds critical threshold."""
        context = self._create_context(glare_image)
        result = quality_stage.execute(context)
        
        assert result == StageResult.SHORT_CIRCUIT
        assert context.quality_passed is False
        assert "glare" in context.short_circuit_reason.lower()

    def test_no_short_circuit_for_correctable_contrast(self, quality_stage, low_contrast_image):
        """Test that low contrast (correctable) does not short-circuit."""
        context = self._create_context(low_contrast_image)
        result = quality_stage.execute(context)
        
        assert result == StageResult.CONTINUE
        # Should have warning but not short-circuit
        contrast_issues = [i for i in context.quality_issues if i["type"] == "contrast"]
        assert len(contrast_issues) > 0
        assert contrast_issues[0]["correctable"] is True

    def test_no_short_circuit_for_correctable_skew(self, quality_stage, skewed_image):
        """Test that skew (correctable) does not short-circuit."""
        context = self._create_context(skewed_image)
        result = quality_stage.execute(context)
        
        assert result == StageResult.CONTINUE
        skew_issues = [i for i in context.quality_issues if i["type"] == "skew"]
        if skew_issues:
            assert skew_issues[0]["correctable"] is True

    def test_metrics_retained_on_short_circuit(self, quality_stage, very_blurry_image):
        """Test that metrics computed before short-circuit are retained."""
        context = self._create_context(very_blurry_image)
        quality_stage.execute(context)
        
        # Blur is first check, so at minimum blur should be stored
        assert context.quality_metrics is not None
        assert "blur" in context.quality_metrics

    def test_issues_include_severity_and_message(self, quality_stage, very_blurry_image):
        """Test that issues include required fields."""
        context = self._create_context(very_blurry_image)
        quality_stage.execute(context)
        
        assert len(context.quality_issues) > 0
        issue = context.quality_issues[0]
        assert "type" in issue
        assert "severity" in issue
        assert "value" in issue
        assert "threshold" in issue
        assert "message" in issue

    def test_is_enabled_respects_config(self, default_config):
        """Test that stage respects enabled config."""
        stage = QualityStage(default_config)
        assert stage.is_enabled({"quality_assessment_enabled": True}) is True
        assert stage.is_enabled({"quality_assessment_enabled": False}) is False

    def test_checks_ordered_by_cost(self, quality_stage):
        """Test that checks are ordered correctly."""
        check_names = [c.name for c in quality_stage.checks]
        expected_order = ["blur", "contrast", "glare", "crop", "skew", "perspective"]
        assert check_names == expected_order

    def test_handles_color_image(self, quality_stage):
        """Test that stage handles BGR color images."""
        color_img = np.zeros((500, 500, 3), dtype=np.uint8)
        color_img[100:400, 100:400] = [255, 255, 255]
        context = self._create_context(color_img)
        
        result = quality_stage.execute(context)
        assert result in [StageResult.CONTINUE, StageResult.SHORT_CIRCUIT]
        assert context.quality_metrics is not None
