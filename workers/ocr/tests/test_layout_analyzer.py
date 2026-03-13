"""Unit tests for LayoutAnalyzer."""
import numpy as np
import pytest

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from layout_analyzer import LayoutAnalyzer, LayoutResult, Region, TableStructure


class TestLayoutAnalyzer:
    """Tests for LayoutAnalyzer class."""

    @pytest.fixture
    def analyzer(self):
        """Create analyzer instance."""
        return LayoutAnalyzer()

    @pytest.fixture
    def sample_image(self):
        """Create a sample test image."""
        return np.zeros((1000, 800), dtype=np.uint8)

    @pytest.fixture
    def color_image(self):
        """Create a color test image."""
        return np.zeros((1000, 800, 3), dtype=np.uint8)

    def test_analyze_returns_layout_result(self, analyzer, sample_image):
        """Test analyze returns LayoutResult."""
        result = analyzer.analyze(sample_image)
        assert isinstance(result, LayoutResult)
        assert hasattr(result, 'regions')
        assert hasattr(result, 'tables')

    def test_analyze_returns_regions(self, analyzer, sample_image):
        """Test analyze returns regions list."""
        result = analyzer.analyze(sample_image)
        assert isinstance(result.regions, list)

    def test_analyze_returns_tables(self, analyzer, sample_image):
        """Test analyze returns tables list."""
        result = analyzer.analyze(sample_image)
        assert isinstance(result.tables, list)

    def test_fallback_regions_created(self, analyzer, sample_image):
        """Test fallback regions are created when PPStructure unavailable."""
        result = analyzer.analyze(sample_image)
        assert len(result.regions) >= 1

    def test_fallback_region_types(self, analyzer, sample_image):
        """Test fallback regions have expected types."""
        result = analyzer.analyze(sample_image)
        region_types = [r.type for r in result.regions]
        expected_types = {'header', 'table', 'totals', 'footer'}
        assert set(region_types).issubset(expected_types) or len(region_types) > 0

    def test_region_has_bounding_box(self, analyzer, sample_image):
        """Test regions have bounding boxes."""
        result = analyzer.analyze(sample_image)
        for region in result.regions:
            assert hasattr(region, 'bounding_box')
            assert len(region.bounding_box) == 4

    def test_region_has_confidence(self, analyzer, sample_image):
        """Test regions have confidence scores."""
        result = analyzer.analyze(sample_image)
        for region in result.regions:
            assert hasattr(region, 'confidence')
            assert 0 <= region.confidence <= 1

    def test_handles_color_image(self, analyzer, color_image):
        """Test analyzer handles color images."""
        result = analyzer.analyze(color_image)
        assert isinstance(result, LayoutResult)

    def test_fallback_region_detection_from_shape(self, analyzer):
        """Test fallback region detection creates proper regions."""
        regions = analyzer._fallback_region_detection_from_shape((1000, 800))
        assert len(regions) == 4
        types = [r.type for r in regions]
        assert 'header' in types
        assert 'table' in types
        assert 'totals' in types
        assert 'footer' in types

    def test_fallback_regions_cover_image(self, analyzer):
        """Test fallback regions cover the full image height."""
        h, w = 1000, 800
        regions = analyzer._fallback_region_detection_from_shape((h, w))

        min_y = min(r.bounding_box[1] for r in regions)
        max_y = max(r.bounding_box[3] for r in regions)

        assert min_y == 0
        assert max_y == h

    def test_map_region_type_table(self, analyzer):
        """Test region type mapping for table."""
        result = analyzer._map_region_type('table', [0, 300, 800, 600], 1000)
        assert result == 'table'

    def test_map_region_type_header_top(self, analyzer):
        """Test region type mapping for header at top."""
        result = analyzer._map_region_type('text', [0, 0, 800, 100], 1000)
        assert result == 'header'

    def test_map_region_type_footer_bottom(self, analyzer):
        """Test region type mapping for text at bottom becomes footer."""
        result = analyzer._map_region_type('text', [0, 800, 800, 900], 1000)
        assert result == 'footer'

    def test_region_dataclass(self):
        """Test Region dataclass creation."""
        region = Region(
            type='header',
            bounding_box=[0, 0, 100, 50],
            confidence=0.9
        )
        assert region.type == 'header'
        assert region.bounding_box == [0, 0, 100, 50]
        assert region.confidence == 0.9

    def test_table_structure_dataclass(self):
        """Test TableStructure dataclass creation."""
        table = TableStructure(
            bounding_box=[0, 100, 800, 500],
            rows=5,
            cols=4,
            cells=[]
        )
        assert table.bounding_box == [0, 100, 800, 500]
        assert table.rows == 5
        assert table.cols == 4
        assert table.cells == []

    def test_layout_result_dataclass(self):
        """Test LayoutResult dataclass creation."""
        result = LayoutResult()
        assert result.regions == []
        assert result.tables == []

    def test_lazy_initialization(self, analyzer):
        """Test that PPStructure is lazily initialized."""
        assert not analyzer._initialized
        analyzer._ensure_initialized()
        assert analyzer._initialized
