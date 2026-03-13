"""Unit tests for StructureQualityScorer."""
import pytest

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from structure_scorer import StructureQualityScorer, StructureQualityScore
from anchor_extractor import AnchorMatch
from table_parser import TableResult, TableRow, TableCell
from layout_analyzer import LayoutResult, Region


class TestStructureQualityScorer:
    """Tests for StructureQualityScorer class."""

    @pytest.fixture
    def scorer(self):
        """Create scorer with default settings."""
        return StructureQualityScorer(min_score=0.6)

    @pytest.fixture
    def full_anchor_results(self):
        """Create anchor results with all fields found."""
        return {
            "invoice_number": AnchorMatch(
                field_name="invoice_number",
                anchor_text="Invoice #:",
                anchor_box=[[0, 0], [100, 0], [100, 20], [0, 20]],
                value_text="INV-001",
                value_box=[[110, 0], [200, 0], [200, 20], [110, 20]],
                confidence=0.95
            ),
            "invoice_date": AnchorMatch(
                field_name="invoice_date",
                anchor_text="Date:",
                anchor_box=[[0, 30], [50, 30], [50, 50], [0, 50]],
                value_text="2024-01-15",
                value_box=[[60, 30], [150, 30], [150, 50], [60, 50]],
                confidence=0.95
            ),
            "grand_total": AnchorMatch(
                field_name="grand_total",
                anchor_text="Total:",
                anchor_box=[[0, 400], [60, 400], [60, 420], [0, 420]],
                value_text="$500.00",
                value_box=[[70, 400], [150, 400], [150, 420], [70, 420]],
                confidence=0.95
            ),
            "vendor_name": AnchorMatch(
                field_name="vendor_name",
                anchor_text="From:",
                anchor_box=[[0, 60], [50, 60], [50, 80], [0, 80]],
                value_text="Acme Corp",
                value_box=[[60, 60], [150, 60], [150, 80], [60, 80]],
                confidence=0.95
            )
        }

    @pytest.fixture
    def partial_anchor_results(self):
        """Create anchor results with only some fields found."""
        return {
            "invoice_number": AnchorMatch(
                field_name="invoice_number",
                anchor_text="Invoice #:",
                anchor_box=[[0, 0], [100, 0], [100, 20], [0, 20]],
                value_text="INV-001",
                value_box=[[110, 0], [200, 0], [200, 20], [110, 20]],
                confidence=0.95
            )
        }

    @pytest.fixture
    def good_table_result(self):
        """Create a well-structured table result."""
        return TableResult(
            headers=["Item", "Qty", "Price"],
            rows=[
                TableRow(row_index=0, cells=[
                    TableCell(row=0, col=0, text="Item", bounding_box=[], confidence=0.95),
                    TableCell(row=0, col=1, text="Qty", bounding_box=[], confidence=0.95),
                    TableCell(row=0, col=2, text="Price", bounding_box=[], confidence=0.95)
                ]),
                TableRow(row_index=1, cells=[
                    TableCell(row=1, col=0, text="Widget", bounding_box=[], confidence=0.95),
                    TableCell(row=1, col=1, text="5", bounding_box=[], confidence=0.95),
                    TableCell(row=1, col=2, text="$10", bounding_box=[], confidence=0.95)
                ])
            ],
            num_rows=2,
            num_cols=3,
            bounding_box=[0, 100, 400, 300]
        )

    @pytest.fixture
    def good_layout_result(self):
        """Create a well-structured layout result."""
        return LayoutResult(
            regions=[
                Region(type="header", bounding_box=[0, 0, 800, 100], confidence=0.9),
                Region(type="table", bounding_box=[0, 100, 800, 400], confidence=0.9),
                Region(type="totals", bounding_box=[0, 400, 800, 500], confidence=0.9),
                Region(type="footer", bounding_box=[0, 500, 800, 600], confidence=0.9)
            ],
            tables=[]
        )

    def test_score_returns_structure_quality_score(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test score returns StructureQualityScore."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert isinstance(result, StructureQualityScore)

    def test_score_has_all_components(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test score includes all component scores."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert hasattr(result, 'overall_score')
        assert hasattr(result, 'anchor_coverage')
        assert hasattr(result, 'table_coherence')
        assert hasattr(result, 'spatial_consistency')
        assert hasattr(result, 'needs_review')

    def test_full_anchors_high_coverage(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test full anchor results give high coverage score."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert result.anchor_coverage > 0.7

    def test_partial_anchors_lower_coverage(self, scorer, partial_anchor_results, good_table_result, good_layout_result):
        """Test partial anchor results give lower coverage score."""
        result = scorer.score(partial_anchor_results, good_table_result, good_layout_result)
        assert result.anchor_coverage < 0.5

    def test_empty_anchors_zero_coverage(self, scorer, good_table_result, good_layout_result):
        """Test empty anchor results give zero coverage."""
        result = scorer.score({}, good_table_result, good_layout_result)
        assert result.anchor_coverage == 0.0

    def test_good_table_high_coherence(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test well-structured table gives high coherence score."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert result.table_coherence > 0.7

    def test_no_table_moderate_coherence(self, scorer, full_anchor_results, good_layout_result):
        """Test no table gives moderate coherence score."""
        result = scorer.score(full_anchor_results, None, good_layout_result)
        assert 0.3 <= result.table_coherence <= 0.6

    def test_good_layout_high_spatial(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test well-structured layout gives high spatial score."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert result.spatial_consistency > 0.7

    def test_needs_review_low_score(self, scorer, good_table_result, good_layout_result):
        """Test needs_review is True for low overall score."""
        result = scorer.score({}, None, LayoutResult())
        assert result.needs_review

    def test_no_review_high_score(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test needs_review is False for high overall score."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert not result.needs_review

    def test_overall_score_in_range(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test overall score is between 0 and 1."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert 0.0 <= result.overall_score <= 1.0

    def test_component_scores_in_range(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test all component scores are between 0 and 1."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert 0.0 <= result.anchor_coverage <= 1.0
        assert 0.0 <= result.table_coherence <= 1.0
        assert 0.0 <= result.spatial_consistency <= 1.0

    def test_details_included(self, scorer, full_anchor_results, good_table_result, good_layout_result):
        """Test details are included in result."""
        result = scorer.score(full_anchor_results, good_table_result, good_layout_result)
        assert result.details is not None
        assert "found_anchors" in result.details
        assert "missing_required" in result.details

    def test_custom_min_score(self):
        """Test scorer respects custom min_score."""
        strict_scorer = StructureQualityScorer(min_score=0.9)
        assert strict_scorer.min_score == 0.9

    def test_overlapping_regions_detected(self, scorer, full_anchor_results, good_table_result):
        """Test overlapping regions reduce spatial consistency."""
        overlapping_layout = LayoutResult(
            regions=[
                Region(type="header", bounding_box=[0, 0, 800, 300], confidence=0.9),
                Region(type="table", bounding_box=[0, 100, 800, 400], confidence=0.9),
            ],
            tables=[]
        )
        result = scorer.score(full_anchor_results, good_table_result, overlapping_layout)
        assert result.spatial_consistency < 1.0

    def test_weights_sum_to_one(self, scorer):
        """Test scoring weights sum to 1.0."""
        total = scorer.ANCHOR_WEIGHT + scorer.TABLE_WEIGHT + scorer.SPATIAL_WEIGHT
        assert abs(total - 1.0) < 0.001

    def test_structure_quality_score_dataclass(self):
        """Test StructureQualityScore dataclass creation."""
        score = StructureQualityScore(
            overall_score=0.85,
            anchor_coverage=0.9,
            table_coherence=0.8,
            spatial_consistency=0.85,
            needs_review=False
        )
        assert score.overall_score == 0.85
        assert not score.needs_review
