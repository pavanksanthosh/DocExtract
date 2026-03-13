"""Unit tests for TableParser."""
import pytest

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from table_parser import TableParser, TableResult, TableRow, TableCell
from anchor_extractor import TextBlock


class TestTableParser:
    """Tests for TableParser class."""

    @pytest.fixture
    def parser(self):
        """Create parser with default settings."""
        return TableParser()

    @pytest.fixture
    def simple_table_blocks(self):
        """Create blocks for a simple 2x3 table."""
        return [
            TextBlock(text="Item", confidence=0.95, bounding_box=[[100, 100], [150, 100], [150, 120], [100, 120]]),
            TextBlock(text="Qty", confidence=0.95, bounding_box=[[200, 100], [240, 100], [240, 120], [200, 120]]),
            TextBlock(text="Price", confidence=0.95, bounding_box=[[300, 100], [350, 100], [350, 120], [300, 120]]),
            TextBlock(text="Widget", confidence=0.95, bounding_box=[[100, 140], [160, 140], [160, 160], [100, 160]]),
            TextBlock(text="5", confidence=0.95, bounding_box=[[200, 140], [220, 140], [220, 160], [200, 160]]),
            TextBlock(text="$10.00", confidence=0.95, bounding_box=[[300, 140], [370, 140], [370, 160], [300, 160]]),
        ]

    @pytest.fixture
    def table_region(self):
        """Create table region bounding box."""
        return [50, 80, 400, 200]

    @pytest.fixture
    def multi_row_blocks(self):
        """Create blocks for a table with multiple rows."""
        blocks = []
        for row in range(4):
            y = 100 + row * 30
            blocks.append(TextBlock(
                text=f"Row{row}Col0",
                confidence=0.95,
                bounding_box=[[100, y], [180, y], [180, y+20], [100, y+20]]
            ))
            blocks.append(TextBlock(
                text=f"Row{row}Col1",
                confidence=0.95,
                bounding_box=[[200, y], [280, y], [280, y+20], [200, y+20]]
            ))
        return blocks

    def test_parse_returns_table_result(self, parser, simple_table_blocks, table_region):
        """Test parse returns TableResult."""
        result = parser.parse(table_region, simple_table_blocks)
        assert isinstance(result, TableResult)

    def test_parse_extracts_headers(self, parser, simple_table_blocks, table_region):
        """Test parse extracts header row."""
        result = parser.parse(table_region, simple_table_blocks)
        assert len(result.headers) == 3
        assert "Item" in result.headers
        assert "Qty" in result.headers
        assert "Price" in result.headers

    def test_parse_counts_rows(self, parser, simple_table_blocks, table_region):
        """Test parse counts rows correctly."""
        result = parser.parse(table_region, simple_table_blocks)
        assert result.num_rows == 2

    def test_parse_counts_columns(self, parser, simple_table_blocks, table_region):
        """Test parse counts columns correctly."""
        result = parser.parse(table_region, simple_table_blocks)
        assert result.num_cols == 3

    def test_cluster_into_rows(self, parser, simple_table_blocks):
        """Test row clustering."""
        rows = parser.cluster_into_rows(simple_table_blocks)
        assert len(rows) == 2
        assert len(rows[0]) == 3
        assert len(rows[1]) == 3

    def test_cluster_into_columns(self, parser, simple_table_blocks):
        """Test column clustering."""
        columns = parser.cluster_into_columns(simple_table_blocks)
        assert len(columns) == 3

    def test_rows_sorted_by_x(self, parser, simple_table_blocks):
        """Test blocks within rows are sorted by X position."""
        rows = parser.cluster_into_rows(simple_table_blocks)
        for row in rows:
            x_positions = [parser._get_center_x(b.bounding_box) for b in row]
            assert x_positions == sorted(x_positions)

    def test_multi_row_parsing(self, parser, multi_row_blocks):
        """Test parsing table with multiple rows."""
        region = [50, 80, 350, 250]
        result = parser.parse(region, multi_row_blocks)
        assert result.num_rows == 4
        assert result.num_cols == 2

    def test_empty_blocks_returns_empty_result(self, parser, table_region):
        """Test parsing with no blocks returns empty result."""
        result = parser.parse(table_region, [])
        assert result.num_rows == 0
        assert result.num_cols == 0
        assert len(result.headers) == 0

    def test_blocks_outside_region_filtered(self, parser):
        """Test blocks outside region are filtered out."""
        blocks = [
            TextBlock(text="Inside", confidence=0.95, bounding_box=[[150, 150], [200, 150], [200, 170], [150, 170]]),
            TextBlock(text="Outside", confidence=0.95, bounding_box=[[500, 500], [550, 500], [550, 520], [500, 520]]),
        ]
        region = [100, 100, 300, 200]
        result = parser.parse(region, blocks)
        assert result.num_rows == 1

    def test_table_cells_have_correct_indices(self, parser, simple_table_blocks, table_region):
        """Test cells have correct row and column indices."""
        result = parser.parse(table_region, simple_table_blocks)
        for row in result.rows:
            for cell in row.cells:
                assert cell.row == row.row_index
                assert 0 <= cell.col < result.num_cols

    def test_custom_thresholds(self):
        """Test parser respects custom thresholds."""
        custom_parser = TableParser(row_threshold=20, col_threshold=50)
        assert custom_parser.row_threshold == 20
        assert custom_parser.col_threshold == 50

    def test_table_result_dataclass(self):
        """Test TableResult dataclass creation."""
        result = TableResult(
            headers=["A", "B"],
            rows=[],
            num_rows=0,
            num_cols=2,
            bounding_box=[0, 0, 100, 100]
        )
        assert result.headers == ["A", "B"]
        assert result.num_cols == 2

    def test_table_row_dataclass(self):
        """Test TableRow dataclass creation."""
        row = TableRow(row_index=0, cells=[], y_position=100.0)
        assert row.row_index == 0
        assert row.y_position == 100.0

    def test_table_cell_dataclass(self):
        """Test TableCell dataclass creation."""
        cell = TableCell(
            row=0,
            col=1,
            text="Test",
            bounding_box=[[0, 0], [50, 0], [50, 20], [0, 20]],
            confidence=0.95
        )
        assert cell.row == 0
        assert cell.col == 1
        assert cell.text == "Test"

    def test_preserves_bounding_box(self, parser, table_region, simple_table_blocks):
        """Test result preserves table region bounding box."""
        result = parser.parse(table_region, simple_table_blocks)
        assert result.bounding_box == table_region

    def test_cells_sorted_by_column(self, parser, simple_table_blocks, table_region):
        """Test cells within each row are sorted by column."""
        result = parser.parse(table_region, simple_table_blocks)
        for row in result.rows:
            col_indices = [cell.col for cell in row.cells]
            assert col_indices == sorted(col_indices)
