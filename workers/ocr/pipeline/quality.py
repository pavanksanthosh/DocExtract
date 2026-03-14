"""Quality assessment stage for the OCR pipeline."""
from dataclasses import dataclass
from typing import List, Dict, Any, Callable
import cv2
import numpy as np
import structlog

from .base import PipelineStage, PipelineContext, StageResult

logger = structlog.get_logger()


@dataclass
class QualityCheck:
    """Single quality check definition."""
    name: str
    check_fn: Callable[[np.ndarray], float]
    threshold: float
    critical_threshold: float
    is_correctable: bool
    order: int


class QualityStage(PipelineStage):
    """
    Quality assessment with ordered checks and short-circuiting.

    Checks are ordered by: cost (fast first) and signal (high-impact first).
    Short-circuits only on critical, uncorrectable failures.
    """

    @property
    def name(self) -> str:
        return "quality_assessment"

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.checks = self._build_checks()

    def _build_checks(self) -> List[QualityCheck]:
        """Build ordered list of quality checks."""
        checks = [
            QualityCheck(
                name="blur",
                check_fn=self._check_blur,
                threshold=self.config.get("blur_threshold", 100),
                critical_threshold=self.config.get("blur_critical", 30),
                is_correctable=False,
                order=1,
            ),
            QualityCheck(
                name="contrast",
                check_fn=self._check_contrast,
                threshold=self.config.get("contrast_min", 30),
                critical_threshold=self.config.get("contrast_critical", 10),
                is_correctable=True,
                order=2,
            ),
            QualityCheck(
                name="glare",
                check_fn=self._check_glare,
                threshold=self.config.get("glare_threshold", 0.05),
                critical_threshold=self.config.get("glare_critical", 0.20),
                is_correctable=False,
                order=3,
            ),
            QualityCheck(
                name="crop",
                check_fn=self._check_crop,
                threshold=0.5,
                critical_threshold=self.config.get("crop_critical", 0.2),
                is_correctable=False,
                order=4,
            ),
            QualityCheck(
                name="skew",
                check_fn=self._check_skew,
                threshold=self.config.get("skew_max", 5),
                critical_threshold=45,
                is_correctable=True,
                order=5,
            ),
            QualityCheck(
                name="perspective",
                check_fn=self._check_perspective,
                threshold=self.config.get("perspective_max", 10),
                critical_threshold=30,
                is_correctable=True,
                order=6,
            ),
        ]
        return sorted(checks, key=lambda c: c.order)

    def is_enabled(self, config: Dict[str, Any]) -> bool:
        """Check if quality assessment is enabled."""
        return config.get("quality_assessment_enabled", True)

    def execute(self, context: PipelineContext) -> StageResult:
        """Run quality checks in order, short-circuit on critical failures."""
        gray = self._to_grayscale(context.image)
        metrics: Dict[str, float] = {}
        issues: List[Dict[str, Any]] = []

        for check in self.checks:
            value = check.check_fn(gray)
            metrics[check.name] = value

            is_critical = self._is_critical(check, value)
            is_warning = self._is_warning(check, value)

            if is_critical and not check.is_correctable:
                issues.append({
                    "type": check.name,
                    "severity": "critical",
                    "value": value,
                    "threshold": check.threshold,
                    "message": self._get_message(check.name, "critical"),
                    "correctable": False,
                })
                context.quality_metrics = metrics
                context.quality_issues = issues
                context.quality_passed = False
                context.short_circuit_reason = (
                    f"Critical {check.name} failure: {value:.2f}"
                )
                logger.warning(
                    "quality_check_critical",
                    check=check.name,
                    value=value,
                    threshold=check.critical_threshold,
                    job_id=context.job_id,
                )
                return StageResult.SHORT_CIRCUIT

            if is_warning:
                severity = "critical" if is_critical else "warning"
                issues.append({
                    "type": check.name,
                    "severity": severity,
                    "value": value,
                    "threshold": check.threshold,
                    "message": self._get_message(check.name, severity),
                    "correctable": check.is_correctable,
                })
                logger.info(
                    "quality_check_warning",
                    check=check.name,
                    value=value,
                    threshold=check.threshold,
                    correctable=check.is_correctable,
                    job_id=context.job_id,
                )

        context.quality_metrics = metrics
        context.quality_issues = issues
        context.quality_passed = (
            len([i for i in issues if i["severity"] == "critical"]) == 0
        )

        return StageResult.CONTINUE

    def _is_critical(self, check: QualityCheck, value: float) -> bool:
        """Check if value is at critical threshold."""
        if check.name in ["blur", "contrast", "crop"]:
            return value < check.critical_threshold
        elif check.name == "glare":
            return value > check.critical_threshold
        elif check.name in ["skew", "perspective"]:
            return abs(value) > check.critical_threshold
        return False

    def _is_warning(self, check: QualityCheck, value: float) -> bool:
        """Check if value is at warning threshold."""
        if check.name in ["blur", "contrast"]:
            return value < check.threshold
        elif check.name == "glare":
            return value > check.threshold
        elif check.name in ["skew", "perspective"]:
            return abs(value) > check.threshold
        elif check.name == "crop":
            return value < check.threshold
        return False

    def _get_message(self, check_name: str, severity: str) -> str:
        """Get human-readable message for quality issue."""
        messages = {
            "blur": {
                "warning": "Image appears blurry. OCR accuracy may be reduced.",
                "critical": "Image is too blurry to process. Please upload a clearer image.",
            },
            "contrast": {
                "warning": "Low contrast detected. OCR accuracy may be reduced.",
                "critical": "Contrast is too low to process. Please upload a clearer image.",
            },
            "glare": {
                "warning": "Glare detected in image. OCR accuracy may be reduced.",
                "critical": "Excessive glare detected. Please upload an image without glare.",
            },
            "crop": {
                "warning": "Document may be partially cut off.",
                "critical": "Document appears significantly cut off. Please upload a complete image.",
            },
            "skew": {
                "warning": "Document is skewed. Automatic correction will be applied.",
                "critical": "Document is severely skewed.",
            },
            "perspective": {
                "warning": "Perspective distortion detected. Automatic correction will be applied.",
                "critical": "Severe perspective distortion detected.",
            },
        }
        return messages.get(check_name, {}).get(severity, "Quality issue detected.")

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        """Convert image to grayscale if needed."""
        if len(image.shape) == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return image

    def _check_blur(self, gray: np.ndarray) -> float:
        """Compute blur score using Laplacian variance. Higher = sharper."""
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        return float(laplacian.var())

    def _check_contrast(self, gray: np.ndarray) -> float:
        """Compute contrast level using standard deviation."""
        return float(np.std(gray))

    def _check_glare(self, gray: np.ndarray) -> float:
        """Detect glare by checking ratio of very bright pixels."""
        _, bright_mask = cv2.threshold(gray, 250, 255, cv2.THRESH_BINARY)
        return float(np.sum(bright_mask > 0) / gray.size)

    def _check_crop(self, gray: np.ndarray) -> float:
        """
        Check crop completeness by analyzing edge content.
        Returns ratio of edges with low content (higher = more complete document).
        A complete document typically has uniform/low-content borders.
        """
        h, w = gray.shape
        border_size = min(h, w) // 20

        edges = [
            gray[:border_size, :],      # top
            gray[-border_size:, :],     # bottom
            gray[:, :border_size],      # left
            gray[:, -border_size:],     # right
        ]

        # Count edges with low variation (uniform borders = document is complete)
        low_content_edges = sum(1 for edge in edges if np.std(edge) < 20)
        # Return ratio: higher = more complete (more uniform borders)
        return float(low_content_edges / 4)

    def _check_skew(self, gray: np.ndarray) -> float:
        """Detect skew angle using Hough transform. Returns degrees."""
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

    def _check_perspective(self, gray: np.ndarray) -> float:
        """Estimate perspective distortion. Returns degrees."""
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(
            edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )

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

        horizontal_angles = [
            a for a in angles if abs(a) < 45 or abs(a) > 135
        ]
        if horizontal_angles:
            normalized = [
                a if abs(a) < 45 else (a - 180 if a > 0 else a + 180)
                for a in horizontal_angles
            ]
            return float(abs(np.mean(normalized)))

        return 0.0
