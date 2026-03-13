"""Unit tests for ImageQualityAssessor."""
import numpy as np
import pytest
import cv2

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from quality_assessor import ImageQualityAssessor, ImageQualityMetrics


class TestImageQualityAssessor:
    """Tests for ImageQualityAssessor class."""

    @pytest.fixture
    def assessor(self):
        """Create assessor with default thresholds."""
        return ImageQualityAssessor(
            blur_threshold=100,
            contrast_min=30,
            skew_max=5
        )

    @pytest.fixture
    def sharp_image(self):
        """Create a sharp test image with clear edges."""
        img = np.zeros((500, 500), dtype=np.uint8)
        img[100:400, 100:400] = 255
        cv2.rectangle(img, (150, 150), (350, 350), 128, 2)
        for i in range(10):
            cv2.line(img, (160, 160 + i * 20), (340, 160 + i * 20), 64, 1)
        return img

    @pytest.fixture
    def blurry_image(self, sharp_image):
        """Create a blurry test image."""
        return cv2.GaussianBlur(sharp_image, (31, 31), 0)

    @pytest.fixture
    def low_contrast_image(self):
        """Create a low contrast test image."""
        img = np.full((500, 500), 128, dtype=np.uint8)
        img[100:400, 100:400] = 130
        return img

    @pytest.fixture
    def skewed_image(self, sharp_image):
        """Create a skewed test image."""
        h, w = sharp_image.shape
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, 10, 1.0)
        return cv2.warpAffine(sharp_image, rotation_matrix, (w, h))

    @pytest.fixture
    def glare_image(self):
        """Create an image with glare/overexposure."""
        img = np.full((500, 500), 128, dtype=np.uint8)
        img[100:300, 100:300] = 255
        return img

    def test_assess_returns_metrics(self, assessor, sharp_image):
        """Test that assess returns ImageQualityMetrics."""
        metrics = assessor.assess(sharp_image)
        assert isinstance(metrics, ImageQualityMetrics)
        assert hasattr(metrics, 'blur_score')
        assert hasattr(metrics, 'skew_angle')
        assert hasattr(metrics, 'contrast_level')
        assert hasattr(metrics, 'glare_detected')
        assert hasattr(metrics, 'crop_complete')
        assert hasattr(metrics, 'perspective_distortion')
        assert hasattr(metrics, 'needs_review')

    def test_blur_detection_sharp_image(self, assessor, sharp_image):
        """Test blur detection with sharp image."""
        metrics = assessor.assess(sharp_image)
        assert metrics.blur_score > 100

    def test_blur_detection_blurry_image(self, assessor, blurry_image):
        """Test blur detection with blurry image."""
        metrics = assessor.assess(blurry_image)
        assert metrics.blur_score < 100

    def test_contrast_detection_good_contrast(self, assessor, sharp_image):
        """Test contrast detection with good contrast image."""
        metrics = assessor.assess(sharp_image)
        assert metrics.contrast_level > 30

    def test_contrast_detection_low_contrast(self, assessor, low_contrast_image):
        """Test contrast detection with low contrast image."""
        metrics = assessor.assess(low_contrast_image)
        assert metrics.contrast_level < 30

    def test_skew_detection_straight_image(self, assessor, sharp_image):
        """Test skew detection with straight image."""
        metrics = assessor.assess(sharp_image)
        assert abs(metrics.skew_angle) < 5

    def test_skew_detection_skewed_image(self, assessor, skewed_image):
        """Test skew detection with skewed image."""
        metrics = assessor.assess(skewed_image)
        assert abs(metrics.skew_angle) > 3

    def test_glare_detection_no_glare(self, assessor, sharp_image):
        """Test glare detection with normal image."""
        metrics = assessor.assess(sharp_image)
        assert not metrics.glare_detected

    def test_glare_detection_with_glare(self, assessor, glare_image):
        """Test glare detection with overexposed image."""
        metrics = assessor.assess(glare_image)
        assert metrics.glare_detected

    def test_is_acceptable_good_image(self, assessor, sharp_image):
        """Test is_acceptable returns True for good quality image."""
        metrics = assessor.assess(sharp_image)
        assert assessor.is_acceptable(metrics)

    def test_is_acceptable_blurry_image(self, assessor, blurry_image):
        """Test is_acceptable returns False for blurry image."""
        metrics = assessor.assess(blurry_image)
        assert not assessor.is_acceptable(metrics)

    def test_is_acceptable_low_contrast(self, assessor, low_contrast_image):
        """Test is_acceptable returns False for low contrast image."""
        metrics = assessor.assess(low_contrast_image)
        assert not assessor.is_acceptable(metrics)

    def test_needs_review_flag_set(self, assessor, blurry_image):
        """Test needs_review flag is set for poor quality images."""
        metrics = assessor.assess(blurry_image)
        assert metrics.needs_review

    def test_needs_review_flag_not_set(self, assessor, sharp_image):
        """Test needs_review flag is not set for good quality images."""
        metrics = assessor.assess(sharp_image)
        assert not metrics.needs_review

    def test_handles_color_image(self, assessor):
        """Test assessor handles BGR color images."""
        color_img = np.zeros((500, 500, 3), dtype=np.uint8)
        color_img[100:400, 100:400] = [255, 255, 255]
        metrics = assessor.assess(color_img)
        assert isinstance(metrics, ImageQualityMetrics)

    def test_custom_thresholds(self):
        """Test assessor respects custom thresholds."""
        strict_assessor = ImageQualityAssessor(
            blur_threshold=200,
            contrast_min=50,
            skew_max=2
        )
        img = np.zeros((500, 500), dtype=np.uint8)
        img[100:400, 100:400] = 255
        metrics = strict_assessor.assess(img)
        assert strict_assessor.blur_threshold == 200
        assert strict_assessor.contrast_min == 50
        assert strict_assessor.skew_max == 2
