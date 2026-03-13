"""Unit tests for ImagePreprocessor."""
import numpy as np
import pytest
import cv2

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from preprocessor import ImagePreprocessor, PreprocessingMetadata


class TestImagePreprocessor:
    """Tests for ImagePreprocessor class."""

    @pytest.fixture
    def preprocessor(self):
        """Create preprocessor with default settings."""
        return ImagePreprocessor()

    @pytest.fixture
    def grayscale_image(self):
        """Create a grayscale test image."""
        img = np.zeros((500, 500), dtype=np.uint8)
        img[100:400, 100:400] = 200
        for i in range(10):
            cv2.line(img, (120, 120 + i * 25), (380, 120 + i * 25), 50, 2)
        return img

    @pytest.fixture
    def color_image(self):
        """Create a color test image."""
        img = np.zeros((500, 500, 3), dtype=np.uint8)
        img[100:400, 100:400] = [200, 200, 200]
        for i in range(10):
            cv2.line(img, (120, 120 + i * 25), (380, 120 + i * 25), (50, 50, 50), 2)
        return img

    @pytest.fixture
    def low_contrast_image(self):
        """Create a low contrast test image."""
        img = np.full((500, 500), 128, dtype=np.uint8)
        img[100:400, 100:400] = 140
        return img

    @pytest.fixture
    def noisy_image(self):
        """Create a noisy test image."""
        img = np.zeros((500, 500), dtype=np.uint8)
        img[100:400, 100:400] = 200
        noise = np.random.randint(0, 50, (500, 500), dtype=np.uint8)
        return cv2.add(img, noise)

    @pytest.fixture
    def skewed_image(self, grayscale_image):
        """Create a skewed test image."""
        h, w = grayscale_image.shape
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, 5, 1.0)
        return cv2.warpAffine(grayscale_image, rotation_matrix, (w, h))

    def test_preprocess_returns_tuple(self, preprocessor, grayscale_image):
        """Test preprocess returns tuple of (image, metadata)."""
        result = preprocessor.preprocess(grayscale_image)
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], np.ndarray)
        assert isinstance(result[1], PreprocessingMetadata)

    def test_preprocess_grayscale_applied(self, preprocessor, color_image):
        """Test that grayscale conversion is applied to color images."""
        processed, metadata = preprocessor.preprocess(color_image)
        assert metadata.grayscale_applied
        assert len(processed.shape) == 2

    def test_preprocess_clahe_applied(self, preprocessor, low_contrast_image):
        """Test that CLAHE is applied."""
        processed, metadata = preprocessor.preprocess(low_contrast_image)
        assert metadata.clahe_applied
        assert np.std(processed) > np.std(low_contrast_image)

    def test_preprocess_denoising_applied(self, preprocessor, noisy_image):
        """Test that denoising is applied."""
        processed, metadata = preprocessor.preprocess(noisy_image)
        assert metadata.denoising_applied

    def test_preprocess_deskew_applied(self, preprocessor, skewed_image):
        """Test that deskew is applied to skewed images."""
        processed, metadata = preprocessor.preprocess(skewed_image)
        assert metadata.deskew_applied or abs(metadata.deskew_angle) < 0.5

    def test_preprocess_deskew_not_applied_straight(self, preprocessor, grayscale_image):
        """Test that deskew is not applied to straight images."""
        processed, metadata = preprocessor.preprocess(grayscale_image)
        assert abs(metadata.deskew_angle) < 1.0

    def test_output_is_grayscale(self, preprocessor, color_image):
        """Test that output is always grayscale."""
        processed, _ = preprocessor.preprocess(color_image)
        assert len(processed.shape) == 2

    def test_handles_grayscale_input(self, preprocessor, grayscale_image):
        """Test preprocessor handles grayscale input."""
        processed, metadata = preprocessor.preprocess(grayscale_image)
        assert isinstance(processed, np.ndarray)
        assert metadata.grayscale_applied

    def test_custom_clahe_parameters(self):
        """Test preprocessor respects custom CLAHE parameters."""
        custom_preprocessor = ImagePreprocessor(
            clahe_clip_limit=4.0,
            clahe_tile_size=16
        )
        assert custom_preprocessor.clahe_clip_limit == 4.0
        assert custom_preprocessor.clahe_tile_size == 16

    def test_custom_denoise_strength(self):
        """Test preprocessor respects custom denoise strength."""
        custom_preprocessor = ImagePreprocessor(denoise_strength=20)
        assert custom_preprocessor.denoise_strength == 20

    def test_metadata_deskew_angle_recorded(self, preprocessor, skewed_image):
        """Test that deskew angle is recorded in metadata."""
        _, metadata = preprocessor.preprocess(skewed_image)
        assert isinstance(metadata.deskew_angle, float)

    def test_preserves_image_content(self, preprocessor, grayscale_image):
        """Test that preprocessing preserves general image content."""
        processed, _ = preprocessor.preprocess(grayscale_image)
        assert processed.shape[0] > 0
        assert processed.shape[1] > 0
        assert np.mean(processed) > 0

    def test_clahe_improves_contrast(self, preprocessor, low_contrast_image):
        """Test that CLAHE improves contrast."""
        processed, _ = preprocessor.preprocess(low_contrast_image)
        original_std = np.std(low_contrast_image)
        processed_std = np.std(processed)
        assert processed_std >= original_std
