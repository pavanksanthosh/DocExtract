"""Unit tests for AnchorExtractor."""
import pytest

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anchor_extractor import AnchorExtractor, TextBlock, AnchorMatch


class TestAnchorExtractor:
    """Tests for AnchorExtractor class."""

    @pytest.fixture
    def extractor(self):
        """Create extractor with default settings."""
        return AnchorExtractor()

    @pytest.fixture
    def invoice_number_blocks(self):
        """Create blocks with invoice number anchor and value."""
        return [
            TextBlock(
                text="Invoice #:",
                confidence=0.95,
                bounding_box=[[100, 100], [200, 100], [200, 130], [100, 130]]
            ),
            TextBlock(
                text="INV-2024-001",
                confidence=0.98,
                bounding_box=[[210, 100], [350, 100], [350, 130], [210, 130]]
            )
        ]

    @pytest.fixture
    def total_blocks(self):
        """Create blocks with total anchor and value."""
        return [
            TextBlock(
                text="Grand Total:",
                confidence=0.95,
                bounding_box=[[100, 500], [220, 500], [220, 530], [100, 530]]
            ),
            TextBlock(
                text="$1,234.56",
                confidence=0.97,
                bounding_box=[[230, 500], [350, 500], [350, 530], [230, 530]]
            )
        ]

    @pytest.fixture
    def date_blocks_below(self):
        """Create blocks with date anchor and value below."""
        return [
            TextBlock(
                text="Date:",
                confidence=0.95,
                bounding_box=[[100, 150], [160, 150], [160, 180], [100, 180]]
            ),
            TextBlock(
                text="2024-01-15",
                confidence=0.96,
                bounding_box=[[100, 185], [200, 185], [200, 215], [100, 215]]
            )
        ]

    @pytest.fixture
    def mixed_blocks(self):
        """Create a mix of blocks simulating a real invoice."""
        return [
            TextBlock(
                text="Invoice Number:",
                confidence=0.95,
                bounding_box=[[50, 100], [180, 100], [180, 125], [50, 125]]
            ),
            TextBlock(
                text="INV-001",
                confidence=0.98,
                bounding_box=[[190, 100], [280, 100], [280, 125], [190, 125]]
            ),
            TextBlock(
                text="Date:",
                confidence=0.95,
                bounding_box=[[50, 140], [100, 140], [100, 165], [50, 165]]
            ),
            TextBlock(
                text="2024-01-15",
                confidence=0.96,
                bounding_box=[[110, 140], [210, 140], [210, 165], [110, 165]]
            ),
            TextBlock(
                text="Total:",
                confidence=0.95,
                bounding_box=[[50, 400], [110, 400], [110, 425], [50, 425]]
            ),
            TextBlock(
                text="$500.00",
                confidence=0.97,
                bounding_box=[[120, 400], [200, 400], [200, 425], [120, 425]]
            )
        ]

    def test_extract_returns_dict(self, extractor, invoice_number_blocks):
        """Test extract returns dictionary."""
        result = extractor.extract(invoice_number_blocks)
        assert isinstance(result, dict)

    def test_extract_invoice_number(self, extractor, invoice_number_blocks):
        """Test extraction of invoice number."""
        result = extractor.extract(invoice_number_blocks)
        assert "invoice_number" in result
        assert result["invoice_number"].value_text == "INV-2024-001"

    def test_extract_grand_total(self, extractor, total_blocks):
        """Test extraction of grand total."""
        result = extractor.extract(total_blocks)
        assert "grand_total" in result
        assert result["grand_total"].value_text == "$1,234.56"

    def test_extract_date_below_anchor(self, extractor, date_blocks_below):
        """Test extraction of date when value is below anchor."""
        result = extractor.extract(date_blocks_below)
        assert "invoice_date" in result
        assert result["invoice_date"].value_text == "2024-01-15"

    def test_extract_multiple_fields(self, extractor, mixed_blocks):
        """Test extraction of multiple fields."""
        result = extractor.extract(mixed_blocks)
        assert len(result) >= 2

    def test_anchor_match_has_confidence(self, extractor, invoice_number_blocks):
        """Test AnchorMatch includes confidence."""
        result = extractor.extract(invoice_number_blocks)
        assert "invoice_number" in result
        assert 0 <= result["invoice_number"].confidence <= 1

    def test_anchor_match_has_bounding_boxes(self, extractor, invoice_number_blocks):
        """Test AnchorMatch includes bounding boxes."""
        result = extractor.extract(invoice_number_blocks)
        match = result["invoice_number"]
        assert len(match.anchor_box) == 4
        assert len(match.value_box) == 4

    def test_find_value_near_anchor_right(self, extractor, invoice_number_blocks):
        """Test finding value to the right of anchor."""
        anchor = invoice_number_blocks[0]
        value = extractor.find_value_near_anchor(anchor, invoice_number_blocks)
        assert value is not None
        assert value.text == "INV-2024-001"

    def test_find_value_near_anchor_below(self, extractor, date_blocks_below):
        """Test finding value below anchor."""
        anchor = date_blocks_below[0]
        value = extractor.find_value_near_anchor(anchor, date_blocks_below)
        assert value is not None
        assert value.text == "2024-01-15"

    def test_no_match_when_no_anchor(self, extractor):
        """Test no match when anchor not found."""
        blocks = [
            TextBlock(
                text="Random text",
                confidence=0.95,
                bounding_box=[[100, 100], [200, 100], [200, 130], [100, 130]]
            )
        ]
        result = extractor.extract(blocks)
        assert len(result) == 0

    def test_no_match_when_value_too_far(self, extractor):
        """Test no match when value is too far from anchor."""
        blocks = [
            TextBlock(
                text="Invoice #:",
                confidence=0.95,
                bounding_box=[[100, 100], [200, 100], [200, 130], [100, 130]]
            ),
            TextBlock(
                text="INV-001",
                confidence=0.98,
                bounding_box=[[500, 100], [600, 100], [600, 130], [500, 130]]
            )
        ]
        result = extractor.extract(blocks)
        assert "invoice_number" not in result

    def test_custom_thresholds(self):
        """Test extractor respects custom thresholds."""
        custom_extractor = AnchorExtractor(
            horizontal_threshold=100,
            vertical_threshold=30,
            same_row_threshold=10
        )
        assert custom_extractor.horizontal_threshold == 100
        assert custom_extractor.vertical_threshold == 30
        assert custom_extractor.same_row_threshold == 10

    def test_is_likely_anchor(self, extractor):
        """Test anchor detection."""
        assert extractor._is_likely_anchor("Invoice #:")
        assert extractor._is_likely_anchor("Total:")
        assert not extractor._is_likely_anchor("$500.00")
        assert not extractor._is_likely_anchor("INV-001")

    def test_anchor_patterns_coverage(self, extractor):
        """Test that all required anchor patterns are defined."""
        required_fields = [
            "invoice_number",
            "invoice_date",
            "vendor_name",
            "subtotal",
            "tax",
            "grand_total"
        ]
        for field in required_fields:
            assert field in extractor.ANCHOR_PATTERNS
            assert len(extractor.ANCHOR_PATTERNS[field]) > 0

    def test_text_block_dataclass(self):
        """Test TextBlock dataclass creation."""
        block = TextBlock(
            text="Test",
            confidence=0.95,
            bounding_box=[[0, 0], [100, 0], [100, 30], [0, 30]],
            page_number=1,
            region_type="header"
        )
        assert block.text == "Test"
        assert block.confidence == 0.95
        assert block.page_number == 1
        assert block.region_type == "header"

    def test_anchor_match_dataclass(self):
        """Test AnchorMatch dataclass creation."""
        match = AnchorMatch(
            field_name="invoice_number",
            anchor_text="Invoice #:",
            anchor_box=[[0, 0], [100, 0], [100, 30], [0, 30]],
            value_text="INV-001",
            value_box=[[110, 0], [200, 0], [200, 30], [110, 30]],
            confidence=0.95
        )
        assert match.field_name == "invoice_number"
        assert match.value_text == "INV-001"
