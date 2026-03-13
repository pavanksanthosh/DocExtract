"""Service for storing and retrieving OCR debug data."""
import json
import structlog
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from dataclasses import asdict

from sqlalchemy.orm import Session

from shared.database.models import OCRDebugData, Job
from models import NumpyJSONEncoder

logger = structlog.get_logger()


class DebugDataService:
    """Service for storing and retrieving OCR pipeline debug data."""

    def _serialize_to_json(self, obj: Any) -> Optional[str]:
        """Safely serialize object to JSON string."""
        if obj is None:
            return None
        try:
            if hasattr(obj, '__dataclass_fields__'):
                return json.dumps(asdict(obj), cls=NumpyJSONEncoder)
            return json.dumps(obj, cls=NumpyJSONEncoder)
        except Exception as e:
            logger.warning("json_serialization_failed", error=str(e))
            return None

    def _serialize_text_blocks(self, text_blocks: List) -> Optional[str]:
        """Serialize text blocks to JSON."""
        if not text_blocks:
            return None
        try:
            return json.dumps([
                {
                    "text": b.text,
                    "confidence": b.confidence,
                    "bounding_box": b.bounding_box,
                    "page_number": b.page_number,
                    "region_type": b.region_type
                }
                for b in text_blocks
            ], cls=NumpyJSONEncoder)
        except Exception as e:
            logger.warning("text_blocks_serialization_failed", error=str(e))
            return None

    def _serialize_layout_result(self, layout_result) -> Optional[str]:
        """Serialize layout result to JSON."""
        if not layout_result:
            return None
        try:
            return json.dumps({
                "regions": [
                    {
                        "type": r.type,
                        "bounding_box": r.bounding_box,
                        "confidence": r.confidence
                    }
                    for r in layout_result.regions
                ],
                "tables": [
                    {
                        "bounding_box": t.bounding_box,
                        "cells": [
                            {
                                "row": c.row,
                                "col": c.col,
                                "bounding_box": c.bounding_box
                            }
                            for c in (t.cells or [])
                        ]
                    }
                    for t in (layout_result.tables or [])
                ]
            }, cls=NumpyJSONEncoder)
        except Exception as e:
            logger.warning("layout_result_serialization_failed", error=str(e))
            return None

    def _serialize_anchor_results(self, anchors: Dict) -> Optional[str]:
        """Serialize anchor results to JSON."""
        if not anchors:
            return None
        try:
            return json.dumps({
                field_name: {
                    "field_name": match.field_name,
                    "anchor_text": match.anchor_text,
                    "value_text": match.value_text,
                    "confidence": match.confidence,
                    "anchor_box": match.anchor_box,
                    "value_box": match.value_box
                }
                for field_name, match in anchors.items()
            }, cls=NumpyJSONEncoder)
        except Exception as e:
            logger.warning("anchor_results_serialization_failed", error=str(e))
            return None

    def _serialize_table_results(self, tables: List) -> Optional[str]:
        """Serialize table results to JSON."""
        if not tables:
            return None
        try:
            return json.dumps([
                {
                    "headers": t.headers,
                    "num_rows": t.num_rows,
                    "num_cols": t.num_cols,
                    "bounding_box": t.bounding_box,
                    "rows": [
                        {
                            "row_index": row.row_index,
                            "y_position": row.y_position,
                            "cells": [
                                {
                                    "row": cell.row,
                                    "col": cell.col,
                                    "text": cell.text,
                                    "bounding_box": cell.bounding_box,
                                    "confidence": cell.confidence
                                }
                                for cell in row.cells
                            ]
                        }
                        for row in t.rows
                    ]
                }
                for t in tables
            ], cls=NumpyJSONEncoder)
        except Exception as e:
            logger.warning("table_results_serialization_failed", error=str(e))
            return None

    def _serialize_validation_results(self, validation) -> Optional[str]:
        """Serialize validation results to JSON."""
        if not validation:
            return None
        try:
            return json.dumps({
                "passed": validation.passed,
                "checks": [
                    {
                        "name": c.name,
                        "passed": c.passed,
                        "expected": c.expected,
                        "actual": c.actual,
                        "message": c.message
                    }
                    for c in validation.checks
                ]
            }, cls=NumpyJSONEncoder)
        except Exception as e:
            logger.warning("validation_results_serialization_failed", error=str(e))
            return None

    def store_ocr_debug_data(
        self,
        db: Session,
        job_id: str,
        raw_ocr_result: list,
        text_blocks: List,
        layout_result,
        anchor_results: Dict,
        table_results: List,
        preprocessing_metadata,
        image_quality_metrics,
        structure_quality_score,
        validation_results,
        structured_text: str
    ) -> Optional[int]:
        """
        Store all OCR pipeline stage outputs for debugging.

        Args:
            db: Database session
            job_id: Job UUID string
            raw_ocr_result: Direct output from PaddleOCR
            text_blocks: Converted TextBlock list
            layout_result: PPStructure layout analysis output
            anchor_results: Anchor extraction results
            table_results: Parsed table structures
            preprocessing_metadata: Applied preprocessing operations
            image_quality_metrics: Quality assessment results
            structure_quality_score: Structure scoring results
            validation_results: Validation check results
            structured_text: Final structured text for LLM

        Returns:
            Debug data record ID if successful, None otherwise
        """
        try:
            # Find the job by job_id string
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if not job:
                logger.warning("job_not_found_for_debug_data", job_id=job_id)
                return None

            debug_data = OCRDebugData(
                job_id=job.id,
                raw_ocr_result=raw_ocr_result,
                text_blocks=json.loads(self._serialize_text_blocks(text_blocks) or "null"),
                layout_result=json.loads(self._serialize_layout_result(layout_result) or "null"),
                anchor_results=json.loads(self._serialize_anchor_results(anchor_results) or "null"),
                table_results=json.loads(self._serialize_table_results(table_results) or "null"),
                preprocessing_metadata=json.loads(self._serialize_to_json(preprocessing_metadata) or "null"),
                image_quality_metrics=json.loads(self._serialize_to_json(image_quality_metrics) or "null"),
                structure_quality_score=json.loads(self._serialize_to_json(structure_quality_score) or "null"),
                validation_results=json.loads(self._serialize_validation_results(validation_results) or "null"),
                structured_text=structured_text,
                created_at=datetime.utcnow()
            )

            db.add(debug_data)
            db.commit()
            db.refresh(debug_data)

            logger.info("ocr_debug_data_stored", job_id=job_id, debug_id=debug_data.id)
            return debug_data.id

        except Exception as e:
            logger.error("ocr_debug_data_storage_failed", job_id=job_id, error=str(e))
            db.rollback()
            return None

    def store_llm_debug_data(
        self,
        db: Session,
        job_id: str,
        llm_prompt: str,
        llm_raw_response: str,
        llm_parsed_result: Dict,
        llm_merged_result: Dict
    ) -> bool:
        """
        Store LLM processing outputs for debugging.

        Updates existing debug record for the job.

        Args:
            db: Database session
            job_id: Job UUID string
            llm_prompt: Full prompt sent to LLM
            llm_raw_response: Raw text response from LLM
            llm_parsed_result: Parsed JSON extraction
            llm_merged_result: After merging with anchor extractions

        Returns:
            True if successful, False otherwise
        """
        try:
            # Find the job by job_id string
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if not job:
                logger.warning("job_not_found_for_llm_debug_data", job_id=job_id)
                return False

            # Find existing debug data record
            debug_data = db.query(OCRDebugData).filter(
                OCRDebugData.job_id == job.id
            ).first()

            if not debug_data:
                # Create new record if OCR debug data wasn't stored
                debug_data = OCRDebugData(
                    job_id=job.id,
                    created_at=datetime.utcnow()
                )
                db.add(debug_data)

            # Update LLM fields
            debug_data.llm_prompt = llm_prompt
            debug_data.llm_raw_response = llm_raw_response
            debug_data.llm_parsed_result = llm_parsed_result
            debug_data.llm_merged_result = llm_merged_result

            db.commit()

            logger.info("llm_debug_data_stored", job_id=job_id)
            return True

        except Exception as e:
            logger.error("llm_debug_data_storage_failed", job_id=job_id, error=str(e))
            db.rollback()
            return False

    def get_debug_data(self, db: Session, job_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve debug data for a specific job.

        Args:
            db: Database session
            job_id: Job UUID string

        Returns:
            Dictionary with all debug data or None if not found
        """
        try:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if not job:
                return None

            debug_data = db.query(OCRDebugData).filter(
                OCRDebugData.job_id == job.id
            ).first()

            if not debug_data:
                return None

            return {
                "job_id": job_id,
                "created_at": debug_data.created_at.isoformat() if debug_data.created_at else None,
                "stages": {
                    "raw_ocr_result": debug_data.raw_ocr_result,
                    "text_blocks": debug_data.text_blocks,
                    "layout_result": debug_data.layout_result,
                    "anchor_results": debug_data.anchor_results,
                    "table_results": debug_data.table_results,
                    "preprocessing_metadata": debug_data.preprocessing_metadata,
                    "image_quality_metrics": debug_data.image_quality_metrics,
                    "structure_quality_score": debug_data.structure_quality_score,
                    "validation_results": debug_data.validation_results,
                    "structured_text": debug_data.structured_text,
                    "llm_prompt": debug_data.llm_prompt,
                    "llm_raw_response": debug_data.llm_raw_response,
                    "llm_parsed_result": debug_data.llm_parsed_result,
                    "llm_merged_result": debug_data.llm_merged_result
                }
            }

        except Exception as e:
            logger.error("get_debug_data_failed", job_id=job_id, error=str(e))
            return None

    def get_debug_data_by_stage(
        self,
        db: Session,
        job_id: str,
        stage: str
    ) -> Optional[Any]:
        """
        Retrieve specific stage output for a job.

        Args:
            db: Database session
            job_id: Job UUID string
            stage: Stage name (e.g., 'raw_ocr_result', 'text_blocks')

        Returns:
            Stage data or None if not found
        """
        valid_stages = [
            "raw_ocr_result", "text_blocks", "layout_result", "anchor_results",
            "table_results", "preprocessing_metadata", "image_quality_metrics",
            "structure_quality_score", "validation_results", "structured_text",
            "llm_prompt", "llm_raw_response", "llm_parsed_result", "llm_merged_result"
        ]

        if stage not in valid_stages:
            logger.warning("invalid_debug_stage", stage=stage)
            return None

        debug_data = self.get_debug_data(db, job_id)
        if not debug_data:
            return None

        return debug_data["stages"].get(stage)

    def cleanup_old_debug_data(self, db: Session, retention_days: int) -> int:
        """
        Delete debug data older than retention period.

        Args:
            db: Database session
            retention_days: Number of days to retain debug data

        Returns:
            Number of records deleted
        """
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=retention_days)

            deleted_count = db.query(OCRDebugData).filter(
                OCRDebugData.created_at < cutoff_date
            ).delete(synchronize_session=False)

            db.commit()

            logger.info(
                "debug_data_cleanup_complete",
                deleted_count=deleted_count,
                retention_days=retention_days
            )
            return deleted_count

        except Exception as e:
            logger.error("debug_data_cleanup_failed", error=str(e))
            db.rollback()
            return 0
