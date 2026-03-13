"""Structure-aware text builder for OCR output."""
from typing import List, Dict, Optional
from dataclasses import dataclass

from anchor_extractor import TextBlock, AnchorMatch
from table_parser import TableResult, TableRow
from layout_analyzer import LayoutResult, Region


@dataclass
class TextBuildConfig:
    """Configuration for text building."""
    section_marker_header: str = "=== HEADER ==="
    section_marker_items: str = "=== LINE ITEMS ==="
    section_marker_totals: str = "=== TOTALS ==="
    section_marker_footer: str = "=== FOOTER ==="
    column_separator: str = " | "
    min_column_width: int = 8
    adaptive_row_threshold_factor: float = 0.5


class StructuredTextBuilder:
    """Build structured text output preserving table layout."""

    def __init__(self, config: Optional[TextBuildConfig] = None):
        """Initialize with optional configuration."""
        self.config = config or TextBuildConfig()

    def build(
        self,
        text_blocks: List[TextBlock],
        tables: List[TableResult],
        layout: LayoutResult,
        anchors: Optional[Dict[str, AnchorMatch]] = None
    ) -> str:
        """
        Build structured text with preserved table layout.

        Args:
            text_blocks: All OCR text blocks
            tables: Parsed table results
            layout: Layout analysis result with regions
            anchors: Optional anchor extraction results

        Returns:
            Structured text with section markers and preserved table layout
        """
        if not text_blocks:
            return ""

        sections = []
        
        # Group blocks by region
        region_blocks = self._group_blocks_by_region(text_blocks, layout)
        
        # Get primary table for table region formatting
        primary_table = tables[0] if tables else None

        # Build header section
        header_blocks = region_blocks.get("header", [])
        if header_blocks:
            header_text = self._format_non_table_region(header_blocks, text_blocks)
            if header_text.strip():
                sections.append(f"{self.config.section_marker_header}\n{header_text}")

        # Build table/line items section
        table_blocks = region_blocks.get("table", [])
        if table_blocks:
            if primary_table and primary_table.num_rows > 0:
                table_text = self._format_table_region(primary_table)
            else:
                table_text = self._format_non_table_region(table_blocks, text_blocks)
            if table_text.strip():
                sections.append(f"{self.config.section_marker_items}\n{table_text}")

        # Build totals section
        totals_blocks = region_blocks.get("totals", [])
        if totals_blocks:
            totals_text = self._format_totals_region(totals_blocks, anchors, text_blocks)
            if totals_text.strip():
                sections.append(f"{self.config.section_marker_totals}\n{totals_text}")

        # Build footer section
        footer_blocks = region_blocks.get("footer", [])
        if footer_blocks:
            footer_text = self._format_non_table_region(footer_blocks, text_blocks)
            if footer_text.strip():
                sections.append(f"{self.config.section_marker_footer}\n{footer_text}")

        # Handle blocks without region assignment
        unassigned_blocks = region_blocks.get(None, [])
        if unassigned_blocks and not sections:
            # If no regions detected, format all blocks
            all_text = self._format_non_table_region(unassigned_blocks, text_blocks)
            return all_text

        return "\n\n".join(sections)

    def _group_blocks_by_region(
        self,
        text_blocks: List[TextBlock],
        layout: LayoutResult
    ) -> Dict[Optional[str], List[TextBlock]]:
        """Group text blocks by their assigned region type."""
        groups: Dict[Optional[str], List[TextBlock]] = {}
        
        for block in text_blocks:
            region_type = block.region_type
            if region_type not in groups:
                groups[region_type] = []
            groups[region_type].append(block)
        
        return groups

    def _format_table_region(self, table: TableResult) -> str:
        """
        Format table with column-aligned output.

        Args:
            table: Parsed table result

        Returns:
            Column-aligned table text
        """
        if not table.rows:
            return ""

        # Calculate column widths
        col_widths = self._calculate_column_widths(table)
        
        lines = []
        
        # Format header row
        if table.headers:
            header_line = self._format_row_cells(
                table.headers, col_widths
            )
            lines.append(header_line)
            # Add separator line
            separator = self.config.column_separator.join(
                "-" * w for w in col_widths
            )
            lines.append(separator)

        # Format data rows (skip first row if it's headers)
        start_idx = 1 if table.headers else 0
        for row in table.rows[start_idx:]:
            cell_texts = [cell.text for cell in row.cells]
            row_line = self._format_row_cells(cell_texts, col_widths)
            lines.append(row_line)

        return "\n".join(lines)

    def _calculate_column_widths(self, table: TableResult) -> List[int]:
        """Calculate optimal column widths for alignment."""
        if not table.rows:
            return []

        num_cols = table.num_cols or max(
            len(row.cells) for row in table.rows
        )
        
        col_widths = [self.config.min_column_width] * num_cols

        # Consider headers
        for i, header in enumerate(table.headers):
            if i < num_cols:
                col_widths[i] = max(col_widths[i], len(header))

        # Consider all cells
        for row in table.rows:
            for cell in row.cells:
                if cell.col < num_cols:
                    col_widths[cell.col] = max(
                        col_widths[cell.col], 
                        len(cell.text)
                    )

        return col_widths

    def _format_row_cells(
        self, 
        cells: List[str], 
        col_widths: List[int]
    ) -> str:
        """Format a row of cells with proper alignment."""
        formatted = []
        for i, cell in enumerate(cells):
            width = col_widths[i] if i < len(col_widths) else self.config.min_column_width
            formatted.append(cell.ljust(width))
        return self.config.column_separator.join(formatted)

    def _format_non_table_region(
        self,
        blocks: List[TextBlock],
        all_blocks: List[TextBlock]
    ) -> str:
        """
        Format non-table region with adaptive row clustering.

        Args:
            blocks: Blocks in this region
            all_blocks: All blocks (for threshold calculation)

        Returns:
            Formatted text with spatial row grouping
        """
        if not blocks:
            return ""

        # Calculate adaptive row threshold
        row_threshold = self._calculate_adaptive_row_threshold(all_blocks)
        
        # Sort blocks by Y then X
        sorted_blocks = sorted(
            blocks,
            key=lambda b: (
                self._get_center_y(b.bounding_box),
                self._get_center_x(b.bounding_box)
            )
        )

        rows = []
        current_row = [sorted_blocks[0]]
        current_y = self._get_center_y(sorted_blocks[0].bounding_box)

        for block in sorted_blocks[1:]:
            block_y = self._get_center_y(block.bounding_box)
            if abs(block_y - current_y) <= row_threshold:
                current_row.append(block)
            else:
                # Sort current row by X and add
                current_row.sort(
                    key=lambda b: self._get_center_x(b.bounding_box)
                )
                rows.append(current_row)
                current_row = [block]
                current_y = block_y

        # Don't forget last row
        current_row.sort(key=lambda b: self._get_center_x(b.bounding_box))
        rows.append(current_row)

        # Build text lines
        lines = []
        for row in rows:
            line = " ".join(block.text for block in row)
            lines.append(line)

        return "\n".join(lines)

    def _format_totals_region(
        self,
        blocks: List[TextBlock],
        anchors: Optional[Dict[str, AnchorMatch]],
        all_blocks: List[TextBlock]
    ) -> str:
        """
        Format totals region, preferring anchor-extracted values.

        Args:
            blocks: Blocks in totals region
            anchors: Anchor extraction results
            all_blocks: All blocks for threshold calculation

        Returns:
            Formatted totals text
        """
        lines = []
        
        # If we have anchor extractions, use them for key totals
        if anchors:
            if "subtotal" in anchors:
                lines.append(f"Subtotal: {anchors['subtotal'].value_text}")
            if "tax" in anchors:
                lines.append(f"Tax: {anchors['tax'].value_text}")
            if "grand_total" in anchors:
                lines.append(f"Grand Total: {anchors['grand_total'].value_text}")
        
        # If no anchors or incomplete, fall back to spatial formatting
        if not lines:
            return self._format_non_table_region(blocks, all_blocks)
        
        return "\n".join(lines)

    def _calculate_adaptive_row_threshold(
        self, 
        blocks: List[TextBlock]
    ) -> float:
        """
        Calculate row threshold based on text block heights.

        Uses median block height * factor for adaptive threshold.
        """
        if not blocks:
            return 15.0  # Default fallback

        heights = []
        for block in blocks:
            bbox = block.bounding_box
            if len(bbox) >= 4:
                # Height is difference between top and bottom Y
                y_coords = [p[1] for p in bbox]
                height = max(y_coords) - min(y_coords)
                if height > 0:
                    heights.append(height)

        if not heights:
            return 15.0

        # Use median height * factor
        heights.sort()
        median_height = heights[len(heights) // 2]
        
        return max(
            10.0,  # Minimum threshold
            min(50.0, median_height * self.config.adaptive_row_threshold_factor)
        )

    def _get_center_x(self, bbox: List[List[float]]) -> float:
        """Get center X coordinate of bounding box."""
        return sum(p[0] for p in bbox) / len(bbox)

    def _get_center_y(self, bbox: List[List[float]]) -> float:
        """Get center Y coordinate of bounding box."""
        return sum(p[1] for p in bbox) / len(bbox)
