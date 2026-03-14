"""Preprocessing stage for the OCR pipeline."""
from typing import Dict, Any, List
import cv2
import numpy as np
import structlog

from .base import PipelineStage, PipelineContext, StageResult

logger = structlog.get_logger()


class PreprocessingStage(PipelineStage):
    """
    Image preprocessing with conditional operations.

    IMPORTANT: This stage does NOT recompute any quality metrics.
    It reads metrics from context.quality_metrics (computed in Quality Stage)
    and applies corrections based on those stored values.

    This ensures:
    - No duplicate computation
    - Consistent decision-making (same metrics used for assessment and correction)
    - Faster processing
    """

    @property
    def name(self) -> str:
        return "preprocessing"

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.clahe_clip_limit = config.get("clahe_clip_limit", 2.0)
        self.clahe_tile_size = config.get("clahe_tile_size", 8)

    def is_enabled(self, config: Dict[str, Any]) -> bool:
        """Check if preprocessing is enabled."""
        return config.get("preprocessing_enabled", True)

    def execute(self, context: PipelineContext) -> StageResult:
        """Apply conditional preprocessing based on quality metrics."""
        image = context.image
        applied: List[str] = []

        # Read metrics computed in Quality Assessment stage
        # These are already stored in context - no recomputation needed
        metrics = context.quality_metrics or {}

        # Convert to grayscale if needed (always do this for preprocessing)
        if len(image.shape) == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            applied.append("grayscale")

        # Perspective correction - uses metrics["perspective"] from Quality Stage
        perspective = metrics.get("perspective", 0)
        if perspective > 5:
            corrected, was_corrected = self._correct_perspective(context.image)
            if was_corrected:
                image = self._to_grayscale(corrected)
                applied.append("perspective_correction")
                logger.info(
                    "perspective_correction_applied",
                    perspective=perspective,
                    job_id=context.job_id,
                )

        # Deskew - uses metrics["skew"] from Quality Stage
        skew = metrics.get("skew", 0)
        if abs(skew) > 2:
            image = self._apply_deskew(image, skew)
            applied.append("deskew")
            logger.info(
                "deskew_applied",
                skew_angle=skew,
                job_id=context.job_id,
            )

        # Contrast enhancement - uses metrics["contrast"] from Quality Stage
        contrast = metrics.get("contrast", 100)
        if contrast < 40:
            image = self._apply_clahe(image)
            applied.append("clahe")
            logger.info(
                "clahe_applied",
                contrast=contrast,
                job_id=context.job_id,
            )

        # Optional denoising based on config
        if self.config.get("denoising_enabled", False):
            image = self._apply_denoising(image)
            applied.append("denoise")

        context.preprocessed_image = image
        context.preprocessing_applied = applied

        logger.info(
            "preprocessing_complete",
            applied=applied,
            job_id=context.job_id,
        )

        return StageResult.CONTINUE

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        """Convert image to grayscale if needed."""
        if len(image.shape) == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return image

    def _apply_deskew(self, gray: np.ndarray, skew_angle: float) -> np.ndarray:
        """
        Apply deskew correction using the pre-computed skew angle.

        Args:
            gray: Grayscale image
            skew_angle: Pre-computed skew angle from quality assessment

        Returns:
            Deskewed image
        """
        h, w = gray.shape
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, skew_angle, 1.0)

        # Calculate new image bounds to avoid cropping
        cos = np.abs(rotation_matrix[0, 0])
        sin = np.abs(rotation_matrix[0, 1])
        new_w = int((h * sin) + (w * cos))
        new_h = int((h * cos) + (w * sin))

        rotation_matrix[0, 2] += (new_w / 2) - center[0]
        rotation_matrix[1, 2] += (new_h / 2) - center[1]

        rotated = cv2.warpAffine(
            gray,
            rotation_matrix,
            (new_w, new_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )

        return rotated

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
            tileGridSize=(self.clahe_tile_size, self.clahe_tile_size),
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
            gray, None, h=10, templateWindowSize=7, searchWindowSize=21
        )

    def _correct_perspective(self, image: np.ndarray) -> tuple:
        """
        Apply perspective correction if document bounds are detected.

        Args:
            image: Input image

        Returns:
            Tuple of (corrected_image, was_corrected)
        """
        bounds = self._detect_document_bounds(image)

        if bounds is None:
            return image, False

        corrected = self._apply_perspective_transform(image, bounds)
        return corrected, True

    def _detect_document_bounds(self, image: np.ndarray) -> np.ndarray | None:
        """Detect document boundaries using edge detection."""
        gray = self._to_grayscale(image)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)
        kernel = np.ones((3, 3), np.uint8)
        edges = cv2.dilate(edges, kernel, iterations=1)

        contours, _ = cv2.findContours(
            edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )

        if not contours:
            return None

        image_area = gray.shape[0] * gray.shape[1]
        min_area = image_area * 0.1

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

    def _order_points(self, pts: np.ndarray) -> np.ndarray:
        """Order points: top-left, top-right, bottom-right, bottom-left."""
        rect = np.zeros((4, 2), dtype=np.float32)

        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]
        rect[2] = pts[np.argmax(s)]

        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]
        rect[3] = pts[np.argmax(diff)]

        return rect

    def _apply_perspective_transform(
        self, image: np.ndarray, bounds: np.ndarray
    ) -> np.ndarray:
        """Apply four-point perspective transform."""
        tl, tr, br, bl = bounds

        width_top = np.linalg.norm(tr - tl)
        width_bottom = np.linalg.norm(br - bl)
        max_width = int(max(width_top, width_bottom))

        height_left = np.linalg.norm(bl - tl)
        height_right = np.linalg.norm(br - tr)
        max_height = int(max(height_left, height_right))

        dst = np.array(
            [
                [0, 0],
                [max_width - 1, 0],
                [max_width - 1, max_height - 1],
                [0, max_height - 1],
            ],
            dtype=np.float32,
        )

        matrix = cv2.getPerspectiveTransform(bounds.astype(np.float32), dst)
        corrected = cv2.warpPerspective(image, matrix, (max_width, max_height))

        return corrected
