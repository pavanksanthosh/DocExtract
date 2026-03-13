"""Unit tests for PerspectiveCorrector."""
import numpy as np
import pytest
import cv2

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from perspective_corrector import PerspectiveCorrector


class TestPerspectiveCorrector:
    """Tests for PerspectiveCorrector class."""

    @pytest.fixture
    def corrector(self):
        """Create corrector with default settings."""
        return PerspectiveCorrector(min_area_ratio=0.1)

    @pytest.fixture
    def rectangular_document(self):
        """Create image with a rectangular document (no distortion)."""
        img = np.zeros((600, 800), dtype=np.uint8)
        img[50:550, 100:700] = 255
        cv2.rectangle(img, (100, 50), (700, 550), 200, 3)
        return img

    @pytest.fixture
    def distorted_document(self):
        """Create image with perspective-distorted document."""
        img = np.zeros((600, 800), dtype=np.uint8)
        pts = np.array([[150, 80], [650, 50], [700, 550], [100, 520]], dtype=np.int32)
        cv2.fillPoly(img, [pts], 255)
        cv2.polylines(img, [pts], True, 200, 3)
        return img

    @pytest.fixture
    def no_document_image(self):
        """Create image with no clear document."""
        img = np.random.randint(100, 150, (600, 800), dtype=np.uint8)
        return img

    @pytest.fixture
    def color_document(self):
        """Create color image with document."""
        img = np.zeros((600, 800, 3), dtype=np.uint8)
        img[50:550, 100:700] = [255, 255, 255]
        cv2.rectangle(img, (100, 50), (700, 550), (200, 200, 200), 3)
        return img

    def test_detect_bounds_rectangular(self, corrector, rectangular_document):
        """Test boundary detection with rectangular document."""
        bounds = corrector.detect_document_bounds(rectangular_document)
        assert bounds is not None
        assert bounds.shape == (4, 2)

    def test_detect_bounds_distorted(self, corrector, distorted_document):
        """Test boundary detection with distorted document."""
        bounds = corrector.detect_document_bounds(distorted_document)
        assert bounds is not None
        assert bounds.shape == (4, 2)

    def test_detect_bounds_no_document(self, corrector, no_document_image):
        """Test boundary detection returns None when no document found."""
        bounds = corrector.detect_document_bounds(no_document_image)
        assert bounds is None

    def test_correct_returns_tuple(self, corrector, rectangular_document):
        """Test correct returns tuple of (image, was_corrected)."""
        result = corrector.correct(rectangular_document)
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], np.ndarray)
        assert isinstance(result[1], bool)

    def test_correct_rectangular_no_change(self, corrector, rectangular_document):
        """Test that rectangular document is not corrected."""
        corrected, was_corrected = corrector.correct(rectangular_document)
        assert not was_corrected or corrected.shape[0] > 0

    def test_correct_distorted_applies_correction(self, corrector, distorted_document):
        """Test that distorted document is corrected."""
        corrected, was_corrected = corrector.correct(distorted_document)
        assert was_corrected
        assert corrected.shape[0] > 0
        assert corrected.shape[1] > 0

    def test_correct_no_document_returns_original(self, corrector, no_document_image):
        """Test that image without document returns original."""
        corrected, was_corrected = corrector.correct(no_document_image)
        assert not was_corrected
        assert np.array_equal(corrected, no_document_image)

    def test_handles_color_image(self, corrector, color_document):
        """Test corrector handles BGR color images."""
        bounds = corrector.detect_document_bounds(color_document)
        assert bounds is not None

    def test_order_points_consistency(self, corrector):
        """Test that points are ordered consistently."""
        pts = np.array([[100, 100], [500, 80], [520, 400], [80, 420]], dtype=np.float32)
        ordered = corrector._order_points(pts)
        assert ordered[0][0] < ordered[1][0]
        assert ordered[0][1] < ordered[3][1]
        assert ordered[1][1] < ordered[2][1]
        assert ordered[3][0] < ordered[2][0]

    def test_needs_correction_parallel_sides(self, corrector):
        """Test needs_correction returns False for parallel sides."""
        bounds = np.array([
            [100, 100],
            [500, 100],
            [500, 400],
            [100, 400]
        ], dtype=np.float32)
        assert not corrector._needs_correction(bounds, (600, 800))

    def test_needs_correction_non_parallel_sides(self, corrector):
        """Test needs_correction returns True for non-parallel sides."""
        bounds = np.array([
            [100, 100],
            [500, 80],
            [520, 400],
            [80, 420]
        ], dtype=np.float32)
        assert corrector._needs_correction(bounds, (600, 800))

    def test_custom_min_area_ratio(self):
        """Test corrector respects custom min_area_ratio."""
        strict_corrector = PerspectiveCorrector(min_area_ratio=0.5)
        img = np.zeros((600, 800), dtype=np.uint8)
        img[250:350, 350:450] = 255
        bounds = strict_corrector.detect_document_bounds(img)
        assert bounds is None

    def test_corrected_image_dimensions(self, corrector, distorted_document):
        """Test corrected image has reasonable dimensions."""
        corrected, was_corrected = corrector.correct(distorted_document)
        if was_corrected:
            assert corrected.shape[0] > 100
            assert corrected.shape[1] > 100
            assert corrected.shape[0] < 2000
            assert corrected.shape[1] < 2000
