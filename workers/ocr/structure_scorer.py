"""Structure quality scoring for extraction results."""
from dataclasses import dataclass
from typing import Dict, Optional, List

from config import settings
from anchor_extractor import AnchorMatch
from table_parser import TableResult
from layout_analyzer import LayoutResult, Region


@dataclass
class StructureQualityScore:
    """Structure quality assessment."""
    overall_score: float  # 0.0 - 1.0
    anchor_coverage: float
    table_coherence: float
    spatial_consistency: float
    needs_review: bool
    details: Dict[str, any] = None


class StructureQualityScorer:
    """Score extraction quality beyond OCR confidence."""

    REQUIRED_ANCHORS = [
        "invoice_number",
        "invoice_date",
        "grand_total"
    ]

    OPTIONAL_ANCHORS = [
        "vendor_name",
        "subtotal",
        "tax"
    ]

    ANCHOR_WEIGHT = 0.40
    TABLE_WEIGHT = 0.35
    SPATIAL_WEIGHT = 0.25

    def __init__(self, min_score: float = None):
        """
        Initialize scorer.

        Args:
            min_score: Minimum score threshold for acceptable quality
        """
        self.min_score = min_score or settings.STRUCTURE_QUALITY_MIN

    def score(
        self,
        anchor_results: Dict[str, AnchorMatch],
        table_result: Optional[TableResult],
        layout_result: LayoutResult
    ) -> StructureQualityScore:
        """
        Compute structure quality score (0.0 - 1.0).

        Args:
            anchor_results: Results from anchor-based extraction
            table_result: Parsed table structure
            layout_result: Layout analysis result

        Returns:
            StructureQualityScore with component scores
        """
        anchor_coverage = self._compute_anchor_coverage(anchor_results)
        table_coherence = self._compute_table_coherence(table_result)
        spatial_consistency = self._compute_spatial_consistency(layout_result)

        overall_score = (
            anchor_coverage * self.ANCHOR_WEIGHT +
            table_coherence * self.TABLE_WEIGHT +
            spatial_consistency * self.SPATIAL_WEIGHT
        )

        needs_review = overall_score < self.min_score

        return StructureQualityScore(
            overall_score=round(overall_score, 3),
            anchor_coverage=round(anchor_coverage, 3),
            table_coherence=round(table_coherence, 3),
            spatial_consistency=round(spatial_consistency, 3),
            needs_review=needs_review,
            details={
                "found_anchors": list(anchor_results.keys()),
                "missing_required": [a for a in self.REQUIRED_ANCHORS if a not in anchor_results],
                "table_rows": table_result.num_rows if table_result else 0,
                "table_cols": table_result.num_cols if table_result else 0,
                "regions_detected": len(layout_result.regions) if layout_result else 0
            }
        )

    def _compute_anchor_coverage(self, anchor_results: Dict[str, AnchorMatch]) -> float:
        """
        Compute anchor coverage score.

        Required anchors contribute more to the score than optional ones.
        """
        if not anchor_results:
            return 0.0

        required_found = sum(1 for a in self.REQUIRED_ANCHORS if a in anchor_results)
        optional_found = sum(1 for a in self.OPTIONAL_ANCHORS if a in anchor_results)

        required_score = required_found / len(self.REQUIRED_ANCHORS) if self.REQUIRED_ANCHORS else 0
        optional_score = optional_found / len(self.OPTIONAL_ANCHORS) if self.OPTIONAL_ANCHORS else 0

        return required_score * 0.7 + optional_score * 0.3

    def _compute_table_coherence(self, table_result: Optional[TableResult]) -> float:
        """
        Compute table parsing coherence score.

        Considers:
        - Whether table was detected
        - Number of rows and columns
        - Consistency of row structure
        """
        if table_result is None:
            return 0.5

        if table_result.num_rows == 0:
            return 0.3

        score = 0.5

        if table_result.num_rows >= 2:
            score += 0.2

        if table_result.num_cols >= 2:
            score += 0.15

        if table_result.headers:
            score += 0.15

        if table_result.rows:
            cells_per_row = [len(row.cells) for row in table_result.rows]
            if cells_per_row:
                consistency = min(cells_per_row) / max(cells_per_row) if max(cells_per_row) > 0 else 0
                score *= (0.5 + 0.5 * consistency)

        return min(score, 1.0)

    def _compute_spatial_consistency(self, layout_result: LayoutResult) -> float:
        """
        Compute spatial consistency score.

        Considers:
        - Whether regions were detected
        - Proper separation of regions
        - No significant overlaps
        """
        if not layout_result or not layout_result.regions:
            return 0.5

        score = 0.5

        region_types = set(r.type for r in layout_result.regions)
        expected_types = {'header', 'table', 'totals', 'footer'}
        coverage = len(region_types.intersection(expected_types)) / len(expected_types)
        score += coverage * 0.3

        if not self._has_significant_overlaps(layout_result.regions):
            score += 0.2

        return min(score, 1.0)

    def _has_significant_overlaps(self, regions: List[Region]) -> bool:
        """Check if regions have significant overlaps."""
        for i, r1 in enumerate(regions):
            for r2 in regions[i+1:]:
                overlap = self._compute_overlap(r1.bounding_box, r2.bounding_box)
                if overlap > 0.3:
                    return True
        return False

    def _compute_overlap(self, bbox1: List[float], bbox2: List[float]) -> float:
        """Compute overlap ratio between two bounding boxes."""
        x1 = max(bbox1[0], bbox2[0])
        y1 = max(bbox1[1], bbox2[1])
        x2 = min(bbox1[2], bbox2[2])
        y2 = min(bbox1[3], bbox2[3])

        if x2 <= x1 or y2 <= y1:
            return 0.0

        intersection = (x2 - x1) * (y2 - y1)
        area1 = (bbox1[2] - bbox1[0]) * (bbox1[3] - bbox1[1])
        area2 = (bbox2[2] - bbox2[0]) * (bbox2[3] - bbox2[1])

        min_area = min(area1, area2)
        if min_area <= 0:
            return 0.0

        return intersection / min_area
