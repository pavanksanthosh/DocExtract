"""Image preprocessing for OCR."""
import cv2
import numpy as np
from dataclasses import dataclass
from typing import Optional


@dataclass
class PreprocessingMetadata:
    """Metadata about preprocessing steps applied."""
    grayscale_applied: bool = False
    clahe_applied: bool = False
    denoising_applied: bool = False
    deskew_applied: bool = False
    deskew_angle: float = 0.0


class ImagePreprocessor:
    """Preprocess images for OCR."""

    def __init__(
        self,
        clahe_clip_limit: float = 2.0,
        clahe_tile_size: int = 8,
        denoise_strength: int = 10
    ):
        """
        Initialize preprocessor with configurable parameters.

        Args:
            clahe_clip_limit: Contrast limit for CLAHE
            clahe_tile_size: Tile grid size for CLAHE
            denoise_strength: Strength of denoising filter
        """
        self.clahe_clip_limit = clahe_clip_limit
        self.clahe_tile_size = clahe_tile_size
        self.denoise_strength = denoise_strength

    def preprocess(self, image: np.ndarray) -> tuple[np.ndarray, PreprocessingMetadata]:
        """
        Apply preprocessing pipeline.

        Pipeline:
        1. Grayscale conversion
        2. CLAHE contrast enhancement
        3. Light denoising
        4. Deskew correction

        Args:
            image: Input image as numpy array

        Returns:
            Tuple of (preprocessed_image, metadata)
        """
        metadata = PreprocessingMetadata()

        processed = self._to_grayscale(image)
        metadata.grayscale_applied = True

        processed = self._apply_clahe(processed)
        metadata.clahe_applied = True

        processed = self._apply_denoising(processed)
        metadata.denoising_applied = True

        processed, angle = self._apply_deskew(processed)
        if abs(angle) > 0.5:
            metadata.deskew_applied = True
            metadata.deskew_angle = angle

        return processed, metadata

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        """Convert image to grayscale if needed."""
        if len(image.shape) == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return image.copy()

    def _apply_clahe(self, gray: np.ndarray) -> np.ndarray:
        """
        Apply CLAHE (Contrast Limited Adaptive Histogram Equalization).

        Args:
            gray: Grayscale image

        Returns:
            Contrast-enhanced image
        """
        clahe = cv2.createCLAHE(
            clipLimit=self.clahe_clip_limit,
            tileGridSize=(self.clahe_tile_size, self.clahe_tile_size)
        )
        return clahe.apply(gray)

    def _apply_denoising(self, gray: np.ndarray) -> np.ndarray:
        """
        Apply light denoising using fastNlMeansDenoising.

        Args:
            gray: Grayscale image

        Returns:
            Denoised image
        """
        return cv2.fastNlMeansDenoising(
            gray,
            None,
            h=self.denoise_strength,
            templateWindowSize=7,
            searchWindowSize=21
        )

    def _apply_deskew(self, gray: np.ndarray) -> tuple[np.ndarray, float]:
        """
        Detect and correct skew in the image.

        Args:
            gray: Grayscale image

        Returns:
            Tuple of (deskewed_image, skew_angle)
        """
        angle = self._detect_skew_angle(gray)

        if abs(angle) < 0.5:
            return gray, 0.0

        h, w = gray.shape
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)

        cos = np.abs(rotation_matrix[0, 0])
        sin = np.abs(rotation_matrix[0, 1])
        new_w = int((h * sin) + (w * cos))
        new_h = int((h * cos) + (w * sin))

        rotation_matrix[0, 2] += (new_w / 2) - center[0]
        rotation_matrix[1, 2] += (new_h / 2) - center[1]

        rotated = cv2.warpAffine(
            gray, rotation_matrix, (new_w, new_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE
        )

        return rotated, angle

    def _detect_skew_angle(self, gray: np.ndarray) -> float:
        """
        Detect skew angle using Hough transform.

        Args:
            gray: Grayscale image

        Returns:
            Detected skew angle in degrees
        """
        edges = cv2.Canny(gray, 50, 150, apertureSize=3)
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180,
            threshold=100,
            minLineLength=gray.shape[1] // 4,
            maxLineGap=10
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
