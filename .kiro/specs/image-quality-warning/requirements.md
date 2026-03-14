# Requirements Document

## Introduction

This feature adds quality-aware processing to the OCR pipeline with smart short-circuiting for catastrophic failures. Quality assessment runs once in the OCR worker, ordered from cheapest/highest-signal checks to more expensive ones. The system must not ask the user about image quality in multiple places. The user receives a single quality outcome after OCR worker processing completes: either processing continues normally, processing completes with a warning, or the job ends early with a re-upload request for an unrecoverable image.

## Glossary

- **OCR_Worker**: The background worker that processes invoice images through the OCR pipeline
- **Pipeline**: A sequence of processing stages (quality, preprocessing, OCR, post-processing) that execute in order
- **Quality_Assessment**: The stage that evaluates image quality metrics (blur, contrast, skew, glare, etc.)
- **Short_Circuit**: Early termination of the pipeline when a critical, uncorrectable quality failure is detected
- **Catastrophic_Failure**: An unrecoverable image-quality condition that should stop OCR processing immediately and trigger a re-upload request
- **Blur_Score**: A numeric value from Laplacian variance analysis; higher values indicate sharper images
- **Critical_Threshold**: The quality level below which processing should stop (image is unusable)
- **Warning_Threshold**: The quality level below which a warning is shown but processing continues
- **Correctable_Issue**: A quality problem (like skew or perspective) that can be automatically fixed by preprocessing

## Requirements

### Requirement 1: Single Quality Assessment

**User Story:** As a system operator, I want quality assessment to run exactly once per image, so that processing is efficient without redundant computation.

#### Acceptance Criteria

1. THE OCR_Worker SHALL perform quality assessment exactly once per job during the quality stage.
2. THE OCR_Worker SHALL store the computed quality metrics in a shared job context so later stages reuse the same results instead of recomputing them.
3. THE OCR_Worker SHALL persist quality metrics and quality outcome metadata with the job record after assessment completes or short-circuits.
4. THE OCR_Worker SHALL not recompute a metric that has already been computed for the current image within the same job execution.

### Requirement 2: Ordered Quality Checks with Short-Circuit

**User Story:** As a system operator, I want quality checks ordered by cost and signal, so that critical failures are detected quickly without wasting resources on expensive checks.

#### Acceptance Criteria

1. THE Quality_Assessment stage SHALL execute checks in order: blur, contrast, glare, crop, skew, perspective.
2. THE OCR_Worker SHALL short-circuit only for catastrophic failures that are both severe and not recoverable by preprocessing.
3. WHEN a blur score falls below the catastrophic threshold (default: 30), THE OCR_Worker SHALL short-circuit the pipeline immediately.
4. WHEN glare ratio exceeds the catastrophic threshold (default: 20%), THE OCR_Worker SHALL short-circuit the pipeline immediately.
5. WHEN crop completeness indicates the document is materially cut off, THE OCR_Worker SHALL short-circuit the pipeline immediately.
6. WHEN a quality issue is potentially correctable by preprocessing, including low contrast, skew, or perspective distortion, THE OCR_Worker SHALL continue processing without short-circuit.
7. THE OCR_Worker SHALL log the short-circuit reason when pipeline terminates early.
8. THE OCR_Worker SHALL retain all metrics already computed before short-circuiting and include them in the job metadata.

### Requirement 3: Single User-Facing Quality Decision

**User Story:** As a user, I want the system to communicate image-quality problems only once, so that I receive one clear instruction instead of conflicting prompts.

#### Acceptance Criteria

1. THE system SHALL make the user-facing quality decision only after the OCR_Worker quality stage has finished or short-circuited.
2. THE Upload_Service and Frontend upload flow SHALL NOT display a separate user-facing image-quality warning before OCR worker processing.
3. WHEN OCR processing completes with non-catastrophic quality issues, THE Job_Service SHALL return a single warning outcome with quality metrics and issues in the job response.
4. WHEN the OCR pipeline short-circuits for a catastrophic failure, THE Job_Service SHALL return a single re-upload outcome with the failure reason and available metrics.
5. THE Frontend SHALL display exactly one quality message per job result view: either no message, a warning message, or a re-upload request.
6. THE Frontend SHALL show each reported quality issue with its measured value, threshold, severity, and human-readable message.

### Requirement 4: Re-upload Capability

**User Story:** As a user, I want to re-upload a better image for a job with quality issues, so that I can improve OCR accuracy without creating a new job.

#### Acceptance Criteria

1. THE Job_Service SHALL provide an endpoint to reprocess a job with a new image file.
2. WHEN a user reprocesses a job, THE Upload_Service SHALL delete the old file from storage.
3. WHEN a user reprocesses a job, THE Job_Service SHALL reset the job status to "pending" and queue it for processing.
4. THE Frontend SHALL provide a "Re-upload" action when the job outcome is a catastrophic quality failure.
5. THE Frontend MAY provide a "Re-upload" action for warning outcomes, but it SHALL NOT require the user to re-upload unless the outcome is catastrophic.

### Requirement 5: Modular Pipeline Architecture

**User Story:** As a developer, I want the OCR preprocessing pipeline to be modular and configurable, so that stages can be enabled/disabled and new stages can be added easily.

#### Acceptance Criteria

1. THE OCR_Worker SHALL implement processing as a pipeline of discrete stages.
2. THE Pipeline SHALL pass a shared context object through all stages.
3. WHEN a stage is disabled via configuration, THE Pipeline SHALL skip that stage without error.
4. THE Pipeline SHALL support short-circuit signals from any stage to terminate early.
5. THE Pipeline SHALL log stage entry, completion, and skip events for observability.

### Requirement 6: Configurable Quality Thresholds

**User Story:** As an administrator, I want to configure quality thresholds via environment variables, so that I can tune sensitivity based on OCR accuracy requirements.

#### Acceptance Criteria

1. THE OCR_Worker SHALL read quality thresholds from environment variables.
2. THE OCR_Worker SHALL use default thresholds when environment variables are not set.
3. THE OCR_Worker SHALL support separate warning and catastrophic thresholds for blur, contrast, and glare.
4. THE OCR_Worker SHALL support configurable catastrophic thresholds for crop completeness.
5. THE OCR_Worker SHALL apply threshold changes on worker restart.

### Requirement 7: Conditional Preprocessing

**User Story:** As a system operator, I want preprocessing corrections to apply only when needed, so that processing time is minimized for good-quality images.

#### Acceptance Criteria

1. WHEN skew angle exceeds 2 degrees, THE Preprocessing stage SHALL apply deskew correction.
2. WHEN perspective distortion exceeds 5 degrees, THE Preprocessing stage SHALL apply perspective correction.
3. WHEN contrast level is below 40, THE Preprocessing stage SHALL apply CLAHE enhancement.
4. WHILE quality metrics indicate no issues, THE Preprocessing stage SHALL skip all corrections.
5. THE Preprocessing stage SHALL record which corrections were applied in the job metadata.
