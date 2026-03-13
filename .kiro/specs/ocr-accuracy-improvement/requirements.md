# Requirements Document

## Introduction

This feature improves invoice extraction accuracy for CPU-only processing by enhancing image preprocessing, layout-aware OCR, and structured data preparation for LLM-based extraction. The goal is to improve structured field extraction reliability for photographed and scanned invoices, especially where table layout and totals are currently misread even when OCR confidence is high.

The second phase of this feature shifts to an LLM-first hybrid extraction architecture where:
- PaddleOCR blocks are the authoritative source of text and positions
- PPStructure layout analysis is treated as a proposal to be verified, not truth
- All field extraction is performed by the LLM using structured OCR input
- Rule-based/keyword extraction is removed entirely
- Spatial analysis and validation act as soft constraints, not hard rules

## Glossary

- **OCR_Worker**: The Python service that processes invoice images from the Redis queue and extracts text using PaddleOCR
- **Image_Preprocessing**: Image enhancement operations applied before OCR to improve text detection
- **Perspective_Correction**: Geometric correction of camera-captured invoices using detected page boundaries
- **Layout_Metadata**: OCR block coordinates and related structural information
- **Structure_Quality_Score**: Quality score based on layout and extraction consistency, not only OCR confidence
- **PPStructure**: PaddleOCR's layout analysis module for detecting tables, text regions, and document structure
- **PaddleOCR**: The OCR engine used for text detection and recognition
- **Validation_Check**: Arithmetic or logical consistency check on extracted invoice fields (e.g., line items sum to subtotal)
- **Debug_Data**: Intermediate outputs from each OCR processing stage stored for troubleshooting
- **OCR_Debug_Table**: Database table storing debug data linked to jobs
- **Totals_Section**: The distinct region containing subtotal, tax, and grand total, separate from line-item table
- **Line_Item_Table**: The table region containing individual invoice items with description, quantity, price, and amount
- **Validation_Feedback**: Using validation failures to trigger LLM re-extraction with hints rather than immediate rejection
- **LLM_First_Extraction**: Architecture where the LLM performs all field extraction using structured OCR input
- **Structured_OCR_Input**: OCR blocks organized by region with spatial relationships preserved for LLM consumption
- **Soft_Constraint**: Validation or spatial rules that inform confidence scores rather than reject results

## Requirements

### Requirement 1: Perspective Correction

**User Story:** As a platform operator, I want perspective distortion corrected before OCR, so that photographed invoices are easier to read accurately.

#### Acceptance Criteria

1. WHEN a camera-captured invoice image is received, THE OCR_Worker SHALL detect document boundaries where possible.
2. WHEN page edges are not rectangular, THE OCR_Worker SHALL apply four-point perspective correction before OCR.
3. THE OCR_Worker SHALL run perspective correction before OCR and before downstream layout parsing.
4. THE OCR_Worker SHALL record whether perspective correction was applied in OCR job metadata.

### Requirement 2: Image Quality Assessment

**User Story:** As a platform operator, I want image quality measured before OCR, so that poor-quality invoices can be flagged for review.

#### Acceptance Criteria

1. BEFORE OCR begins, THE OCR_Worker SHALL compute image quality metrics including:
   - blur score
   - skew or tilt angle
   - contrast level
   - glare or overexposure detection
   - crop completeness
   - perspective distortion estimate
2. THE OCR_Worker SHALL store computed quality metrics in OCR job metadata or OCR result metadata.
3. WHEN image quality is below configured thresholds, THE OCR_Worker SHALL flag the job for manual review.

### Requirement 3: Multiple Preprocessing Modes [DEFERRED]

**User Story:** As a platform operator, I want multiple preprocessing strategies, so that difficult invoices can be retried with stronger enhancement.

**Status:** Deferred - Will be implemented in a future iteration.

#### Acceptance Criteria

1. THE OCR_Worker SHALL support at least two preprocessing modes.
2. Mode A (Soft enhancement) SHALL include:
   - grayscale conversion
   - CLAHE or equivalent local contrast enhancement
   - light denoising
   - deskew correction
3. Mode B (Aggressive enhancement) SHALL include:
   - grayscale conversion
   - denoising
   - adaptive thresholding or binarization
   - dilation
4. THE OCR_Worker SHALL use Mode A by default.
5. WHEN extraction fails or structure quality is insufficient, THE OCR_Worker SHALL retry using Mode B as fallback.
6. THE OCR_Worker SHALL record the preprocessing mode used for each OCR pass.

### Requirement 4: Layout-Aware Text Extraction

**User Story:** As a platform operator, I want OCR output to preserve layout and table structure, so that invoice fields and line items remain spatially meaningful.

#### Acceptance Criteria

1. WHEN processing an invoice image, THE OCR_Worker SHALL preserve OCR block-level spatial information.
2. EACH OCR block SHALL include:
   - text
   - confidence
   - bounding_box
   - page_number
3. WHEN multiple document regions exist, THE OCR_Worker SHALL distinguish at minimum:
   - header
   - table or line-item region
   - totals section
   - footer or miscellaneous section
4. WHEN table regions are detected, THE OCR_Worker SHALL preserve row and column relationships for downstream extraction.
5. Bounding boxes and layout metadata SHALL be available to downstream extraction logic.

### Requirement 5: Anchor-Based Field Extraction [DEPRECATED - Phase 2]

**User Story:** As a platform operator, I want key fields extracted using anchor labels and spatial relationships, so that totals and identifiers are not inferred only from reading order.

**Status:** Deprecated - Replaced by LLM-first extraction in Phase 2 (Requirements 20-21).

#### Acceptance Criteria

1. ~~THE system SHALL support anchor-based extraction for labeled fields.~~
2. ~~Required anchors SHALL include at minimum:~~
   - ~~Invoice Number~~
   - ~~Invoice Date~~
   - ~~Vendor Name~~
   - ~~Subtotal or Total Before Tax~~
   - ~~Tax Amount~~
   - ~~Grand Total~~
3. ~~WHEN an anchor label is detected, THE extraction logic SHALL locate values using nearby spatial regions.~~
4. ~~THE system SHALL NOT rely only on OCR reading order for extracting labeled invoice fields.~~

### Requirement 6: Table and Layout Parsing

**User Story:** As a platform operator, I want reliable line-item reconstruction, so that item rows and amounts are extracted correctly from invoice tables.

#### Acceptance Criteria

1. THE system SHALL detect table regions in invoices when present.
2. THE system SHALL separate header, table body, and totals sections.
3. THE system SHALL reconstruct line-item rows from OCR blocks using spatial relationships.
4. THE system SHOULD support PPStructure or an equivalent table/layout parser as part of the OCR pipeline.
5. WHEN table parsing is incomplete, THE system SHALL still expose OCR blocks and coordinates for fallback extraction logic.

### Requirement 7: Structure Quality Score

**User Story:** As a platform operator, I want extraction quality assessed beyond OCR confidence, so that structurally bad extractions are not treated as successful.

#### Acceptance Criteria

1. THE system SHALL compute a Structure_Quality_Score based on extraction consistency, not only OCR confidence.
2. THE Structure_Quality_Score SHALL consider:
   - whether expected anchor fields were found
   - whether table structure was successfully parsed
   - spatial coherence of extracted regions
3. WHEN OCR confidence is high but Structure_Quality_Score is low, THE system SHALL flag the job for review.
4. THE Structure_Quality_Score SHALL be included in OCR result metadata.

### Requirement 8: Validation-Driven Extraction Quality

**User Story:** As a platform operator, I want arithmetic validation on extracted invoice fields, so that misread totals are detected before downstream processing.

#### Acceptance Criteria

1. THE system SHALL perform validation checks on extracted invoice fields.
2. Validation checks SHALL include:
   - sum of line-item amounts equals subtotal (within tolerance)
   - subtotal plus tax equals grand total (within tolerance)
3. WHEN validation checks fail, THE system SHALL flag the extraction as low confidence regardless of OCR confidence.
4. THE system SHALL include validation results in OCR result metadata.
5. Validation tolerance SHALL be configurable via environment variables.

### Requirement 9: Optimized OCR Configuration

**User Story:** As a platform operator, I want the OCR engine tuned for invoice documents, so that dense text and printed tables are captured more reliably.

#### Acceptance Criteria

1. THE OCR_Worker SHALL support configurable OCR parameters for invoice documents.
2. THE OCR_Worker SHALL support lower detection thresholds for faint printed text.
3. THE OCR_Worker SHALL support dilation and box expansion settings appropriate for dense invoice tables.
4. WHEN OCR confidence falls below configured threshold, THE OCR_Worker SHALL log a warning with job_id and confidence.
5. OCR tuning values SHALL be configurable via environment variables rather than hard-coded.

### Requirement 10: Structured Output Format and Backward Compatibility

**User Story:** As a downstream service, I want enhanced OCR metadata without breaking the current pipeline.

#### Acceptance Criteria

1. THE OCR_Worker SHALL continue reading jobs from "invoice:jobs" using the existing message format.
2. THE OCR_Worker SHALL continue writing job_id, text, and confidence to "invoice:ocr_results".
3. THE OCR_Worker SHALL include enhanced metadata as additional optional fields, without removing existing fields.
4. Enhanced metadata MAY include:
   - text_blocks
   - tables
   - preprocessing metadata
   - image quality metrics
   - structure_quality_score
   - validation_results
5. THE OCR_Worker SHALL continue updating PostgreSQL job status using existing status values unless explicitly extended later.

### Requirement 11: Structure-Aware Text Output

**User Story:** As a downstream service, I want the OCR text output to preserve table structure, so that the LLM can accurately extract line items and totals.

#### Acceptance Criteria

1. WHEN table regions are detected, THE OCR_Worker SHALL build the text output using parsed table structure rather than naive row merging.
2. THE text output SHALL preserve column alignment for table regions using consistent delimiters.
3. THE text output SHALL clearly separate header, table, and totals sections with section markers.
4. WHEN table parsing fails, THE OCR_Worker SHALL fall back to spatial row clustering with adaptive thresholds.
5. THE OCR_Worker SHALL include a structured_text field in addition to the legacy text field for backward compatibility.

### Requirement 12: Adaptive Table Parsing

**User Story:** As a platform operator, I want table parsing to adapt to different invoice formats and image qualities, so that column alignment is preserved reliably.

#### Acceptance Criteria

1. THE TableParser SHALL calculate row thresholds based on detected text block heights rather than fixed pixel values.
2. THE TableParser SHALL calculate column thresholds based on detected text block widths or image dimensions.
3. WHEN PPStructure provides cell-level table structure, THE TableParser SHALL use those cell boundaries instead of clustering.
4. THE TableParser SHALL support configurable minimum and maximum threshold bounds via environment variables.

### Requirement 13: LLM Worker Enhanced Metadata Consumption [SUPERSEDED - Phase 2]

**User Story:** As a downstream extractor, I want to use the structured OCR metadata, so that extraction accuracy improves beyond what flattened text provides.

**Status:** Superseded by Phase 2 Requirements 21-22 which define LLM-first extraction architecture.

#### Acceptance Criteria

1. THE LLM_Worker SHALL read and parse the structured_text field when available, falling back to text field otherwise.
2. ~~THE LLM_Worker SHALL read and use anchor extraction results to pre-populate or validate extracted fields.~~
3. THE LLM_Worker SHALL read table metadata to build structure-aware prompts for line item extraction.
4. THE LLM_Worker SHALL include OCR structure_quality_score in extraction confidence assessment.
5. WHEN needs_review is true, THE LLM_Worker SHALL log a warning and include review flag in output.

### Requirement 14: Quality-Driven Processing

**User Story:** As a platform operator, I want quality signals to influence downstream processing, so that low-quality extractions are handled appropriately.

#### Acceptance Criteria

1. WHEN structure_quality_score is below threshold, THE system SHALL flag the extraction for review.
2. WHEN validation checks fail, THE system SHALL include validation failure details in the LLM output.
3. THE LLM_Worker SHALL propagate needs_review flag and review_reasons to the final extraction result.
4. THE system SHALL NOT treat high OCR confidence as sufficient when structure quality is low.

### Requirement 15: OCR Pipeline Debug Data Storage

**User Story:** As a developer, I want each OCR processing stage output stored in the database, so that I can debug extraction issues by inspecting intermediate results.

#### Acceptance Criteria

1. THE OCR_Worker SHALL store the raw PaddleOCR output (ocr_result) as JSON in the database for each job.
2. THE OCR_Worker SHALL store the following stage outputs for each job:
   - raw_ocr_result: Direct output from PaddleOCR (list of detected text with coordinates and confidence)
   - text_blocks: Converted TextBlock list (transformation from raw OCR)
   - layout_result: PPStructure layout analysis output
   - region_segmentation: OCR-block-based region assignments (header, line_items, totals)
   - table_results: Parsed table structures
   - preprocessing_metadata: Applied preprocessing operations
   - image_quality_metrics: Quality assessment results
   - structure_quality_score: Structure scoring results
   - validation_results: Validation check results
   - structured_ocr_input: Final structured input sent to LLM
3. THE LLM_Worker SHALL store the following outputs for each job:
   - llm_prompt: The prompt sent to the LLM
   - llm_raw_response: Raw response from the LLM
   - llm_parsed_result: Parsed extraction result
   - validation_feedback: Validation results used for re-extraction (if any)
   - final_result: Final extraction result after validation
4. THE system SHALL store debug data in a dedicated table linked to the job.
5. THE system SHALL support configurable retention period for debug data via environment variable.
6. WHEN debug storage fails, THE workers SHALL log an error but continue processing without blocking the pipeline.

### Requirement 16: OCR Debug Data API

**User Story:** As a developer, I want API endpoints to retrieve OCR debug data, so that I can inspect processing stages without direct database access.

#### Acceptance Criteria

1. THE API SHALL provide an endpoint to retrieve debug data for a specific job_id.
2. THE API SHALL return all stored stage outputs in a structured JSON response.
3. THE API SHALL support filtering by stage name to retrieve specific stage output.
4. THE API SHALL require admin role to access debug data endpoints.
5. WHEN debug data does not exist for a job, THE API SHALL return a 404 response with appropriate message.

### Requirement 17: OCR Debug Data UI

**User Story:** As a developer, I want a UI to view OCR processing stages, so that I can visually inspect and compare stage outputs for debugging.

#### Acceptance Criteria

1. THE UI SHALL display a debug panel for each job showing all processing stages.
2. THE UI SHALL show each stage as an expandable section with formatted JSON output.
3. THE UI SHALL highlight differences between raw_ocr_result and text_blocks for comparison.
4. THE UI SHALL display image_quality_metrics with visual indicators for threshold violations.
5. THE UI SHALL display validation_results with pass/fail status for each check.
6. THE UI SHALL only be visible to users with admin role.


## Phase 2 Requirements: LLM-First Hybrid Extraction Pipeline

### Requirement 18: OCR Blocks as Primary Truth

**User Story:** As a platform operator, I want PaddleOCR text blocks to be the authoritative source for text content and positions, so that accurate OCR data is not overridden by layout analysis errors.

#### Acceptance Criteria

1. THE OCR_Worker SHALL treat PaddleOCR text blocks (text, bounding_box, confidence) as the primary representation of document content.
2. THE OCR_Worker SHALL NOT allow PPStructure layout analysis to override or modify OCR block text content.
3. THE OCR_Worker SHALL use OCR block positions as ground truth for spatial relationships.
4. WHEN PPStructure region assignments conflict with OCR block clustering, THE OCR_Worker SHALL prefer OCR block spatial analysis.
5. THE OCR_Worker SHALL log when PPStructure regions are rejected in favor of OCR block analysis.

### Requirement 19: PPStructure as Proposal Only

**User Story:** As a platform operator, I want PPStructure layout analysis to suggest regions rather than dictate them, so that layout errors don't corrupt accurate OCR data.

#### Acceptance Criteria

1. THE LayoutAnalyzer SHALL treat PPStructure output as region proposals, not authoritative assignments.
2. WHEN PPStructure proposes a table region, THE system SHALL verify the proposal using OCR block density and alignment before accepting.
3. THE system SHALL compute OCR block density (blocks per unit area) within proposed table regions.
4. THE system SHALL compute OCR block alignment score (horizontal and vertical consistency) within proposed table regions.
5. WHEN OCR block density is below configured threshold, THE system SHALL reject the table region proposal.
6. WHEN OCR block alignment score is below configured threshold, THE system SHALL reject the table region proposal.
7. THE system SHALL support configurable thresholds for density and alignment verification via environment variables.

### Requirement 20: Remove Rule-Based Anchor Extraction

**User Story:** As a platform operator, I want field extraction performed by the LLM rather than keyword-based rules, so that extraction adapts to varied invoice formats without brittle pattern matching.

#### Acceptance Criteria

1. THE system SHALL NOT use keyword or regex pattern matching to extract invoice fields.
2. THE system SHALL NOT use anchor label detection with spatial proximity rules for field extraction.
3. THE OCR_Worker SHALL remove the AnchorExtractor component from the extraction pipeline.
4. THE system SHALL pass structured OCR data directly to the LLM for all field extraction.
5. THE system SHALL rely on the LLM to interpret document structure and extract fields contextually.

### Requirement 21: LLM-First Extraction Architecture

**User Story:** As a platform operator, I want the LLM to perform all invoice field extraction using structured OCR input, so that extraction quality depends on model understanding rather than hardcoded rules.

#### Acceptance Criteria

1. THE LLM_Worker SHALL receive structured OCR blocks with full spatial information as primary input.
2. THE LLM_Worker SHALL receive parsed table rows and cells as structured input, not flattened text.
3. THE LLM_Worker SHALL extract all invoice fields (invoice_number, date, vendor, line_items, totals) from the structured input.
4. THE system SHALL NOT pre-extract or pre-populate any fields before LLM processing.
5. THE LLM prompt SHALL include OCR blocks organized by detected regions (header, table, totals).
6. THE LLM prompt SHALL include table structure with row and column relationships preserved.

### Requirement 22: Structured OCR Input Format for LLM

**User Story:** As a downstream extractor, I want OCR data formatted to preserve spatial and structural relationships, so that the LLM can understand document layout without flattened text.

#### Acceptance Criteria

1. THE OCR_Worker SHALL output OCR blocks grouped by spatial region (header, line_items, totals, footer).
2. THE OCR_Worker SHALL output table data as structured rows with cell contents and positions.
3. THE OCR_Worker SHALL NOT rely on flattened text as the primary LLM input.
4. THE structured output SHALL include bounding box coordinates for each text block.
5. THE structured output SHALL include confidence scores for each text block.
6. THE structured output SHALL clearly separate line-item table rows from totals rows.

### Requirement 23: Region-Based Document Segmentation

**User Story:** As a platform operator, I want the document segmented into header, line-items, and totals regions using OCR block geometry, so that the LLM receives contextually organized input.

#### Acceptance Criteria

1. THE OCR_Worker SHALL segment the document into regions using OCR block vertical positions and clustering.
2. THE header region SHALL be identified as blocks in the top portion before significant vertical gaps.
3. THE line-items region SHALL be identified as blocks with tabular alignment (multiple columns, repeated row patterns).
4. THE totals region SHALL be identified as blocks below the line-items with label-value patterns.
5. THE system SHALL NOT use keyword matching to identify regions.
6. THE system SHALL use spatial analysis (vertical gaps, horizontal alignment, block density) for region detection.

### Requirement 24: Row-First Table Zone Detection

**User Story:** As a platform operator, I want table parsing constrained to a detected table zone using spatial analysis, so that non-table content is excluded from line-item parsing.

#### Acceptance Criteria

1. THE TableParser SHALL detect table zone boundaries using vertical gap analysis between block clusters.
2. THE TableParser SHALL detect table zone boundaries using horizontal alignment consistency.
3. THE TableParser SHALL NOT use keyword detection (like "Description", "Qty") to find table boundaries.
4. WITHIN the detected table zone, THE TableParser SHALL cluster OCR blocks into rows based on Y-coordinate proximity.
5. WITHIN each row, THE TableParser SHALL assign columns based on X-coordinate alignment.
6. THE TableParser SHALL exclude blocks outside the table zone from table parsing.
7. THE TableParser SHALL output structured rows with cell positions for LLM consumption.

### Requirement 25: Totals Zone Separation

**User Story:** As a platform operator, I want the totals section identified and separated from line-items using spatial analysis, so that totals don't compete with table row parsing.

#### Acceptance Criteria

1. THE OCR_Worker SHALL identify the totals zone as blocks below the line-item table with distinct vertical separation.
2. THE system SHALL detect totals zone using vertical gap analysis, not keyword matching.
3. THE system SHALL detect totals zone using block density changes (fewer, wider blocks than table rows).
4. THE totals zone blocks SHALL be excluded from line-item table parsing.
5. THE totals zone blocks SHALL be passed to the LLM as a separate structured section.
6. THE LLM SHALL extract subtotal, tax, and grand_total from the totals zone context.

### Requirement 26: Validation as Soft Constraint

**User Story:** As a platform operator, I want arithmetic validation to act as a soft constraint on LLM extraction, so that validation failures inform confidence rather than reject results.

#### Acceptance Criteria

1. THE system SHALL perform arithmetic validation on LLM-extracted values (line items sum, total calculation).
2. WHEN validation passes, THE system SHALL increase extraction confidence score.
3. WHEN validation fails, THE system SHALL flag the extraction with validation_failed reason.
4. WHEN validation fails, THE system SHALL NOT reject the extraction outright.
5. THE system SHALL include validation results in the extraction output for downstream review.
6. THE system SHALL log validation failures with expected vs actual values for debugging.

### Requirement 27: Validation-Driven LLM Re-Extraction

**User Story:** As a platform operator, I want validation failures to trigger LLM re-extraction with feedback, so that the model can correct errors using validation hints.

#### Acceptance Criteria

1. WHEN validation fails, THE system SHALL attempt re-extraction with validation feedback in the prompt.
2. THE re-extraction prompt SHALL include the validation failure details (which values failed, expected relationships).
3. THE re-extraction prompt SHALL ask the LLM to reconsider the failing values given the arithmetic constraints.
4. THE system SHALL attempt up to N re-extractions (configurable) before final failure.
5. WHEN re-extraction produces a passing result, THE system SHALL use that result.
6. THE system SHALL log all extraction attempts and validation results for debugging.

### Requirement 28: OCR Block Density Verification

**User Story:** As a platform operator, I want table regions verified by OCR block density, so that sparse regions aren't incorrectly treated as tables.

#### Acceptance Criteria

1. THE system SHALL compute OCR block density as (number of blocks) / (region area in pixels).
2. THE system SHALL compute normalized density relative to document average block density.
3. WHEN a proposed table region has density below 0.5x document average, THE system SHALL reject the table proposal.
4. THE system SHALL support configurable density threshold via environment variable.
5. THE system SHALL log density calculations for each region proposal.

### Requirement 29: OCR Block Alignment Verification

**User Story:** As a platform operator, I want table regions verified by OCR block alignment, so that randomly scattered text isn't incorrectly treated as a table.

#### Acceptance Criteria

1. THE system SHALL compute horizontal alignment score based on how many blocks share similar X positions.
2. THE system SHALL compute vertical alignment score based on how many blocks share similar Y positions (rows).
3. THE alignment score SHALL be computed as (blocks in aligned groups) / (total blocks in region).
4. WHEN a proposed table region has alignment score below configured threshold, THE system SHALL reject the table proposal.
5. THE system SHALL support configurable alignment threshold via environment variable.
6. THE system SHALL log alignment calculations for each region proposal.

### Requirement 30: Ambiguous Label Handling via Section Context

**User Story:** As a platform operator, I want ambiguous labels like "Total" interpreted using section context, so that row totals, subtotal, and grand total are distinguished correctly.

#### Acceptance Criteria

1. THE LLM prompt SHALL include section context (header, line_items, totals) for each text block.
2. THE LLM SHALL interpret "Total" labels differently based on their section location.
3. "Total" in line_items section SHALL be interpreted as line item row total.
4. "Total" in totals section SHALL be interpreted as subtotal or grand total based on position.
5. THE system SHALL NOT use keyword rules to disambiguate "Total" labels.
6. THE LLM SHALL use spatial context and surrounding text to determine label meaning.

