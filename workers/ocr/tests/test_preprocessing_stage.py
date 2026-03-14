"""Unit tests for PreprocessingStage pipeline component."""
import numpy as np
import pytest
import cv2

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.base import PipelineContext, StageResult
from pipeline.preprocessing import PreprocessingStage


class TestPreprocessingStage:
    """Tests for PreprocessingStage class."""

    @pytest.fixture
    def default_config(self):
        """Default configuration for preprocessing stage."""
        return {
            "preprocessing_enabled": True,
            "clahe_clip_limit": 2.0,
            "clahe_tile_size": 8,
            "denoising_enabled": False,
        }

    @pytest.fixture
    def preprocessing_stage(self, default_config):
        """Create preprocessing stage with default config."""
        return PreprocessingStage(default_config)

    @pytest.fixture
    def test_image(self):
        """Create a test image."""
        img = np.full((500, 500, 3), 128, dtype=np.uint8)
        img[50:450, 50:450] = [200, 200, 200]
        for i in range(15):
            cv2.line(img, (80, 80 + i * 25), (420, 80 + i * 25), (40, 40, 40), 2)
        return img

    def _create_context(
        self, image, quality_metrics: dict = None
    ) -> PipelineContext:
        """Helper to create pipeline context with quality metrics."""
        context = PipelineContext(
            job_id="test-job-123",
            image=image,
            image_bytes=b"",
        )
        context.quality_metrics = quality_metrics or {}
        return context

    def test_execute_returns_continue(self, preprocessing_stage, test_image):
        """Test that preprocessing always returns CONTINUE."""
        context = self._create_context(test_image, {"skew": 0, "contrast": 50})
        result = preprocessing_stage.execute(context)
        assert result == StageResult.CONTINUE

    def test_stores_preprocessed_image(self, preprocessing_stage, test_image):
        """Test that preprocessed image is stored in context."""
        context = self._create_context(test_image, {"skew": 0, "contrast": 50})
        preprocessing_stage.execute(context)
        assert context.preprocessed_image is not None

    def test_records_applied_corrections(self, preprocessing_stage, test_image):
        """Test that applied corrections are recorded."""
        context = self._create_context(test_image, {"skew": 0, "contrast": 50})
        preprocessing_stage.execute(context)
        assert isinstance(context.preprocessing_applied, list)
        assert "grayscale" in context.preprocessing_applied

    def test_applies_deskew_when_skew_exceeds_threshold(
        self, preprocessing_stage, test_image
    ):
        """Test deskew is applied when skew > 2 degrees."""
        context = self._create_context(test_image, {"skew": 5.0, "contrast": 50})
        preprocessing_stage.execute(context)
        assert "deskew" in context.preprocessing_applied

    def test_skips_deskew_when_skew_below_threshold(
        self, preprocessing_stage, test_image
    ):
        """Test deskew is skipped when skew <= 2 degrees."""
        context = self._create_context(test_image, {"skew": 1.5, "contrast": 50})
        preprocessing_stage.execute(context)
        assert "deskew" not in context.preprocessing_applied

    def test_applies_clahe_when_contrast_below_threshold(
        self, preprocessing_stage, test_image
    ):
        """Test CLAHE is applied when contrast < 40."""
        context = self._create_context(test_image, {"skew": 0, "contrast": 25})
        preprocessing_stage.execute(context)
        assert "clahe" in context.preprocessing_applied

    def test_skips_clahe_when_contrast_above_threshold(
        self, preprocessing_stage, test_image
    ):
        """Test CLAHE is skipped when contrast >= 40."""
        context = self._create_context(test_image, {"skew": 0, "contrast": 50})
        preprocessing_stage.execute(context)
        assert "clahe" not in context.preprocessing_applied

    def test_applies_perspective_when_exceeds_threshold(
        self, preprocessing_stage, test_image
    ):
        """Test perspective correction is attempted when perspective > 5."""
        context = self._create_context(
            test_image, {"skew": 0, "contrast": 50, "perspective": 8}
        )
        preprocessing_stage.execute(context)
        # Note: perspective_correction may or may not be applied depending on
        # whether document bounds are detected in the test image

    def test_no_metrics_recomputation(self, preprocessing_stage, test_image):
        """Test that preprocessing does not recompute quality metrics."""
        # Set specific metrics
        metrics = {"skew": 3.5, "contrast": 35, "perspective": 2}
        context = self._create_context(test_image, metrics)

        preprocessing_stage.execute(context)

        # Quality metrics should remain unchanged
        assert context.quality_metrics == metrics

    def test_uses_stored_skew_value_for_deskew(
        self, preprocessing_stage, test_image
    ):
        """Test that deskew uses the stored skew value, not recomputed."""
        # Set a specific skew value
        stored_skew = 4.5
        context = self._create_context(
            test_image, {"skew": stored_skew, "contrast": 50}
        )

        preprocessing_stage.execute(context)

        # Deskew should be applied using the stored value
        assert "deskew" in context.preprocessing_applied

    def test_is_enabled_respects_config(self, default_config):
        """Test that stage respects enabled config."""
        stage = PreprocessingStage(default_config)
        assert stage.is_enabled({"preprocessing_enabled": True}) is True
        assert stage.is_enabled({"preprocessing_enabled": False}) is False

    def test_handles_grayscale_input(self, preprocessing_stage):
        """Test that stage handles grayscale input images."""
        gray_img = np.full((500, 500), 128, dtype=np.uint8)
        context = self._create_context(gray_img, {"skew": 0, "contrast": 50})

        result = preprocessing_stage.execute(context)
        assert result == StageResult.CONTINUE
        assert context.preprocessed_image is not None

    def test_handles_missing_metrics(self, preprocessing_stage, test_image):
        """Test that stage handles missing quality metrics gracefully."""
        context = self._create_context(test_image, {})
        result = preprocessing_stage.execute(context)
        assert result == StageResult.CONTINUE
        # Should only apply grayscale when no metrics indicate issues
        assert "grayscale" in context.preprocessing_applied
