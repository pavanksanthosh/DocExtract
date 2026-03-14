# Implementation Plan

- [x] 1. Create pipeline base infrastructure
  - [x] 1.1 Create pipeline directory structure and base classes
    - Create `workers/ocr/pipeline/` directory
    - Implement `base.py` with `StageResult` enum, `PipelineContext` dataclass, `PipelineStage` ABC, and `Pipeline` orchestrator
    - Implement `config.py` with pipeline configuration loading from environment variables
    - _Requirements: 5.1, 5.2, 5.4, 5.5_

  - [x] 1.2 Create pipeline configuration in OCR worker config
    - Add new environment variables for pipeline toggles and quality thresholds
    - Add catastrophic thresholds for blur, glare, and crop
    - Add warning thresholds for all quality metrics
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

- [x] 2. Implement Quality Assessment Stage
  - [x] 2.1 Create quality stage with ordered checks
    - Implement `quality.py` with `QualityCheck` dataclass and `QualityStage` class
    - Implement checks in order: blur, contrast, glare, crop, skew, perspective
    - Store all computed metrics in `context.quality_metrics`
    - _Requirements: 1.1, 1.2, 2.1_

  - [x] 2.2 Implement short-circuit logic for catastrophic failures
    - Short-circuit on blur < catastrophic threshold (uncorrectable)
    - Short-circuit on glare > catastrophic threshold (uncorrectable)
    - Short-circuit on crop < catastrophic threshold (document cut off)
    - Continue processing for correctable issues (contrast, skew, perspective)
    - Retain all metrics computed before short-circuit
    - _Requirements: 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8_

  - [x] 2.3 Write unit tests for quality stage
    - Test each quality check function
    - Test short-circuit logic with various threshold combinations
    - Test metrics storage in context
    - _Requirements: 2.1, 2.2_

- [x] 3. Implement Preprocessing Stage
  - [x] 3.1 Create preprocessing stage that reads metrics from context
    - Implement `preprocessing.py` with `PreprocessingStage` class
    - Read metrics from `context.quality_metrics` (no recomputation)
    - Apply deskew if skew > 2 degrees using stored skew value
    - Apply perspective correction if perspective > 5 degrees
    - Apply CLAHE if contrast < 40
    - Record applied corrections in `context.preprocessing_applied`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [x] 3.2 Write unit tests for preprocessing stage
    - Test conditional application based on metrics
    - Test that no metrics are recomputed
    - _Requirements: 7.4, 7.5_

- [x] 4. Implement OCR and Post-processing Stages
  - [x] 4.1 Create OCR execution stage
    - Implement `ocr.py` with `OCRStage` class
    - Use `context.preprocessed_image` if available, else `context.image`
    - Store results in `context.ocr_result`, `context.text_blocks`, `context.confidence`
    - _Requirements: 5.1, 5.2_

  - [x] 4.2 Create post-processing stage
    - Implement `postprocessing.py` with `PostProcessingStage` class
    - Run layout analysis, table parsing, structured text building
    - Store results in context
    - _Requirements: 5.1, 5.2_

- [x] 5. Integrate pipeline into OCR worker
  - [x] 5.1 Refactor OCR worker to use pipeline
    - Replace scattered preprocessing logic with pipeline execution
    - Initialize pipeline with configured stages
    - Handle short-circuit results appropriately
    - _Requirements: 1.1, 1.4, 5.1, 5.3_

  - [x] 5.2 Update job status handling for quality outcomes
    - Set status to `quality_failed` on catastrophic short-circuit
    - Include quality metrics and issues in job update
    - Push quality report to results stream
    - _Requirements: 1.3, 3.1, 3.3, 3.4_

  - [x] 5.3 Write integration tests for full pipeline
    - Test complete pipeline with good quality image
    - Test short-circuit behavior with catastrophic blur
    - Test warning generation with correctable issues
    - _Requirements: 1.1, 2.2_

- [x] 6. Update Job Service API
  - [x] 6.1 Add quality fields to job response
    - Include `quality` object with `passed`, `metrics`, `issues`, `short_circuited`
    - Return quality data in job status endpoint
    - _Requirements: 3.2, 3.3, 3.6_

  - [x] 6.2 Implement reprocess endpoint
    - Create `POST /v1/jobs/{job_id}/reprocess` endpoint
    - Accept new file upload
    - Delete old file from MinIO
    - Reset job status to pending and requeue
    - _Requirements: 4.1, 4.2, 4.3_

- [x] 7. Update database schema
  - [x] 7.1 Add quality columns to jobs table
    - Add `quality_metrics` JSONB column
    - Add `quality_issues` JSONB column
    - Add `quality_passed` BOOLEAN column
    - Add `short_circuited` BOOLEAN column
    - Create index on `quality_passed` for monitoring
    - _Requirements: 1.3, 3.3_

- [x] 8. Implement Frontend quality UI
  - [x] 8.1 Create QualityWarningBanner component
    - Display quality issues with severity, value, threshold, message
    - Show collapsible details
    - Include re-upload button for catastrophic failures
    - Optional re-upload for warnings
    - _Requirements: 3.5, 3.6, 4.4, 4.5_

  - [x] 8.2 Integrate quality banner into job results view
    - Show banner above results when quality issues exist
    - Show failure view with re-upload for catastrophic failures
    - Ensure single quality message per job (no duplicate prompts)
    - _Requirements: 3.2, 3.5, 4.4_

  - [x] 8.3 Implement re-upload flow
    - Handle re-upload button click
    - Call reprocess endpoint with new file
    - Show processing state after re-upload
    - _Requirements: 4.4, 4.5_
