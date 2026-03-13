"""Image quality assessment for OCR preprocessing."""
import cv2
import numpy as np
from dataclasses import dataclass
from typing import Tuple

from config import settings


@dataclass
class ImageQualityMetrics:
    """Image quality assessment results."""
    blur_score: float
    skew_angle: float
    contrast_level: float
    glare_detected: bool
    crop_complete: bool
    perspective_distortion: float
    needs_review: bool = False


class ImageQualityAssessor:
    """Assess image quality before OCR processing."""

    def __init__(
        self,
        blur_threshold: float = None,
        contrast_min: float = None,
        skew_max: float = None
    ):
        """Initialize with configurable thresholds."""
        self.blur_threshold = blur_threshold or settings.IMAGE_QUALITY_BLUR_THRESHOLD
        self.contrast_min = contrast_min or settings.IMAGE_QUALITY_CONTRAST_MIN
        self.skew_max = skew_max or settings.IMAGE_QUALITY_SKEW_MAX

    def assess(self, image: np.ndarray) -> ImageQualityMetrics:
        """
        Compute quality metrics for an image.

        Args:
            image: Input image as numpy array (BGR or grayscale)

        Returns:
            ImageQualityMetrics with all computed metrics
        """
        gray = self._to_grayscale(image)

        blur_score = self._compute_blur_score(gray)
        skew_angle = self._compute_skew_angle(gray)
        contrast_level = self._compute_contrast_level(gray)
        glare_detected = self._detect_glare(gray)
        crop_complete = self._check_crop_completeness(gray)
        perspective_distortion = self._estimate_perspective_distortion(gray)

        metrics = ImageQualityMetrics(
            blur_score=blur_score,
            skew_angle=skew_angle,
            contrast_level=contrast_level,
            glare_detected=glare_detected,
            crop_complete=crop_complete,
            perspective_distortion=perspective_distortion
        )

        metrics.needs_review = bool(not self.is_acceptable(metrics))
        return metrics

    def is_acceptable(self, metrics: ImageQualityMetrics) -> bool:
        """
        Check if image quality meets configured thresholds.

        Args:
            metrics: Computed quality metrics

        Returns:
            True if image quality is acceptable for OCR
        """
        if metrics.blur_score < self.blur_threshold:
            return False
        if metrics.contrast_level < self.contrast_min:
            return False
        if abs(metrics.skew_angle) > self.skew_max:
            return False
        if metrics.glare_detected:
            return False
        if not metrics.crop_complete:
            return False
        return True

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        """Convert image to grayscale if needed."""
        if len(image.shape) == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return image

    def _compute_blur_score(self, gray: np.ndarray) -> float:
        """
        Compute blur score using Laplacian variance.
        Higher values indicate sharper images.
        """
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        return float(laplacian.var())

    def _compute_skew_angle(self, gray: np.ndarray) -> float:
        """
        Detect skew angle using Hough transform on edges.
        Returns angle in degrees.
        """
        edges = cv2.Canny(gray, 50, 150, apertureSize=3)
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180, threshold=100,
            minLineLength=100, maxLineGap=10
        )

        if lines is None or len(lines) == 0:
            return 0.0

        angles = []
        for line in lines:
            x1, y1, x2, y2 = line[0]
            if x2 - x1 != 0:
                angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
                if abs(angle) < 45:
                    angles.append(angle)

        if not angles:
            return 0.0

        return float(np.median(angles))

    def _compute_contrast_level(self, gray: np.ndarray) -> float:
        """
        Compute contrast level using standard deviation of pixel intensities.
        Higher values indicate better contrast.
        """
        return float(np.std(gray))

    def _detect_glare(self, gray: np.ndarray) -> bool:
        """
        Detect glare/overexposure by checking for large bright regions.
        """
        _, bright_mask = cv2.threshold(gray, 250, 255, cv2.THRESH_BINARY)
        bright_ratio = np.sum(bright_mask > 0) / gray.size
        return bool(bright_ratio > 0.05)

    def _check_crop_completeness(self, gray: np.ndarray) -> bool:
        """
        Check if document appears fully captured by analyzing edge content.
        """
        h, w = gray.shape
        border_size = min(h, w) // 20

        top_edge = gray[:border_size, :]
        bottom_edge = gray[-border_size:, :]
        left_edge = gray[:, :border_size]
        right_edge = gray[:, -border_size:]

        edges = [top_edge, bottom_edge, left_edge, right_edge]
        low_content_edges = 0

        for edge in edges:
            if np.std(edge) < 20:
                low_content_edges += 1

        return bool(low_content_edges >= 2)

    def _estimate_perspective_distortion(self, gray: np.ndarray) -> float:
        """
        Estimate perspective distortion by detecting document edges.
        Returns estimated distortion angle in degrees.
        """
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        if not contours:
            return 0.0

        largest_contour = max(contours, key=cv2.contourArea)
        epsilon = 0.02 * cv2.arcLength(largest_contour, True)
        approx = cv2.approxPolyDP(largest_contour, epsilon, True)

        if len(approx) != 4:
            return 0.0

        points = approx.reshape(4, 2)
        angles = []

        for i in range(4):
            p1 = points[i]
            p2 = points[(i + 1) % 4]
            angle = np.degrees(np.arctan2(p2[1] - p1[1], p2[0] - p1[0]))
            angles.append(angle)

        horizontal_angles = [a for a in angles if abs(a) < 45 or abs(a) > 135]
        if horizontal_angles:
            return float(abs(np.mean([a if abs(a) < 45 else a - 180 if a > 0 else a + 180 for a in horizontal_angles])))

        return 0.0
