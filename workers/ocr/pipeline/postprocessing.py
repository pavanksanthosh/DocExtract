"""Post-processing stage for the OCR pipeline."""
from typing import Dict, Any, List
import structlog

from .base import PipelineStage, PipelineContext, StageResult

logger = structlog.get_logger()


class PostProcessingStage(PipelineStage):
    """
    Post-processing stage for layout analysis, table parsing, and structured text.

    Runs layout analysis, table parsing, anchor extraction, and structured text building.
    Stores results in context.
    """

    @property
    def name(self) -> str:
        return "postprocessing"

    def __init__(
        self,
        layout_analyzer,
        anchor_extractor,
        table_parser,
        structured_text_builder,
        config: Dict[str, Any],
    ):
        """
        Initialize post-processing stage.

        Args:
            layout_analyzer: LayoutAnalyzer instance
            anchor_extractor: AnchorExtractor instance
            table_parser: TableParser instance
            structured_text_builder: StructuredTextBuilder instance
            config: Stage configuration
        """
        self.layout_analyzer = layout_analyzer
        self.anchor_extractor = anchor_extractor
        self.table_parser = table_parser
        self.structured_text_builder = structured_text_builder
        self.config = config

    def is_enabled(self, config: Dict[str, Any]) -> bool:
        """Check if post-processing is enabled."""
        return config.get("postprocessing_enabled", True)

    def execute(self, context: PipelineContext) -> StageResult:
        """Execute post-processing on OCR results."""
        # Get the image for layout analysis
        image = context.preprocessed_image
        if image is None:
            image = context.image

        # Convert text blocks to TextBlock objects for compatibility
        text_blocks = self._convert_to_text_blocks(context.text_blocks)

        # Layout analysis
        layout_result = None
        if self.config.get("layout_analysis_enabled", True):
            layout_result = self.layout_analyzer.analyze(image)
            # Update text blocks with region types
            text_blocks = self._assign_region_types(text_blocks, layout_result)
            logger.info(
                "layout_analyzed",
                regions=len(layout_result.regions) if layout_result else 0,
                job_id=context.job_id,
            )

        # Anchor extraction
        anchors = {}
        if self.config.get("anchor_extraction_enabled", True):
            anchors = self.anchor_extractor.extract(text_blocks)
            logger.info(
                "anchors_extracted",
                found=list(anchors.keys()),
                job_id=context.job_id,
            )

        # Table parsing
        table_results = []
        if self.config.get("table_parsing_enabled", True) and layout_result:
            table_results = self._parse_tables(layout_result, text_blocks)
            logger.info(
                "tables_parsed",
                count=len(table_results),
                job_id=context.job_id,
            )

        # Build structured text
        structured_text = ""
        if text_blocks:
            structured_text = self.structured_text_builder.build(
                text_blocks, table_results, layout_result, anchors
            )

        # Also build legacy flat text
        legacy_text = self._build_flat_text(text_blocks)

        # Store results in context
        context.layout_result = layout_result
        context.table_results = table_results
        context.anchors = anchors
        context.structured_text = structured_text or legacy_text

        logger.info(
            "postprocessing_complete",
            structured_text_length=len(context.structured_text),
            job_id=context.job_id,
        )

        return StageResult.CONTINUE

    def _convert_to_text_blocks(self, text_block_dicts: List[Dict]) -> List:
        """Convert text block dicts to TextBlock objects."""
        from anchor_extractor import TextBlock

        blocks = []
        for d in text_block_dicts:
            blocks.append(
                TextBlock(
                    text=d["text"],
                    confidence=d["confidence"],
                    bounding_box=d["bounding_box"],
                    page_number=d.get("page_number", 1),
                    region_type=d.get("region_type"),
                )
            )
        return blocks

    def _assign_region_types(self, text_blocks: List, layout_result) -> List:
        """Assign region types to text blocks based on layout analysis."""
        if not layout_result or not layout_result.regions:
            return text_blocks

        for block in text_blocks:
            bbox = block.bounding_box
            center_x = sum(p[0] for p in bbox) / 4
            center_y = sum(p[1] for p in bbox) / 4

            for region in layout_result.regions:
                rx1, ry1, rx2, ry2 = region.bounding_box
                if rx1 <= center_x <= rx2 and ry1 <= center_y <= ry2:
                    block.region_type = region.type
                    break

        return text_blocks

    def _parse_tables(self, layout_result, text_blocks: List) -> List:
        """Parse tables from layout regions."""
        table_results = []

        if not layout_result or not layout_result.regions:
            return table_results

        ppstructure_tables = layout_result.tables if layout_result else []

        for region in layout_result.regions:
            if region.type == "table":
                # Find matching PPStructure table with cell data
                matching_ppstructure = None
                for ppt in ppstructure_tables:
                    if ppt.cells and self._bboxes_overlap(
                        region.bounding_box, ppt.bounding_box
                    ):
                        matching_ppstructure = ppt
                        break

                if matching_ppstructure and matching_ppstructure.cells:
                    table_result = self.table_parser.parse_with_ppstructure_cells(
                        matching_ppstructure, text_blocks
                    )
                else:
                    table_result = self.table_parser.parse(
                        region.bounding_box, text_blocks
                    )

                if table_result.num_rows > 0:
                    table_results.append(table_result)

        return table_results

    def _bboxes_overlap(
        self, bbox1: List[float], bbox2: List[float], threshold: float = 0.5
    ) -> bool:
        """Check if two bounding boxes overlap significantly."""
        if len(bbox1) < 4 or len(bbox2) < 4:
            return False

        x1_1, y1_1, x2_1, y2_1 = bbox1[:4]
        x1_2, y1_2, x2_2, y2_2 = bbox2[:4]

        x1_i = max(x1_1, x1_2)
        y1_i = max(y1_1, y1_2)
        x2_i = min(x2_1, x2_2)
        y2_i = min(y2_1, y2_2)

        if x2_i <= x1_i or y2_i <= y1_i:
            return False

        intersection = (x2_i - x1_i) * (y2_i - y1_i)
        area1 = (x2_1 - x1_1) * (y2_1 - y1_1)
        area2 = (x2_2 - x1_2) * (y2_2 - y1_2)
        union = area1 + area2 - intersection

        if union <= 0:
            return False

        return (intersection / union) >= threshold

    def _build_flat_text(self, text_blocks: List) -> str:
        """Build flat text from text blocks (legacy format)."""
        if not text_blocks:
            return ""

        # Sort by Y then X
        sorted_blocks = sorted(
            text_blocks,
            key=lambda b: (
                sum(p[1] for p in b.bounding_box) / 4,
                sum(p[0] for p in b.bounding_box) / 4,
            ),
        )

        rows = []
        current_row = [sorted_blocks[0]]
        current_y = sum(p[1] for p in sorted_blocks[0].bounding_box) / 4

        for block in sorted_blocks[1:]:
            block_y = sum(p[1] for p in block.bounding_box) / 4
            if abs(block_y - current_y) < 15:
                current_row.append(block)
            else:
                current_row.sort(
                    key=lambda b: sum(p[0] for p in b.bounding_box) / 4
                )
                rows.append(current_row)
                current_row = [block]
                current_y = block_y

        current_row.sort(key=lambda b: sum(p[0] for p in b.bounding_box) / 4)
        rows.append(current_row)

        lines = [" | ".join(block.text for block in row) for row in rows]
        return "\n".join(lines)
