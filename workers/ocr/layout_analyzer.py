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

    def __init__(self):
        """Initialize layout analyzer with PPStructure."""
        self.structure_engine = None
        self._initialized = False

    def _ensure_initialized(self):
        """Lazy initialization of PPStructure."""
        if self._initialized:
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

        result = LayoutResult()

        if self.structure_engine is None:
            result.regions = self._fallback_region_detection(image)
            return result

        try:
            structure_result = self.structure_engine(image)
            result.regions = self._extract_regions(structure_result, image.shape)
            result.tables = self._extract_tables(structure_result)
        except Exception as e:
            logger.warning("layout_analysis_failed", error=str(e))
            result.regions = self._fallback_region_detection(image)

        return result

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

        if not regions:
            regions = self._fallback_region_detection_from_shape(image_shape)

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
                # PPStructure uses zero-based row_end/col_end, so add 1 for actual count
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

    def _fallback_region_detection(self, image: np.ndarray) -> List[Region]:
        """Fallback region detection when PPStructure is unavailable."""
        return self._fallback_region_detection_from_shape(image.shape)

    def _fallback_region_detection_from_shape(self, image_shape: tuple) -> List[Region]:
        """Create default regions based on image dimensions."""
        h, w = image_shape[:2]

        return [
            Region(
                type='header',
                bounding_box=[0, 0, w, h * 0.2],
                confidence=0.5
            ),
            Region(
                type='table',
                bounding_box=[0, h * 0.2, w, h * 0.7],
                confidence=0.5
            ),
            Region(
                type='totals',
                bounding_box=[0, h * 0.7, w, h * 0.85],
                confidence=0.5
            ),
            Region(
                type='footer',
                bounding_box=[0, h * 0.85, w, h],
                confidence=0.5
            )
        ]
