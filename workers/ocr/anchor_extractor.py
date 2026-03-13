"""Anchor-based field extraction using spatial relationships."""
import re
import numpy as np
from dataclasses import dataclass
from typing import List, Dict, Optional


@dataclass
class TextBlock:
    """OCR text block with spatial information."""
    text: str
    confidence: float
    bounding_box: List[List[float]]  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
    page_number: int = 1
    region_type: Optional[str] = None


@dataclass
class AnchorMatch:
    """Anchor-based extraction result."""
    field_name: str
    anchor_text: str
    anchor_box: List[List[float]]
    value_text: str
    value_box: List[List[float]]
    confidence: float


class AnchorExtractor:
    """Extract fields using anchor labels and spatial proximity."""

    ANCHOR_PATTERNS = {
        "invoice_number": [
            r"invoice\s*#?:?\s*$",
            r"inv\.?\s*no\.?:?\s*$",
            r"invoice\s*number:?\s*$",
            r"invoice\s*num\.?:?\s*$",
            r"bill\s*no\.?:?\s*$"
        ],
        "invoice_date": [
            r"date:?\s*$",
            r"invoice\s*date:?\s*$",
            r"dated:?\s*$",
            r"bill\s*date:?\s*$",
            r"issue\s*date:?\s*$"
        ],
        "vendor_name": [
            r"from:?\s*$",
            r"vendor:?\s*$",
            r"bill\s*from:?\s*$",
            r"sold\s*by:?\s*$",
            r"supplier:?\s*$",
            r"company:?\s*$"
        ],
        "subtotal": [
            r"subtotal:?\s*$",
            r"sub\s*total:?\s*$",
            r"total\s*before\s*tax:?\s*$",
            r"net\s*amount:?\s*$",
            r"amount:?\s*$"
        ],
        "tax": [
            r"tax:?\s*$",
            r"vat:?\s*$",
            r"gst:?\s*$",
            r"sales\s*tax:?\s*$",
            r"tax\s*amount:?\s*$"
        ],
        "grand_total": [
            r"total:?\s*$",
            r"grand\s*total:?\s*$",
            r"amount\s*due:?\s*$",
            r"balance\s*due:?\s*$",
            r"total\s*due:?\s*$",
            r"pay\s*this\s*amount:?\s*$"
        ]
    }

    def __init__(
        self,
        horizontal_threshold: float = 200,
        vertical_threshold: float = 50,
        same_row_threshold: float = 20
    ):
        """
        Initialize anchor extractor.

        Args:
            horizontal_threshold: Max horizontal distance to search for values
            vertical_threshold: Max vertical distance to search for values
            same_row_threshold: Max Y difference to consider blocks on same row
        """
        self.horizontal_threshold = horizontal_threshold
        self.vertical_threshold = vertical_threshold
        self.same_row_threshold = same_row_threshold

    def extract(self, text_blocks: List[TextBlock]) -> Dict[str, AnchorMatch]:
        """
        Find anchor labels and extract nearby values.

        Args:
            text_blocks: List of OCR text blocks with spatial info

        Returns:
            Dictionary mapping field names to AnchorMatch results
        """
        results = {}

        for field_name, patterns in self.ANCHOR_PATTERNS.items():
            match = self._find_field(field_name, patterns, text_blocks)
            if match:
                results[field_name] = match

        return results

    def _find_field(
        self,
        field_name: str,
        patterns: List[str],
        text_blocks: List[TextBlock]
    ) -> Optional[AnchorMatch]:
        """Find a specific field using anchor patterns."""
        for block in text_blocks:
            for pattern in patterns:
                if re.search(pattern, block.text.lower().strip()):
                    value_block = self.find_value_near_anchor(block, text_blocks)
                    if value_block:
                        return AnchorMatch(
                            field_name=field_name,
                            anchor_text=block.text,
                            anchor_box=block.bounding_box,
                            value_text=value_block.text,
                            value_box=value_block.bounding_box,
                            confidence=min(block.confidence, value_block.confidence)
                        )
        return None

    def find_value_near_anchor(
        self,
        anchor_block: TextBlock,
        all_blocks: List[TextBlock],
        search_direction: str = "right_then_below"
    ) -> Optional[TextBlock]:
        """
        Find value block spatially near an anchor label.

        Args:
            anchor_block: The anchor label block
            all_blocks: All text blocks to search
            search_direction: Search strategy

        Returns:
            Best matching value block or None
        """
        anchor_center = self._get_center(anchor_block.bounding_box)
        anchor_right = self._get_right_edge(anchor_block.bounding_box)
        anchor_bottom = self._get_bottom_edge(anchor_block.bounding_box)

        candidates = []

        for block in all_blocks:
            if block.text == anchor_block.text and block.bounding_box == anchor_block.bounding_box:
                continue

            if self._is_likely_anchor(block.text):
                continue

            block_left = self._get_left_edge(block.bounding_box)
            block_center = self._get_center(block.bounding_box)

            if search_direction == "right_then_below":
                if abs(block_center[1] - anchor_center[1]) < self.same_row_threshold:
                    if block_left > anchor_right - 10:
                        distance = block_left - anchor_right
                        if distance < self.horizontal_threshold:
                            candidates.append((block, distance, 'right'))

                if block_center[1] > anchor_bottom:
                    vertical_distance = block_center[1] - anchor_bottom
                    horizontal_offset = abs(block_center[0] - anchor_center[0])
                    if vertical_distance < self.vertical_threshold and horizontal_offset < self.horizontal_threshold:
                        candidates.append((block, vertical_distance + horizontal_offset * 0.5, 'below'))

        if not candidates:
            return None

        right_candidates = [(b, d) for b, d, dir in candidates if dir == 'right']
        if right_candidates:
            return min(right_candidates, key=lambda x: x[1])[0]

        below_candidates = [(b, d) for b, d, dir in candidates if dir == 'below']
        if below_candidates:
            return min(below_candidates, key=lambda x: x[1])[0]

        return None

    def _is_likely_anchor(self, text: str) -> bool:
        """Check if text is likely an anchor label rather than a value."""
        text_lower = text.lower().strip()
        for patterns in self.ANCHOR_PATTERNS.values():
            for pattern in patterns:
                if re.search(pattern, text_lower):
                    return True
        return False

    def _get_center(self, bbox: List[List[float]]) -> tuple:
        """Get center point of bounding box."""
        x_coords = [p[0] for p in bbox]
        y_coords = [p[1] for p in bbox]
        return (sum(x_coords) / 4, sum(y_coords) / 4)

    def _get_right_edge(self, bbox: List[List[float]]) -> float:
        """Get right edge X coordinate."""
        return max(p[0] for p in bbox)

    def _get_left_edge(self, bbox: List[List[float]]) -> float:
        """Get left edge X coordinate."""
        return min(p[0] for p in bbox)

    def _get_bottom_edge(self, bbox: List[List[float]]) -> float:
        """Get bottom edge Y coordinate."""
        return max(p[1] for p in bbox)
