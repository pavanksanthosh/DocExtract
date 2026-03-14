"""Table parsing from OCR blocks using spatial relationships."""
import numpy as np
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from anchor_extractor import TextBlock


@dataclass
class TableCell:
    """Table cell with content and position."""
    row: int
    col: int
    text: str
    bounding_box: List[List[float]]
    confidence: float


@dataclass
class TableRow:
    """Table row with cells."""
    row_index: int
    cells: List[TableCell] = field(default_factory=list)
    y_position: float = 0.0


@dataclass
class TableResult:
    """Parsed table structure."""
    headers: List[str] = field(default_factory=list)
    rows: List[TableRow] = field(default_factory=list)
    num_rows: int = 0
    num_cols: int = 0
    bounding_box: List[float] = field(default_factory=list)


class TableParser:
    """Parse table structure from OCR blocks with adaptive thresholds."""

    def __init__(
        self,
        row_threshold: Optional[float] = None,
        col_threshold: Optional[float] = None,
        min_row_threshold: float = 5,
        max_row_threshold: float = 50,
        min_col_threshold: float = 10,
        max_col_threshold: float = 100
    ):
        """
        Initialize table parser.

        Args:
            row_threshold: Fixed Y threshold (None for adaptive)
            col_threshold: Fixed X threshold (None for adaptive)
            min_row_threshold: Minimum adaptive row threshold
            max_row_threshold: Maximum adaptive row threshold
            min_col_threshold: Minimum adaptive column threshold
            max_col_threshold: Maximum adaptive column threshold
        """
        self.row_threshold = row_threshold
        self.col_threshold = col_threshold
        self.min_row_threshold = min_row_threshold
        self.max_row_threshold = max_row_threshold
        self.min_col_threshold = min_col_threshold
        self.max_col_threshold = max_col_threshold

    def calculate_adaptive_thresholds(
        self,
        blocks: List[TextBlock]
    ) -> Tuple[float, float]:
        """
        Calculate row and column thresholds based on text block dimensions.

        Row threshold: median block height * 0.5
        Col threshold: median block width * 0.3

        Args:
            blocks: List of text blocks

        Returns:
            Tuple of (row_threshold, col_threshold)
        """
        if not blocks:
            return 15.0, 30.0

        heights = []
        widths = []

        for block in blocks:
            bbox = block.bounding_box
            if len(bbox) >= 4:
                y_coords = [p[1] for p in bbox]
                x_coords = [p[0] for p in bbox]
                height = max(y_coords) - min(y_coords)
                width = max(x_coords) - min(x_coords)
                if height > 0:
                    heights.append(height)
                if width > 0:
                    widths.append(width)

        # Calculate median values
        if heights:
            heights.sort()
            median_height = heights[len(heights) // 2]
            row_thresh = median_height * 0.5
        else:
            row_thresh = 15.0

        if widths:
            widths.sort()
            median_width = widths[len(widths) // 2]
            col_thresh = median_width * 0.3
        else:
            col_thresh = 30.0

        # Clamp to configured bounds
        row_thresh = max(self.min_row_threshold, min(self.max_row_threshold, row_thresh))
        col_thresh = max(self.min_col_threshold, min(self.max_col_threshold, col_thresh))

        return row_thresh, col_thresh

    def parse(
        self,
        table_region_bbox: List[float],
        text_blocks: List[TextBlock]
    ) -> TableResult:
        """
        Reconstruct table rows and columns from OCR blocks.

        Args:
            table_region_bbox: Bounding box of table region [x1, y1, x2, y2]
            text_blocks: All text blocks from OCR

        Returns:
            TableResult with headers, rows, and cell mappings
        """
        table_blocks = self._filter_blocks_in_region(text_blocks, table_region_bbox)

        if not table_blocks:
            return TableResult(bounding_box=table_region_bbox)

        # Calculate adaptive thresholds if not fixed
        if self.row_threshold is None or self.col_threshold is None:
            adaptive_row, adaptive_col = self.calculate_adaptive_thresholds(table_blocks)
            row_thresh = self.row_threshold if self.row_threshold is not None else adaptive_row
            col_thresh = self.col_threshold if self.col_threshold is not None else adaptive_col
        else:
            row_thresh = self.row_threshold
            col_thresh = self.col_threshold

        rows = self.cluster_into_rows(table_blocks, row_thresh)
        columns = self.cluster_into_columns(table_blocks, col_thresh)

        table_rows = []
        headers = []

        for row_idx, row_blocks in enumerate(rows):
            row_cells = []
            for block in row_blocks:
                col_idx = self._find_column_index(block, columns, col_thresh)
                cell = TableCell(
                    row=row_idx,
                    col=col_idx,
                    text=block.text,
                    bounding_box=block.bounding_box,
                    confidence=block.confidence
                )
                row_cells.append(cell)

            row_cells.sort(key=lambda c: c.col)

            y_pos = self._get_center_y(row_blocks[0].bounding_box) if row_blocks else 0
            table_row = TableRow(
                row_index=row_idx,
                cells=row_cells,
                y_position=y_pos
            )
            table_rows.append(table_row)

            if row_idx == 0:
                headers = [cell.text for cell in row_cells]

        return TableResult(
            headers=headers,
            rows=table_rows,
            num_rows=len(rows),
            num_cols=len(columns),
            bounding_box=table_region_bbox
        )

    def cluster_into_rows(
        self, 
        blocks: List[TextBlock],
        row_threshold: Optional[float] = None
    ) -> List[List[TextBlock]]:
        """
        Group blocks into rows based on Y-coordinate clustering.

        Args:
            blocks: List of text blocks
            row_threshold: Y threshold for row grouping (uses adaptive if None)

        Returns:
            List of rows, each containing blocks in that row
        """
        if not blocks:
            return []

        # Use provided threshold or calculate adaptive
        if row_threshold is None:
            row_threshold, _ = self.calculate_adaptive_thresholds(blocks)

        sorted_blocks = sorted(blocks, key=lambda b: self._get_center_y(b.bounding_box))

        rows = []
        current_row = [sorted_blocks[0]]
        current_y = self._get_center_y(sorted_blocks[0].bounding_box)

        for block in sorted_blocks[1:]:
            block_y = self._get_center_y(block.bounding_box)

            if abs(block_y - current_y) <= row_threshold:
                current_row.append(block)
            else:
                current_row.sort(key=lambda b: self._get_center_x(b.bounding_box))
                rows.append(current_row)
                current_row = [block]
                current_y = block_y

        if current_row:
            current_row.sort(key=lambda b: self._get_center_x(b.bounding_box))
            rows.append(current_row)

        return rows

    def cluster_into_columns(
        self, 
        blocks: List[TextBlock],
        col_threshold: Optional[float] = None
    ) -> List[List[TextBlock]]:
        """
        Group blocks into columns based on X-coordinate clustering.

        Args:
            blocks: List of text blocks
            col_threshold: X threshold for column grouping (uses adaptive if None)

        Returns:
            List of columns, each containing blocks in that column
        """
        if not blocks:
            return []

        # Use provided threshold or calculate adaptive
        if col_threshold is None:
            _, col_threshold = self.calculate_adaptive_thresholds(blocks)

        sorted_blocks = sorted(blocks, key=lambda b: self._get_center_x(b.bounding_box))

        columns = []
        current_col = [sorted_blocks[0]]
        current_x = self._get_center_x(sorted_blocks[0].bounding_box)

        for block in sorted_blocks[1:]:
            block_x = self._get_center_x(block.bounding_box)

            if abs(block_x - current_x) <= col_threshold:
                current_col.append(block)
                current_x = (current_x * (len(current_col) - 1) + block_x) / len(current_col)
            else:
                columns.append(current_col)
                current_col = [block]
                current_x = block_x

        if current_col:
            columns.append(current_col)

        return columns

    def _filter_blocks_in_region(
        self,
        blocks: List[TextBlock],
        region_bbox: List[float]
    ) -> List[TextBlock]:
        """Filter blocks that fall within the table region."""
        x1, y1, x2, y2 = region_bbox
        filtered = []

        for block in blocks:
            center_x = self._get_center_x(block.bounding_box)
            center_y = self._get_center_y(block.bounding_box)

            if x1 <= center_x <= x2 and y1 <= center_y <= y2:
                filtered.append(block)

        return filtered

    def _find_column_index(
        self,
        block: TextBlock,
        columns: List[List[TextBlock]],
        col_threshold: Optional[float] = None
    ) -> int:
        """Find which column a block belongs to."""
        if col_threshold is None:
            col_threshold = 30.0  # Default fallback
            
        block_x = self._get_center_x(block.bounding_box)

        for col_idx, col_blocks in enumerate(columns):
            col_x = np.mean([self._get_center_x(b.bounding_box) for b in col_blocks])
            if abs(block_x - col_x) <= col_threshold:
                return col_idx

        min_dist = float('inf')
        best_col = 0
        for col_idx, col_blocks in enumerate(columns):
            col_x = np.mean([self._get_center_x(b.bounding_box) for b in col_blocks])
            dist = abs(block_x - col_x)
            if dist < min_dist:
                min_dist = dist
                best_col = col_idx

        return best_col

    def _get_center_x(self, bbox: List[List[float]]) -> float:
        """Get center X coordinate of bounding box."""
        return sum(p[0] for p in bbox) / 4

    def _get_center_y(self, bbox: List[List[float]]) -> float:
        """Get center Y coordinate of bounding box."""
        return sum(p[1] for p in bbox) / 4

    def parse_with_ppstructure_cells(
        self,
        table_structure,
        text_blocks: List[TextBlock]
    ) -> TableResult:
        """
        Parse table using PPStructure cell boundaries when available.

        Maps text blocks to cells based on PPStructure-detected cell bounding boxes,
        which is more accurate than clustering for complex tables.

        Args:
            table_structure: TableStructure from LayoutAnalyzer with cell boundaries
            text_blocks: All text blocks from OCR

        Returns:
            TableResult with headers, rows, and cell mappings
        """
        if not table_structure or not table_structure.cells:
            # Fall back to clustering-based parsing
            return self.parse(table_structure.bounding_box, text_blocks)

        table_bbox = table_structure.bounding_box
        table_blocks = self._filter_blocks_in_region(text_blocks, table_bbox)

        if not table_blocks:
            return TableResult(bounding_box=table_bbox)

        # Calculate adaptive distance threshold based on table and cell dimensions
        nearest_cell_threshold = self._calculate_nearest_cell_threshold(
            table_structure, table_blocks
        )

        # Map text blocks to PPStructure cells
        cell_text_map = {}  # (row, col) -> list of text blocks
        unassigned_blocks = []

        for block in table_blocks:
            assigned = False
            block_center_x = self._get_center_x(block.bounding_box)
            block_center_y = self._get_center_y(block.bounding_box)

            for cell in table_structure.cells:
                if self._point_in_cell(block_center_x, block_center_y, cell.bounding_box):
                    key = (cell.row, cell.col)
                    if key not in cell_text_map:
                        cell_text_map[key] = []
                    cell_text_map[key].append(block)
                    assigned = True
                    break

            if not assigned:
                # Try to find nearest cell for unassigned blocks
                nearest_cell = self._find_nearest_cell(
                    block_center_x, block_center_y, table_structure.cells,
                    nearest_cell_threshold
                )
                if nearest_cell:
                    key = (nearest_cell.row, nearest_cell.col)
                    if key not in cell_text_map:
                        cell_text_map[key] = []
                    cell_text_map[key].append(block)
                else:
                    unassigned_blocks.append(block)

        # Build table rows from cell mapping
        num_rows = table_structure.rows
        num_cols = table_structure.cols
        
        table_rows = []
        headers = []

        for row_idx in range(num_rows):
            row_cells = []
            
            for col_idx in range(num_cols):
                key = (row_idx, col_idx)
                blocks_in_cell = cell_text_map.get(key, [])
                
                # Combine text from all blocks in this cell
                if blocks_in_cell:
                    # Sort blocks by Y then X for proper reading order
                    blocks_in_cell.sort(
                        key=lambda b: (
                            self._get_center_y(b.bounding_box),
                            self._get_center_x(b.bounding_box)
                        )
                    )
                    cell_text = " ".join(b.text for b in blocks_in_cell)
                    avg_confidence = sum(b.confidence for b in blocks_in_cell) / len(blocks_in_cell)
                    # Use first block's bbox as representative
                    cell_bbox = blocks_in_cell[0].bounding_box
                else:
                    cell_text = ""
                    avg_confidence = 0.0
                    # Find the PPStructure cell bbox
                    cell_bbox = self._get_ppstructure_cell_bbox(
                        row_idx, col_idx, table_structure.cells, table_bbox
                    )

                cell = TableCell(
                    row=row_idx,
                    col=col_idx,
                    text=cell_text,
                    bounding_box=cell_bbox,
                    confidence=avg_confidence
                )
                row_cells.append(cell)

            # Calculate row Y position
            row_blocks = []
            for col_idx in range(num_cols):
                row_blocks.extend(cell_text_map.get((row_idx, col_idx), []))
            
            y_pos = 0.0
            if row_blocks:
                y_pos = sum(self._get_center_y(b.bounding_box) for b in row_blocks) / len(row_blocks)

            table_row = TableRow(
                row_index=row_idx,
                cells=row_cells,
                y_position=y_pos
            )
            table_rows.append(table_row)

            # First row is headers
            if row_idx == 0:
                headers = [cell.text for cell in row_cells]

        return TableResult(
            headers=headers,
            rows=table_rows,
            num_rows=num_rows,
            num_cols=num_cols,
            bounding_box=table_bbox
        )

    def _calculate_nearest_cell_threshold(
        self,
        table_structure,
        blocks: List[TextBlock]
    ) -> float:
        """
        Calculate adaptive threshold for nearest cell matching.
        
        Uses average cell dimensions to determine reasonable distance threshold.
        
        Args:
            table_structure: TableStructure with cell boundaries
            blocks: Text blocks in the table region
            
        Returns:
            Adaptive distance threshold in pixels
        """
        # Calculate average cell dimensions from PPStructure cells
        cell_widths = []
        cell_heights = []
        
        for cell in table_structure.cells:
            bbox = cell.bounding_box
            if len(bbox) >= 4:
                width = bbox[2] - bbox[0]
                height = bbox[3] - bbox[1]
                if width > 0:
                    cell_widths.append(width)
                if height > 0:
                    cell_heights.append(height)
        
        # Use half of average cell dimension as threshold
        if cell_widths and cell_heights:
            avg_width = sum(cell_widths) / len(cell_widths)
            avg_height = sum(cell_heights) / len(cell_heights)
            threshold = min(avg_width, avg_height) * 0.5
        else:
            # Fallback: use table dimensions divided by grid
            bbox = table_structure.bounding_box
            if len(bbox) >= 4 and table_structure.rows > 0 and table_structure.cols > 0:
                table_width = bbox[2] - bbox[0]
                table_height = bbox[3] - bbox[1]
                avg_cell_width = table_width / table_structure.cols
                avg_cell_height = table_height / table_structure.rows
                threshold = min(avg_cell_width, avg_cell_height) * 0.5
            else:
                # Last resort fallback
                threshold = 50.0
        
        # Clamp to reasonable bounds
        return max(10.0, min(150.0, threshold))

    def _point_in_cell(
        self,
        x: float,
        y: float,
        cell_bbox: List[float]
    ) -> bool:
        """Check if a point is inside a cell bounding box."""
        if len(cell_bbox) < 4:
            return False
        
        x1, y1, x2, y2 = cell_bbox[:4]
        return x1 <= x <= x2 and y1 <= y <= y2

    def _find_nearest_cell(
        self,
        x: float,
        y: float,
        cells: List,
        threshold: float = 50.0
    ):
        """
        Find the nearest cell to a point within threshold distance.
        
        Args:
            x: X coordinate of point
            y: Y coordinate of point
            cells: List of cells to search
            threshold: Maximum distance to consider (adaptive)
            
        Returns:
            Nearest cell if within threshold, None otherwise
        """
        if not cells:
            return None

        min_dist = float('inf')
        nearest = None

        for cell in cells:
            bbox = cell.bounding_box
            if len(bbox) < 4:
                continue
            
            # Calculate center of cell
            cell_center_x = (bbox[0] + bbox[2]) / 2
            cell_center_y = (bbox[1] + bbox[3]) / 2
            
            # Euclidean distance
            dist = ((x - cell_center_x) ** 2 + (y - cell_center_y) ** 2) ** 0.5
            
            if dist < min_dist:
                min_dist = dist
                nearest = cell

        # Only return if within adaptive threshold
        if min_dist <= threshold:
            return nearest
        return None

    def _get_ppstructure_cell_bbox(
        self,
        row: int,
        col: int,
        cells: List,
        table_bbox: List[float]
    ) -> List[List[float]]:
        """Get bounding box for a cell from PPStructure data."""
        for cell in cells:
            if cell.row == row and cell.col == col:
                # Convert [x1, y1, x2, y2] to [[x1,y1], [x2,y1], [x2,y2], [x1,y2]]
                bbox = cell.bounding_box
                if len(bbox) >= 4:
                    x1, y1, x2, y2 = bbox[:4]
                    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        
        # Fallback to table bbox divided by grid
        if len(table_bbox) >= 4:
            x1, y1, x2, y2 = table_bbox[:4]
            return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        
        return [[0, 0], [0, 0], [0, 0], [0, 0]]

    def parse_from_text_blocks(
        self,
        text_blocks: List[TextBlock],
        min_rows: int = 3,
        min_cols: int = 2
    ) -> Optional[TableResult]:
        """
        Heuristically detect and parse a table from text blocks without layout analysis.
        
        Uses row/column clustering to identify table-like structures in the text.
        Looks for regions with consistent row/column alignment.
        
        Args:
            text_blocks: All text blocks from OCR
            min_rows: Minimum rows to consider as a table
            min_cols: Minimum columns to consider as a table
            
        Returns:
            TableResult if a table is detected, None otherwise
        """
        if not text_blocks or len(text_blocks) < min_rows * min_cols:
            return None
        
        # Calculate adaptive thresholds
        row_thresh, col_thresh = self.calculate_adaptive_thresholds(text_blocks)
        
        # Cluster all blocks into rows
        rows = self.cluster_into_rows(text_blocks, row_thresh)
        
        if len(rows) < min_rows:
            return None
        
        # Find rows that have consistent column structure (potential table rows)
        # A table typically has rows with similar number of columns
        row_col_counts = []
        for row_blocks in rows:
            cols = self.cluster_into_columns(row_blocks, col_thresh)
            row_col_counts.append((len(cols), row_blocks))
        
        # Find the most common column count (excluding single-column rows)
        col_count_freq = {}
        for col_count, _ in row_col_counts:
            if col_count >= min_cols:
                col_count_freq[col_count] = col_count_freq.get(col_count, 0) + 1
        
        if not col_count_freq:
            return None
        
        # Get the most frequent column count
        target_col_count = max(col_count_freq.keys(), key=lambda k: col_count_freq[k])
        
        # Filter rows that match the target column count (with some tolerance)
        table_rows_blocks = []
        for col_count, row_blocks in row_col_counts:
            if abs(col_count - target_col_count) <= 1:  # Allow ±1 column tolerance
                table_rows_blocks.append(row_blocks)
        
        if len(table_rows_blocks) < min_rows:
            return None
        
        # Flatten to get all table blocks
        table_blocks = []
        for row_blocks in table_rows_blocks:
            table_blocks.extend(row_blocks)
        
        # Calculate table bounding box
        all_x = []
        all_y = []
        for block in table_blocks:
            for point in block.bounding_box:
                all_x.append(point[0])
                all_y.append(point[1])
        
        if not all_x or not all_y:
            return None
        
        table_bbox = [min(all_x), min(all_y), max(all_x), max(all_y)]
        
        # Now parse the detected table region
        return self.parse(table_bbox, table_blocks)
