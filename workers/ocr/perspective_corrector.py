"""Perspective correction for camera-captured document images."""
import cv2
import numpy as np
from typing import Optional, Tuple


class PerspectiveCorrector:
    """Correct perspective distortion in document images."""

    def __init__(self, min_area_ratio: float = 0.1):
        """
        Initialize perspective corrector.

        Args:
            min_area_ratio: Minimum ratio of detected contour area to image area
        """
        self.min_area_ratio = min_area_ratio

    def detect_document_bounds(self, image: np.ndarray) -> Optional[np.ndarray]:
        """
        Detect document boundaries using edge detection and contour analysis.

        Args:
            image: Input image as numpy array (BGR or grayscale)

        Returns:
            Four corner points as numpy array if document detected, None otherwise
        """
        gray = self._to_grayscale(image)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)
        kernel = np.ones((3, 3), np.uint8)
        edges = cv2.dilate(edges, kernel, iterations=1)

        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        if not contours:
            return None

        image_area = gray.shape[0] * gray.shape[1]
        min_area = image_area * self.min_area_ratio

        valid_contours = [c for c in contours if cv2.contourArea(c) > min_area]

        if not valid_contours:
            return None

        largest_contour = max(valid_contours, key=cv2.contourArea)
        epsilon = 0.02 * cv2.arcLength(largest_contour, True)
        approx = cv2.approxPolyDP(largest_contour, epsilon, True)

        if len(approx) == 4:
            return self._order_points(approx.reshape(4, 2))

        rect = cv2.minAreaRect(largest_contour)
        box = cv2.boxPoints(rect)
        return self._order_points(box)

    def correct(self, image: np.ndarray) -> Tuple[np.ndarray, bool]:
        """
        Apply perspective correction if needed.

        Args:
            image: Input image as numpy array

        Returns:
            Tuple of (corrected_image, was_corrected)
        """
        bounds = self.detect_document_bounds(image)

        if bounds is None:
            return image, False

        if not self._needs_correction(bounds, image.shape):
            return image, False

        corrected = self._apply_perspective_transform(image, bounds)
        return corrected, True

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        """Convert image to grayscale if needed."""
        if len(image.shape) == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return image

    def _order_points(self, pts: np.ndarray) -> np.ndarray:
        """
        Order points in consistent order: top-left, top-right, bottom-right, bottom-left.

        Args:
            pts: Array of 4 points

        Returns:
            Ordered points array
        """
        rect = np.zeros((4, 2), dtype=np.float32)

        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]
        rect[2] = pts[np.argmax(s)]

        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]
        rect[3] = pts[np.argmax(diff)]

        return rect

    def _needs_correction(self, bounds: np.ndarray, image_shape: tuple) -> bool:
        """
        Determine if perspective correction is needed based on detected bounds.

        Args:
            bounds: Detected document corners
            image_shape: Shape of the input image

        Returns:
            True if correction is needed
        """
        tl, tr, br, bl = bounds

        top_width = np.linalg.norm(tr - tl)
        bottom_width = np.linalg.norm(br - bl)
        left_height = np.linalg.norm(bl - tl)
        right_height = np.linalg.norm(br - tr)

        width_ratio = min(top_width, bottom_width) / max(top_width, bottom_width)
        height_ratio = min(left_height, right_height) / max(left_height, right_height)

        if width_ratio < 0.95 or height_ratio < 0.95:
            return True

        top_angle = np.degrees(np.arctan2(tr[1] - tl[1], tr[0] - tl[0]))
        if abs(top_angle) > 2:
            return True

        return False

    def _apply_perspective_transform(self, image: np.ndarray, bounds: np.ndarray) -> np.ndarray:
        """
        Apply four-point perspective transform.

        Args:
            image: Input image
            bounds: Ordered corner points

        Returns:
            Perspective-corrected image
        """
        tl, tr, br, bl = bounds

        width_top = np.linalg.norm(tr - tl)
        width_bottom = np.linalg.norm(br - bl)
        max_width = int(max(width_top, width_bottom))

        height_left = np.linalg.norm(bl - tl)
        height_right = np.linalg.norm(br - tr)
        max_height = int(max(height_left, height_right))

        dst = np.array([
            [0, 0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1]
        ], dtype=np.float32)

        matrix = cv2.getPerspectiveTransform(bounds.astype(np.float32), dst)
        corrected = cv2.warpPerspective(image, matrix, (max_width, max_height))

        return corrected
