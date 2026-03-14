"""Layout analysis for document structure detection."""
import numpy as np
from dataclasses import dataclass, field
from typing import List, Optional
import structlog

logger = structlog.get_logger()


@dataclass
class Region:
    """Document region."""
    type: str  # header, table, totals, footer
    bounding_box: List[float]  # [x1, y1, x2, y2]
    confidence: float


@dataclass
class TableCell:
    """Table cell with position and content."""
    row: int
    col: int
    bounding_box: List[float]
    text: str = ""


@dataclass
class TableStructure:
    """Detected table structure."""
    bounding_box: List[float]
    rows: int
    cols: int
    cells: List[TableCell] = field(default_factory=list)


@dataclass
class LayoutResult:
    """Layout analysis result."""
    regions: List[Region] = field(default_factory=list)
    tables: List[TableStructure] = field(default_factory=list)


class LayoutAnalyzer:
    """Analyze document layout using PPStructure."""

    def __init__(self, ppstructure_enabled: bool = True):
        """Initialize layout analyzer."""
        self.structure_engine = None
        self._initialized = False
        self._ppstructure_enabled = ppstructure_enabled

    def _ensure_initialized(self):
        """Lazy initialization of PPStructure."""
        if self._initialized:
            return

        if not self._ppstructure_enabled:
            logger.info("ppstructure_disabled_by_config")
            self._initialized = True
            return

        try:
            from paddleocr import PPStructure
            self.structure_engine = PPStructure(
                table=True,
                ocr=False,
                show_log=False
            )
            self._initialized = True
            logger.info("ppstructure_initialized")
        except Exception as e:
            logger.warning("ppstructure_init_failed", error=str(e))
            self._initialized = True

    def analyze(self, image: np.ndarray) -> LayoutResult:
        """
        Detect document regions and tables.

        Args:
            image: Input image as numpy array

        Returns:
            LayoutResult with regions and table structures
        """
        self._ensure_initialized()

        layout_result = LayoutResult()

        if self.structure_engine is None:
            return layout_result

        try:
            analysis_image, scale = self._resize_for_analysis(image)
            structure_result = self.structure_engine(analysis_image)
            if structure_result is None:
                return layout_result
            if scale != 1.0:
                self._scale_bboxes(structure_result, 1.0 / scale)
            layout_result.regions = self._extract_regions(structure_result, image.shape)
            layout_result.tables = self._extract_tables(structure_result)
        except Exception as e:
            logger.warning("layout_analysis_failed", error=str(e))

        return layout_result

    def _resize_for_analysis(self, image: np.ndarray, max_dim: int = 1920):
        """Resize image if too large for reliable PPStructure detection."""
        import cv2
        h, w = image.shape[:2]
        if max(h, w) <= max_dim:
            return image, 1.0
        scale = max_dim / max(h, w)
        new_w, new_h = int(w * scale), int(h * scale)
        resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        logger.info("image_resized_for_layout", original=f"{w}x{h}", resized=f"{new_w}x{new_h}", scale=scale)
        return resized, scale

    def _scale_bboxes(self, structure_result: list, scale: float):
        """Scale bounding boxes in PPStructure result back to original coordinates."""
        for item in structure_result:
            if not isinstance(item, dict):
                continue
            if 'bbox' in item:
                item['bbox'] = [v * scale for v in item['bbox']]
            res = item.get('res', {})
            if isinstance(res, dict) and 'cell_bbox' in res:
                for cell in res['cell_bbox']:
                    if 'bbox' in cell:
                        cell['bbox'] = [v * scale for v in cell['bbox']]

    def _extract_regions(self, structure_result: list, image_shape: tuple) -> List[Region]:
        """Extract regions from PPStructure result."""
        regions = []
        h, w = image_shape[:2]

        for item in structure_result:
            if not isinstance(item, dict):
                continue

            region_type = item.get('type', 'unknown')
            bbox = item.get('bbox', [0, 0, w, h])
            mapped_type = self._map_region_type(region_type, bbox, h)

            regions.append(Region(
                type=mapped_type,
                bounding_box=bbox,
                confidence=item.get('score', 0.5)
            ))

        return regions

    def _map_region_type(self, ppstructure_type: str, bbox: List[float], image_height: int) -> str:
        """Map PPStructure region type to our region types."""
        type_mapping = {
            'table': 'table',
            'figure': 'footer',
            'text': 'header',
            'title': 'header',
            'list': 'table',
            'reference': 'footer'
        }

        mapped = type_mapping.get(ppstructure_type.lower(), 'header')

        y_center = (bbox[1] + bbox[3]) / 2
        relative_y = y_center / image_height

        if mapped == 'header' and relative_y > 0.7:
            return 'footer'
        elif mapped == 'header' and 0.3 < relative_y < 0.8:
            return 'totals' if relative_y > 0.6 else 'header'

        return mapped

    def _extract_tables(self, structure_result: list) -> List[TableStructure]:
        """Extract table structures from PPStructure result."""
        tables = []

        for item in structure_result:
            if not isinstance(item, dict):
                continue

            if item.get('type', '').lower() != 'table':
                continue

            bbox = item.get('bbox', [0, 0, 100, 100])
            res = item.get('res', {})

            if isinstance(res, dict) and 'cell_bbox' in res:
                cell_bboxes = res.get('cell_bbox', [])
                rows = (max([c.get('row_end', 0) for c in cell_bboxes] + [0]) + 1) if cell_bboxes else 1
                cols = (max([c.get('col_end', 0) for c in cell_bboxes] + [0]) + 1) if cell_bboxes else 1

                cells = []
                for cell in cell_bboxes:
                    cells.append(TableCell(
                        row=cell.get('row_start', 0),
                        col=cell.get('col_start', 0),
                        bounding_box=cell.get('bbox', bbox)
                    ))

                tables.append(TableStructure(
                    bounding_box=bbox,
                    rows=rows,
                    cols=cols,
                    cells=cells
                ))
            else:
                tables.append(TableStructure(
                    bounding_box=bbox,
                    rows=1,
                    cols=1,
                    cells=[]
                ))

        return tables
