"""Integration tests for the full OCR pipeline."""
import numpy as np
import pytest
import cv2
from unittest.mock import MagicMock, patch

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline import (
    Pipeline,
    PipelineContext,
    StageResult,
    QualityStage,
    PreprocessingStage,
    OCRStage,
    PostProcessingStage,
)


class TestPipelineIntegration:
    """Integration tests for the full pipeline."""

    @pytest.fixture
    def pipeline_config(self):
        """Default pipeline configuration."""
        return {
            "pipeline_enabled": True,
            "quality_assessment_enabled": True,
            "preprocessing_enabled": True,
            "postprocessing_enabled": True,
            "layout_analysis_enabled": False,  # Disable for faster tests
            "anchor_extraction_enabled": False,
            "table_parsing_enabled": False,
            # Quality thresholds
            "blur_threshold": 100,
            "blur_critical": 30,
            "contrast_min": 30,
            "contrast_critical": 10,
            "glare_threshold": 0.05,
            "glare_critical": 0.20,
            "crop_critical": 0.2,
            "skew_max": 5,
            "perspective_max": 10,
            # Preprocessing
            "clahe_clip_limit": 2.0,
            "clahe_tile_size": 8,
            "denoising_enabled": False,
        }

    @pytest.fixture
    def mock_ocr_engine(self):
        """Mock PaddleOCR engine."""
        mock = MagicMock()
        mock.ocr.return_value = [
            [
                [[[10, 10], [100, 10], [100, 30], [10, 30]], ("Invoice #12345", 0.95)],
                [[[10, 40], [100, 40], [100, 60], [10, 60]], ("Date: 2024-01-15", 0.92)],
                [[[10, 70], [200, 70], [200, 90], [10, 90]], ("Total: $1,234.56", 0.98)],
            ]
        ]
        return mock

    @pytest.fixture
    def mock_layout_analyzer(self):
        """Mock layout analyzer."""
        mock = MagicMock()
        mock.analyze.return_value = MagicMock(regions=[], tables=[])
        return mock

    @pytest.fixture
    def mock_anchor_extractor(self):
        """Mock anchor extractor."""
        mock = MagicMock()
        mock.extract.return_value = {}
        return mock

    @pytest.fixture
    def mock_table_parser(self):
        """Mock table parser."""
        return MagicMock()

    @pytest.fixture
    def mock_structured_text_builder(self):
        """Mock structured text builder."""
        mock = MagicMock()
        mock.build.return_value = "Invoice #12345\nDate: 2024-01-15\nTotal: $1,234.56"
        return mock

    @pytest.fixture
    def good_quality_image(self):
        """Create a good quality test image."""
        img = np.full((500, 500, 3), 200, dtype=np.uint8)
        img[50:450, 50:450] = [240, 240, 240]
        for i in range(15):
            cv2.line(img, (80, 80 + i * 25), (420, 80 + i * 25), (40, 40, 40), 2)
        cv2.rectangle(img, (60, 60), (440, 440), (60, 60, 60), 3)
        return img

    @pytest.fixture
    def very_blurry_image(self):
        """Create a very blurry image that triggers short-circuit."""
        img = np.full((500, 500, 3), 200, dtype=np.uint8)
        img[50:450, 50:450] = [240, 240, 240]
        for i in range(15):
            cv2.line(img, (80, 80 + i * 25), (420, 80 + i * 25), (40, 40, 40), 2)
        # Apply heavy blur
        return cv2.GaussianBlur(img, (71, 71), 0)

    @pytest.fixture
    def low_contrast_image(self):
        """Create a low contrast image (correctable warning)."""
        img = np.full((500, 500, 3), 128, dtype=np.uint8)
        img[50:450, 50:450] = [140, 140, 140]
        for i in range(15):
            cv2.line(img, (80, 80 + i * 25), (420, 80 + i * 25), (120, 120, 120), 2)
        cv2.rectangle(img, (60, 60), (440, 440), (115, 115, 115), 3)
        return img

    def _create_pipeline(
        self,
        config,
        mock_ocr_engine,
        mock_layout_analyzer,
        mock_anchor_extractor,
        mock_table_parser,
        mock_structured_text_builder,
    ):
        """Create pipeline with all stages."""
        stages = [
            QualityStage(config),
            PreprocessingStage(config),
            OCRStage(mock_ocr_engine, config),
            PostProcessingStage(
                mock_layout_analyzer,
                mock_anchor_extractor,
                mock_table_parser,
                mock_structured_text_builder,
                config,
            ),
        ]
        return Pipeline(stages, config)

    def _create_context(self, image) -> PipelineContext:
        """Create pipeline context."""
        return PipelineContext(
            job_id="test-job-integration",
            image=image,
            image_bytes=b"",
        )

    def test_full_pipeline_good_quality_image(
        self,
        pipeline_config,
        mock_ocr_engine,
        mock_layout_analyzer,
        mock_anchor_extractor,
        mock_table_parser,
        mock_structured_text_builder,
        good_quality_image,
    ):
        """Test complete pipeline with good quality image."""
        pipeline = self._create_pipeline(
            pipeline_config,
            mock_ocr_engine,
            mock_layout_analyzer,
            mock_anchor_extractor,
            mock_table_parser,
            mock_structured_text_builder,
        )
        context = self._create_context(good_quality_image)

        result = pipeline.execute(context)

        # Should complete without short-circuit
        assert result.short_circuited is False
        assert result.quality_passed is True
        assert result.quality_metrics is not None
        assert "blur" in result.quality_metrics
        assert result.confidence > 0
        assert len(result.text_blocks) > 0

    def test_pipeline_short_circuits_on_catastrophic_blur(
        self,
        pipeline_config,
        mock_ocr_engine,
        mock_layout_analyzer,
        mock_anchor_extractor,
        mock_table_parser,
        mock_structured_text_builder,
        very_blurry_image,
    ):
        """Test pipeline short-circuits on catastrophic blur."""
        pipeline = self._create_pipeline(
            pipeline_config,
            mock_ocr_engine,
            mock_layout_analyzer,
            mock_anchor_extractor,
            mock_table_parser,
            mock_structured_text_builder,
        )
        context = self._create_context(very_blurry_image)

        result = pipeline.execute(context)

        # Should short-circuit
        assert result.short_circuited is True
        assert result.quality_passed is False
        assert "blur" in result.short_circuit_reason.lower()
        # OCR should not have been called
        mock_ocr_engine.ocr.assert_not_called()

    def test_pipeline_generates_warning_for_correctable_issues(
        self,
        pipeline_config,
        mock_ocr_engine,
        mock_layout_analyzer,
        mock_anchor_extractor,
        mock_table_parser,
        mock_structured_text_builder,
        low_contrast_image,
    ):
        """Test pipeline generates warnings for correctable issues."""
        pipeline = self._create_pipeline(
            pipeline_config,
            mock_ocr_engine,
            mock_layout_analyzer,
            mock_anchor_extractor,
            mock_table_parser,
            mock_structured_text_builder,
        )
        context = self._create_context(low_contrast_image)

        result = pipeline.execute(context)

        # Should continue (not short-circuit) but have warnings
        assert result.short_circuited is False
        # Should have contrast warning
        contrast_issues = [
            i for i in result.quality_issues if i["type"] == "contrast"
        ]
        assert len(contrast_issues) > 0
        assert contrast_issues[0]["correctable"] is True
        # CLAHE should have been applied
        assert "clahe" in result.preprocessing_applied

    def test_pipeline_preserves_metrics_on_short_circuit(
        self,
        pipeline_config,
        mock_ocr_engine,
        mock_layout_analyzer,
        mock_anchor_extractor,
        mock_table_parser,
        mock_structured_text_builder,
        very_blurry_image,
    ):
        """Test that metrics computed before short-circuit are preserved."""
        pipeline = self._create_pipeline(
            pipeline_config,
            mock_ocr_engine,
            mock_layout_analyzer,
            mock_anchor_extractor,
            mock_table_parser,
            mock_structured_text_builder,
        )
        context = self._create_context(very_blurry_image)

        result = pipeline.execute(context)

        # Metrics should be preserved
        assert result.quality_metrics is not None
        assert "blur" in result.quality_metrics
        # Issues should be recorded
        assert len(result.quality_issues) > 0

    def test_pipeline_stages_execute_in_order(
        self,
        pipeline_config,
        mock_ocr_engine,
        mock_layout_analyzer,
        mock_anchor_extractor,
        mock_table_parser,
        mock_structured_text_builder,
        good_quality_image,
    ):
        """Test that pipeline stages execute in correct order."""
        pipeline = self._create_pipeline(
            pipeline_config,
            mock_ocr_engine,
            mock_layout_analyzer,
            mock_anchor_extractor,
            mock_table_parser,
            mock_structured_text_builder,
        )
        context = self._create_context(good_quality_image)

        result = pipeline.execute(context)

        # All stages should have executed
        assert result.quality_metrics is not None  # Quality stage ran
        assert result.preprocessed_image is not None  # Preprocessing stage ran
        assert result.ocr_result is not None  # OCR stage ran
        assert result.structured_text is not None  # Post-processing stage ran
