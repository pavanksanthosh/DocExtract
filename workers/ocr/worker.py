"""OCR worker for processing invoice images."""
import structlog
import redis
import boto3
from botocore.client import Config
import time
import cv2
import numpy as np
from paddleocr import PaddleOCR
from typing import List, Dict, Optional, Tuple

from config import settings
from shared.database.connection import SessionLocal
from shared.database.models import Job

from quality_assessor import ImageQualityAssessor
from perspective_corrector import PerspectiveCorrector
from preprocessor import ImagePreprocessor
from layout_analyzer import LayoutAnalyzer
from anchor_extractor import AnchorExtractor, TextBlock
from table_parser import TableParser
from structure_scorer import StructureQualityScorer
from validation_checker import ValidationChecker, LineItem
from structured_text_builder import StructuredTextBuilder
from models import EnhancedOCRResult, should_flag_for_review
from debug_data_service import DebugDataService

# Pipeline imports
from pipeline import (
    Pipeline,
    PipelineContext,
    PipelineConfig,
    StageResult,
    QualityStage,
    PreprocessingStage,
    OCRStage,
    PostProcessingStage,
)

structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer() if settings.LOG_FORMAT == "json" else structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()


class OCRWorker:
    """Worker for OCR processing of invoices."""

    def __init__(self):
        """Initialize OCR worker."""
        self.redis_client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True
        )

        self.s3_client = boto3.client(
            's3',
            endpoint_url=settings.S3_ENDPOINT,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            region_name=settings.S3_REGION,
            config=Config(signature_version='s3v4')
        )

        logger.info("initializing_paddleocr")
        self.ocr = PaddleOCR(
            use_angle_cls=True,
            lang=settings.OCR_LANGUAGE,
            use_gpu=False,
            show_log=False
        )
        logger.info("paddleocr_initialized")

        self.quality_assessor = ImageQualityAssessor()
        self.perspective_corrector = PerspectiveCorrector()
        self.preprocessor = ImagePreprocessor()
        self.layout_analyzer = LayoutAnalyzer(
            ppstructure_enabled=getattr(settings, 'OCR_PPSTRUCTURE_ENABLED', False)
        )
        self.anchor_extractor = AnchorExtractor()
        self.table_parser = TableParser(
            min_row_threshold=settings.TABLE_ROW_THRESHOLD_MIN,
            max_row_threshold=settings.TABLE_ROW_THRESHOLD_MAX,
            min_col_threshold=settings.TABLE_COL_THRESHOLD_MIN,
            max_col_threshold=settings.TABLE_COL_THRESHOLD_MAX
        )
        self.structure_scorer = StructureQualityScorer()
        self.validation_checker = ValidationChecker()
        self.structured_text_builder = StructuredTextBuilder()
        self.debug_data_service = DebugDataService()
        self.debug_enabled = getattr(settings, 'OCR_DEBUG_DATA_ENABLED', True)

        self.stream_name = "invoice:jobs"
        self.consumer_group = "ocr-workers"
        self.consumer_name = f"ocr-worker-{int(time.time())}"
        self._ensure_consumer_group()

        # Initialize pipeline if enabled
        self.pipeline_enabled = getattr(settings, 'OCR_PIPELINE_ENABLED', True)
        if self.pipeline_enabled:
            self._init_pipeline()

    def _ensure_consumer_group(self):
        """Create consumer group if it doesn't exist."""
        try:
            self.redis_client.xgroup_create(
                self.stream_name, self.consumer_group, id="0", mkstream=True
            )
            logger.info("consumer_group_created", group=self.consumer_group)
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                logger.error("consumer_group_creation_failed", error=str(e))

    def _init_pipeline(self):
        """Initialize the modular OCR pipeline."""
        # Build pipeline configuration from settings
        self.pipeline_config = {
            "pipeline_enabled": True,
            "quality_assessment_enabled": getattr(settings, 'OCR_QUALITY_ASSESSMENT_ENABLED', True),
            "preprocessing_enabled": getattr(settings, 'OCR_IMAGE_PREPROCESSING_ENABLED', True),
            "postprocessing_enabled": True,
            "layout_analysis_enabled": getattr(settings, 'OCR_LAYOUT_ANALYSIS_ENABLED', True),
            "anchor_extraction_enabled": getattr(settings, 'OCR_ANCHOR_EXTRACTION_ENABLED', True),
            "table_parsing_enabled": getattr(settings, 'OCR_TABLE_PARSING_ENABLED', True),
            # Quality thresholds
            "blur_threshold": settings.IMAGE_QUALITY_BLUR_THRESHOLD,
            "blur_critical": settings.IMAGE_QUALITY_BLUR_CRITICAL,
            "contrast_min": settings.IMAGE_QUALITY_CONTRAST_MIN,
            "contrast_critical": settings.IMAGE_QUALITY_CONTRAST_CRITICAL,
            "glare_threshold": settings.IMAGE_QUALITY_GLARE_THRESHOLD,
            "glare_critical": settings.IMAGE_QUALITY_GLARE_CRITICAL,
            "crop_critical": settings.IMAGE_QUALITY_CROP_CRITICAL,
            "skew_max": settings.IMAGE_QUALITY_SKEW_MAX,
            "perspective_max": settings.IMAGE_QUALITY_PERSPECTIVE_MAX,
            # Preprocessing options
            "clahe_clip_limit": 2.0,
            "clahe_tile_size": 8,
            "denoising_enabled": False,
        }

        # Create pipeline stages
        stages = [
            QualityStage(self.pipeline_config),
            PreprocessingStage(self.pipeline_config),
            OCRStage(self.ocr, self.pipeline_config),
            PostProcessingStage(
                self.layout_analyzer,
                self.anchor_extractor,
                self.table_parser,
                self.structured_text_builder,
                self.pipeline_config,
            ),
        ]

        self.pipeline = Pipeline(stages, self.pipeline_config)
        logger.info("pipeline_initialized", stages=[s.name for s in stages])

    def download_file(self, s3_key: str) -> bytes:
        """Download file from S3."""
        try:
            response = self.s3_client.get_object(Bucket=settings.S3_BUCKET, Key=s3_key)
            content = response['Body'].read()
            logger.info("file_downloaded", s3_key=s3_key, size=len(content))
            return content
        except Exception as e:
            logger.error("s3_download_failed", s3_key=s3_key, error=str(e))
            raise

    def _bytes_to_image(self, file_content: bytes) -> np.ndarray:
        """Convert file bytes to OpenCV image."""
        nparr = np.frombuffer(file_content, np.uint8)
        return cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    def _extract_text_blocks(self, ocr_result: list, layout_result) -> List[TextBlock]:
        """Convert PaddleOCR result to TextBlock list."""
        text_blocks = []
        if not ocr_result or not ocr_result[0]:
            return text_blocks

        for line in ocr_result[0]:
            if line and len(line) >= 2:
                bbox = line[0]
                text = line[1][0]
                confidence = line[1][1]
                region_type = self._determine_region_type(bbox, layout_result)
                text_blocks.append(TextBlock(
                    text=text, confidence=confidence, bounding_box=bbox,
                    page_number=1, region_type=region_type
                ))
        return text_blocks

    def _determine_region_type(self, bbox, layout_result) -> Optional[str]:
        """Determine which region a bounding box belongs to."""
        if not layout_result or not layout_result.regions:
            return None
        center_y = sum(p[1] for p in bbox) / 4
        center_x = sum(p[0] for p in bbox) / 4
        for region in layout_result.regions:
            rx1, ry1, rx2, ry2 = region.bounding_box
            if rx1 <= center_x <= rx2 and ry1 <= center_y <= ry2:
                return region.type
        return None

    def _bboxes_overlap(self, bbox1: List[float], bbox2: List[float], threshold: float = 0.5) -> bool:
        """
        Check if two bounding boxes overlap significantly.
        
        Args:
            bbox1: First bounding box [x1, y1, x2, y2]
            bbox2: Second bounding box [x1, y1, x2, y2]
            threshold: Minimum IoU (intersection over union) to consider overlap
            
        Returns:
            True if boxes overlap above threshold
        """
        if len(bbox1) < 4 or len(bbox2) < 4:
            return False
        
        x1_1, y1_1, x2_1, y2_1 = bbox1[:4]
        x1_2, y1_2, x2_2, y2_2 = bbox2[:4]
        
        # Calculate intersection
        x1_i = max(x1_1, x1_2)
        y1_i = max(y1_1, y1_2)
        x2_i = min(x2_1, x2_2)
        y2_i = min(y2_1, y2_2)
        
        if x2_i <= x1_i or y2_i <= y1_i:
            return False
        
        intersection = (x2_i - x1_i) * (y2_i - y1_i)
        
        # Calculate union
        area1 = (x2_1 - x1_1) * (y2_1 - y1_1)
        area2 = (x2_2 - x1_2) * (y2_2 - y1_2)
        union = area1 + area2 - intersection
        
        if union <= 0:
            return False
        
        iou = intersection / union
        return iou >= threshold


    def _build_text_from_blocks(self, text_blocks: List[TextBlock]) -> str:
        """Build structured text from text blocks."""
        if not text_blocks:
            return ""
        sorted_blocks = sorted(
            text_blocks,
            key=lambda b: (sum(p[1] for p in b.bounding_box) / 4, sum(p[0] for p in b.bounding_box) / 4)
        )
        rows = []
        current_row = [sorted_blocks[0]]
        current_y = sum(p[1] for p in sorted_blocks[0].bounding_box) / 4

        for block in sorted_blocks[1:]:
            block_y = sum(p[1] for p in block.bounding_box) / 4
            if abs(block_y - current_y) < 15:
                current_row.append(block)
            else:
                current_row.sort(key=lambda b: sum(p[0] for p in b.bounding_box) / 4)
                rows.append(current_row)
                current_row = [block]
                current_y = block_y

        current_row.sort(key=lambda b: sum(p[0] for p in b.bounding_box) / 4)
        rows.append(current_row)

        lines = [" | ".join(block.text for block in row) for row in rows]
        return "\n".join(lines)

    def _extract_line_items_from_anchors(self, anchors, table_result):
        """Extract line items and totals from anchor results for validation."""
        line_items = []
        subtotal = tax = grand_total = None

        if "subtotal" in anchors:
            subtotal = self.validation_checker.parse_currency_value(anchors["subtotal"].value_text)
        if "tax" in anchors:
            tax = self.validation_checker.parse_currency_value(anchors["tax"].value_text)
        if "grand_total" in anchors:
            grand_total = self.validation_checker.parse_currency_value(anchors["grand_total"].value_text)

        if table_result and table_result.rows:
            for row in table_result.rows[1:]:
                if row.cells:
                    last_cell = row.cells[-1] if row.cells else None
                    if last_cell:
                        total = self.validation_checker.parse_currency_value(last_cell.text)
                        description = row.cells[0].text if row.cells else ""
                        line_items.append(LineItem(
                            description=description, quantity=None, unit_price=None, total=total
                        ))

        return line_items, subtotal, tax, grand_total

    def perform_pipeline_ocr(self, file_content: bytes, job_id: str, skip_quality: bool = False) -> Tuple[EnhancedOCRResult, bool]:
        """
        Perform OCR using the modular pipeline.

        Args:
            file_content: Raw file bytes
            job_id: Job UUID string
            skip_quality: If True, skip quality assessment (for forced retries)

        Returns:
            Tuple of (EnhancedOCRResult, short_circuited)
        """
        from models import ImageQualityMetrics, PreprocessingMetadata, LayoutResult, StructureQualityScore, ValidationResult

        image = self._bytes_to_image(file_content)

        # Create pipeline context
        context = PipelineContext(
            job_id=job_id,
            image=image,
            image_bytes=file_content,
        )

        if skip_quality:
            # Skip quality stage — set defaults and run remaining stages directly
            context.quality_metrics = {}
            context.quality_issues = []
            context.quality_passed = True
            logger.info("quality_assessment_skipped", job_id=job_id, reason="force_process")
            # Run only non-quality stages
            for stage in self.pipeline.stages:
                if stage.name == "quality_assessment":
                    continue
                if not stage.is_enabled(self.pipeline.config):
                    continue
                result = stage.execute(context)
                if result == StageResult.SHORT_CIRCUIT:
                    context.short_circuited = True
                    break
        else:
            # Execute full pipeline
            context = self.pipeline.execute(context)

        # Check for short-circuit (quality failure)
        if context.short_circuited:
            logger.warning(
                "pipeline_short_circuited",
                job_id=job_id,
                reason=context.short_circuit_reason,
            )
            # Build minimal result for quality failure
            image_quality = ImageQualityMetrics(
                blur_score=context.quality_metrics.get("blur", 0.0),
                skew_angle=context.quality_metrics.get("skew", 0.0),
                contrast_level=context.quality_metrics.get("contrast", 0.0),
                glare_detected=context.quality_metrics.get("glare", 0.0) > 0.05,
                crop_complete=context.quality_metrics.get("crop", 1.0) >= 0.5,
                perspective_distortion=context.quality_metrics.get("perspective", 0.0),
                needs_review=True,
            )

            result = EnhancedOCRResult(
                job_id=job_id,
                text="",
                confidence=0.0,
                structured_text="",
                text_blocks=[],
                tables=[],
                preprocessing=PreprocessingMetadata(
                    grayscale_applied=False,
                    clahe_applied=False,
                    denoising_applied=False,
                    deskew_applied=False,
                    deskew_angle=0.0,
                ),
                image_quality=image_quality,
                structure_quality_score=StructureQualityScore(
                    overall_score=0.0,
                    anchor_coverage=0.0,
                    table_coherence=0.0,
                    spatial_consistency=0.0,
                    needs_review=True,
                ),
                validation_results=ValidationResult(passed=False, checks=[]),
                anchors={},
                layout=LayoutResult(regions=[], tables=[]),
                perspective_corrected=False,
                needs_review=True,
                review_reasons=[context.short_circuit_reason],
                quality_metrics=context.quality_metrics,
                quality_issues=context.quality_issues,
                quality_passed=False,
            )
            return result, True

        # Build full result from pipeline context
        # Convert text blocks back to TextBlock objects
        text_blocks = []
        for tb in context.text_blocks:
            if isinstance(tb, dict):
                text_blocks.append(TextBlock(
                    text=tb["text"],
                    confidence=tb["confidence"],
                    bounding_box=tb["bounding_box"],
                    page_number=tb.get("page_number", 1),
                    region_type=tb.get("region_type"),
                ))
            else:
                text_blocks.append(tb)

        # Build image quality metrics
        metrics = context.quality_metrics or {}
        image_quality = ImageQualityMetrics(
            blur_score=metrics.get("blur", 0.0),
            skew_angle=metrics.get("skew", 0.0),
            contrast_level=metrics.get("contrast", 0.0),
            glare_detected=metrics.get("glare", 0.0) > 0.05,
            crop_complete=metrics.get("crop", 1.0) >= 0.5,
            perspective_distortion=metrics.get("perspective", 0.0),
            needs_review=not context.quality_passed,
        )

        # Build preprocessing metadata
        applied = context.preprocessing_applied or []
        preprocessing_metadata = PreprocessingMetadata(
            grayscale_applied="grayscale" in applied,
            clahe_applied="clahe" in applied,
            denoising_applied="denoise" in applied,
            deskew_applied="deskew" in applied,
            deskew_angle=metrics.get("skew", 0.0) if "deskew" in applied else 0.0,
        )

        # Structure scoring
        primary_table = context.table_results[0] if context.table_results else None
        structure_score = self.structure_scorer.score(
            context.anchors, primary_table, context.layout_result
        )

        # Short-circuit when the pipeline failed to recover any usable structure.
        # Skip this check when force processing (user clicked "Process Anyway")
        missing_required = structure_score.details.get("missing_required", []) if structure_score.details else []
        regions_detected = structure_score.details.get("regions_detected", 0) if structure_score.details else 0
        if not skip_quality and structure_score.overall_score < 0.35 and regions_detected == 0 and len(missing_required) >= 2:
            context.short_circuited = True
            context.quality_passed = False
            context.quality_issues = (context.quality_issues or []) + [{
                "type": "structure",
                "severity": "critical",
                "value": structure_score.overall_score,
                "threshold": 0.35,
                "message": "Document structure could not be recovered reliably. Please upload a flatter, clearer image.",
                "correctable": False,
            }]
            context.short_circuit_reason = "Critical structure failure"
            logger.warning(
                "structure_quality_critical",
                job_id=job_id,
                overall_score=structure_score.overall_score,
                regions_detected=regions_detected,
                missing_required=missing_required,
            )

            result = EnhancedOCRResult(
                job_id=job_id,
                text="",
                confidence=0.0,
                structured_text="",
                text_blocks=text_blocks,
                tables=context.table_results,
                preprocessing=preprocessing_metadata,
                image_quality=image_quality,
                structure_quality_score=structure_score,
                validation_results=ValidationResult(passed=False, checks=[]),
                anchors=context.anchors,
                layout=context.layout_result,
                perspective_corrected="perspective_correction" in applied,
                needs_review=True,
                review_reasons=[context.short_circuit_reason],
                quality_metrics=context.quality_metrics,
                quality_issues=context.quality_issues,
                quality_passed=False,
            )

            if self.debug_enabled:
                try:
                    db = SessionLocal()
                    try:
                        self.debug_data_service.store_ocr_debug_data(
                            db=db,
                            job_id=job_id,
                            raw_ocr_result=context.ocr_result,
                            text_blocks=text_blocks,
                            layout_result=context.layout_result,
                            anchor_results=context.anchors,
                            table_results=context.table_results,
                            preprocessing_metadata=preprocessing_metadata,
                            image_quality_metrics=image_quality,
                            structure_quality_score=structure_score,
                            validation_results=ValidationResult(passed=False, checks=[]),
                            structured_text=context.structured_text,
                        )
                    finally:
                        db.close()
                except Exception as e:
                    logger.error("debug_data_storage_failed", job_id=job_id, error=str(e))

            return result, True

        # Validation
        validation_result = ValidationResult(passed=True, checks=[])
        if context.anchors or context.table_results:
            line_items, subtotal, tax, grand_total = self._extract_line_items_from_anchors(
                context.anchors, primary_table
            )
            validation_result = self.validation_checker.validate(
                line_items, subtotal, tax, grand_total
            )

        # Determine if review is needed
        needs_review, review_reasons = should_flag_for_review(
            image_quality, structure_score, validation_result, context.confidence
        )

        # Add quality issues to review reasons
        for issue in context.quality_issues:
            if issue["severity"] == "warning":
                review_reasons.append(issue["message"])

        result = EnhancedOCRResult(
            job_id=job_id,
            text=self._build_text_from_blocks(text_blocks),
            confidence=context.confidence,
            structured_text=context.structured_text,
            text_blocks=text_blocks,
            tables=context.table_results,
            preprocessing=preprocessing_metadata,
            image_quality=image_quality,
            structure_quality_score=structure_score,
            validation_results=validation_result,
            anchors=context.anchors,
            layout=context.layout_result,
            perspective_corrected="perspective_correction" in applied,
            needs_review=needs_review or not context.quality_passed,
            review_reasons=review_reasons,
            quality_metrics=context.quality_metrics,
            quality_issues=context.quality_issues,
            quality_passed=context.quality_passed,
        )

        # Store debug data if enabled
        if self.debug_enabled:
            try:
                db = SessionLocal()
                try:
                    self.debug_data_service.store_ocr_debug_data(
                        db=db,
                        job_id=job_id,
                        raw_ocr_result=context.ocr_result,
                        text_blocks=text_blocks,
                        layout_result=context.layout_result,
                        anchor_results=context.anchors,
                        table_results=context.table_results,
                        preprocessing_metadata=preprocessing_metadata,
                        image_quality_metrics=image_quality,
                        structure_quality_score=structure_score,
                        validation_results=validation_result,
                        structured_text=context.structured_text,
                    )
                finally:
                    db.close()
            except Exception as e:
                logger.error("debug_data_storage_failed", job_id=job_id, error=str(e))

        return result, False

    def perform_enhanced_ocr(self, file_content: bytes, job_id: str) -> EnhancedOCRResult:
        """Perform enhanced OCR with all preprocessing and analysis."""
        import tempfile
        import os
        from models import ImageQualityMetrics, PreprocessingMetadata, LayoutResult

        image = self._bytes_to_image(file_content)
        
        # Each step has its own independent toggle
        quality_assessment_enabled = getattr(settings, 'OCR_QUALITY_ASSESSMENT_ENABLED', True)
        image_preprocessing_enabled = getattr(settings, 'OCR_IMAGE_PREPROCESSING_ENABLED', True)
        layout_analysis_enabled = getattr(settings, 'OCR_LAYOUT_ANALYSIS_ENABLED', True)
        table_parsing_enabled = getattr(settings, 'OCR_TABLE_PARSING_ENABLED', True)
        anchor_extraction_enabled = getattr(settings, 'OCR_ANCHOR_EXTRACTION_ENABLED', True)
        validation_enabled = getattr(settings, 'OCR_VALIDATION_ENABLED', True)

        # Initialize defaults
        image_quality = None
        preprocessing_metadata = None
        perspective_corrected = False
        layout_result = None
        ocr_image = image

        # Quality assessment
        if quality_assessment_enabled:
            image_quality = self.quality_assessor.assess(image)
            logger.info("quality_assessed", job_id=job_id, blur_score=image_quality.blur_score)
        else:
            image_quality = ImageQualityMetrics(
                blur_score=0.0, skew_angle=0.0, contrast_level=0.0,
                glare_detected=False, crop_complete=True, perspective_distortion=0.0
            )

        # Image preprocessing (perspective correction, deskew, contrast enhancement)
        if image_preprocessing_enabled:
            corrected_image, perspective_corrected = self.perspective_corrector.correct(image)
            if perspective_corrected:
                logger.info("perspective_corrected", job_id=job_id)

            preprocessed_image, preprocessing_metadata = self.preprocessor.preprocess(corrected_image)
            logger.info("preprocessing_complete", job_id=job_id, deskew_applied=preprocessing_metadata.deskew_applied)
            ocr_image = preprocessed_image
        else:
            preprocessing_metadata = PreprocessingMetadata(
                grayscale_applied=False, clahe_applied=False,
                denoising_applied=False, deskew_applied=False, deskew_angle=0.0
            )

        # Layout analysis
        if layout_analysis_enabled:
            analysis_source = ocr_image if not image_preprocessing_enabled else image
            layout_result = self.layout_analyzer.analyze(analysis_source if len(analysis_source.shape) == 3 else image)
            logger.info("layout_analyzed", job_id=job_id, regions=len(layout_result.regions))
        else:
            layout_result = LayoutResult(regions=[], tables=[])

        # Run PaddleOCR on the image
        with tempfile.NamedTemporaryFile(delete=False, suffix='.png') as tmp_file:
            cv2.imwrite(tmp_file.name, ocr_image)
            tmp_path = tmp_file.name

        try:
            ocr_result = self.ocr.ocr(tmp_path, cls=True)
        finally:
            os.unlink(tmp_path)

        text_blocks = self._extract_text_blocks(ocr_result, layout_result)
        confidences = [b.confidence for b in text_blocks]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        if avg_confidence < settings.OCR_CONFIDENCE_WARN_THRESHOLD:
            logger.warning("low_ocr_confidence", job_id=job_id, confidence=avg_confidence)

        # Initialize results
        anchors = {}
        table_results = []
        structure_score = None
        validation_result = None

        # Anchor extraction (independent)
        if anchor_extraction_enabled:
            anchors = self.anchor_extractor.extract(text_blocks)
            logger.info("anchors_extracted", job_id=job_id, found=list(anchors.keys()))

        # Table parsing (independent)
        if table_parsing_enabled:
            # Table parsing requires layout analysis for reliable detection
            if layout_analysis_enabled and layout_result and layout_result.regions:
                ppstructure_tables = layout_result.tables if layout_result else []
                
                for region in layout_result.regions:
                    if region.type == "table":
                        # Find matching PPStructure table with cell data
                        matching_ppstructure = None
                        for ppt in ppstructure_tables:
                            if ppt.cells and self._bboxes_overlap(region.bounding_box, ppt.bounding_box):
                                matching_ppstructure = ppt
                                break
                        
                        if matching_ppstructure and matching_ppstructure.cells:
                            table_result = self.table_parser.parse_with_ppstructure_cells(
                                matching_ppstructure, text_blocks
                            )
                            logger.info(
                                "table_parsed_with_ppstructure",
                                job_id=job_id,
                                rows=table_result.num_rows,
                                cols=table_result.num_cols
                            )
                        else:
                            table_result = self.table_parser.parse(region.bounding_box, text_blocks)
                            logger.info(
                                "table_parsed_with_clustering",
                                job_id=job_id,
                                rows=table_result.num_rows,
                                cols=table_result.num_cols
                            )
                        
                        if table_result.num_rows > 0:
                            table_results.append(table_result)
            else:
                # Table parsing requires layout analysis - skip if not enabled
                logger.info(
                    "table_parsing_skipped",
                    job_id=job_id,
                    reason="layout_analysis_disabled"
                )

        # Structure scoring (requires anchors and tables)
        if anchor_extraction_enabled or table_parsing_enabled:
            primary_table = table_results[0] if table_results else None
            structure_score = self.structure_scorer.score(anchors, primary_table, layout_result)
            logger.info("structure_scored", job_id=job_id, score=structure_score.overall_score)
        else:
            from models import StructureQualityScore
            structure_score = StructureQualityScore(
                overall_score=0.0, anchor_coverage=0.0,
                table_coherence=0.0, spatial_consistency=0.0,
                needs_review=False
            )

        # Validation (requires anchors and tables)
        if validation_enabled and (anchor_extraction_enabled or table_parsing_enabled):
            primary_table = table_results[0] if table_results else None
            line_items, subtotal, tax, grand_total = self._extract_line_items_from_anchors(anchors, primary_table)
            validation_result = self.validation_checker.validate(line_items, subtotal, tax, grand_total)
            logger.info("validation_complete", job_id=job_id, passed=validation_result.passed)
        else:
            from models import ValidationResult
            validation_result = ValidationResult(passed=True, checks=[])

        needs_review, review_reasons = should_flag_for_review(
            image_quality, structure_score, validation_result, avg_confidence
        ) if quality_assessment_enabled else (False, [])

        # Build structured text using table layout if available
        if table_parsing_enabled and table_results:
            structured_text = self.structured_text_builder.build(
                text_blocks, table_results, layout_result, anchors
            )
        else:
            structured_text = self._build_text_from_blocks(text_blocks)
        
        # Keep legacy flattened text for backward compatibility
        legacy_text = self._build_text_from_blocks(text_blocks)

        # Store debug data if enabled
        if self.debug_enabled:
            try:
                db = SessionLocal()
                try:
                    self.debug_data_service.store_ocr_debug_data(
                        db=db,
                        job_id=job_id,
                        raw_ocr_result=ocr_result,
                        text_blocks=text_blocks,
                        layout_result=layout_result,
                        anchor_results=anchors,
                        table_results=table_results,
                        preprocessing_metadata=preprocessing_metadata,
                        image_quality_metrics=image_quality,
                        structure_quality_score=structure_score,
                        validation_results=validation_result,
                        structured_text=structured_text
                    )
                finally:
                    db.close()
            except Exception as e:
                logger.error("debug_data_storage_failed", job_id=job_id, error=str(e))

        return EnhancedOCRResult(
            job_id=job_id, text=legacy_text, confidence=avg_confidence,
            structured_text=structured_text,
            text_blocks=text_blocks, tables=table_results, preprocessing=preprocessing_metadata,
            image_quality=image_quality, structure_quality_score=structure_score,
            validation_results=validation_result, anchors=anchors, layout=layout_result,
            perspective_corrected=perspective_corrected, needs_review=needs_review,
            review_reasons=review_reasons
        )


    def update_job_status(
        self,
        job_id: str,
        status: str,
        error_message: str = None,
        quality_metrics: Dict = None,
        quality_issues: List = None,
        quality_passed: bool = None,
        short_circuited: bool = None,
    ):
        """Update job status in database."""
        db = SessionLocal()
        try:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.status = status
                if error_message:
                    job.error_message = error_message
                # Store quality data in job columns
                if quality_metrics is not None:
                    job.quality_metrics = quality_metrics
                if quality_issues is not None:
                    job.quality_issues = quality_issues
                if quality_passed is not None:
                    job.quality_passed = quality_passed
                if short_circuited is not None:
                    job.short_circuited = short_circuited
                db.commit()
                logger.info("job_status_updated", job_id=job_id, status=status)
        finally:
            db.close()

    def _get_file_extension(self, s3_key: str) -> str:
        """Extract file extension from S3 key."""
        import os
        _, ext = os.path.splitext(s3_key)
        return ext.lower() if ext else '.png'

    def process_message(self, message_id: str, message_data: dict):
        """Process a single message from the stream."""
        job_id = message_data.get("job_id")
        s3_key = message_data.get("s3_key")
        force_process = message_data.get("force_process", "false") == "true"
        max_retries = 3
        retry_delays = [1, 2, 4]

        for attempt in range(max_retries):
            try:
                logger.info("processing_job", job_id=job_id, s3_key=s3_key, attempt=attempt + 1, force_process=force_process)
                self.update_job_status(job_id, "processing")
                file_content = self.download_file(s3_key)

                # Use pipeline if enabled, otherwise fall back to legacy method
                if self.pipeline_enabled:
                    result, short_circuited = self.perform_pipeline_ocr(file_content, job_id, skip_quality=force_process)

                    if short_circuited and not force_process:
                        # Quality failure - update status with quality data
                        self.update_job_status(
                            job_id,
                            "quality_failed",
                            error_message=result.review_reasons[0] if result.review_reasons else "Quality check failed",
                            quality_metrics=result.quality_metrics,
                            quality_issues=result.quality_issues,
                            quality_passed=False,
                            short_circuited=True,
                        )
                        self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
                        logger.info(
                            "job_quality_failed",
                            job_id=job_id,
                            reason=result.review_reasons[0] if result.review_reasons else "Unknown"
                        )
                        return

                    # Success - update with quality data
                    self.update_job_status(
                        job_id,
                        "ocr_complete",
                        quality_metrics=result.quality_metrics,
                        quality_issues=result.quality_issues,
                        quality_passed=result.quality_passed,
                        short_circuited=False,
                    )
                else:
                    result = self.perform_enhanced_ocr(file_content, job_id)
                    self.update_job_status(job_id, "ocr_complete")

                redis_data = result.to_redis_dict()
                self.redis_client.xadd("invoice:ocr_results", redis_data)
                self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
                logger.info("job_processed_successfully", job_id=job_id, confidence=result.confidence, needs_review=result.needs_review)
                return
            except Exception as e:
                logger.error("job_processing_failed", job_id=job_id, attempt=attempt + 1, error=str(e))
                if attempt < max_retries - 1:
                    time.sleep(retry_delays[attempt])
                else:
                    self.update_job_status(job_id, "failed", f"OCR processing failed after {max_retries} attempts: {str(e)}")
                    self.redis_client.xack(self.stream_name, self.consumer_group, message_id)

    def run(self):
        """Start consuming messages from Redis Stream."""
        logger.info("worker_started", worker=settings.WORKER_NAME, stream=self.stream_name)
        while True:
            try:
                messages = self.redis_client.xreadgroup(
                    self.consumer_group, self.consumer_name,
                    {self.stream_name: ">"}, count=1, block=1000
                )
                if messages:
                    for stream_name, stream_messages in messages:
                        for message_id, message_data in stream_messages:
                            self.process_message(message_id, message_data)
                time.sleep(0.1)
            except Exception as e:
                logger.error("worker_error", error=str(e))
                time.sleep(5)


if __name__ == "__main__":
    worker = OCRWorker()
    worker.run()
