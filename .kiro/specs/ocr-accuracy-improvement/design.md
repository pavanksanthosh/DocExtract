# Design Document: OCR Accuracy Improvement - Phase 2

## Overview

This design implements an LLM-first hybrid extraction pipeline that:
- Treats PaddleOCR blocks as the authoritative source of text and positions
- Uses PPStructure as a proposal to be verified, not truth
- Removes all rule-based/keyword extraction (AnchorExtractor removed)
- Performs all field extraction via LLM using structured OCR input
- Uses spatial analysis and validation as soft constraints

## Architecture

```mermaid
flowchart TD
    subgraph Input
        S3[S3/MinIO Storage]
        Redis[Redis Stream: invoice:jobs]
    end

    subgraph "OCR Worker"
        Download[Download Image]
        QA[Image Quality Assessment]
        PC[Perspective Correction]
        PP[Image Preprocessing]
        OCR[PaddleOCR Engine]
        PPStruct[PPStructure Proposals]
        Verify[Verify with OCR Density/Alignment]
        Segment[Region Segmentation]
        Table[Table Zone Detection]
        Build[Build Structured Input]
    end

    subgraph "LLM Worker"
        Parse[Parse Structured Input]
        Extract[LLM Field Extraction]
        Validate[Arithmetic Validation]
        ReExtract[Re-Extract with Feedback]
        Output[Final Result]
    end

    subgraph Output
        Results[Redis Stream: invoice:llm_results]
        DB[(PostgreSQL)]
    end

    Redis --> Download
    S3 --> Download
    Download --> QA
    QA --> PC
    PC --> PP
    PP --> OCR
    OCR --> PPStruct
    PPStruct --> Verify
    Verify --> Segment
    Segment --> Table
    Table --> Build
    Build --> Parse
    Parse --> Extract
    Extract --> Validate
    Validate -->|Pass| Output
    Validate -->|Fail| ReExtract
    ReExtract --> Validate
    Output --> Results
    Output --> DB
```

## Key Design Principles

### 1. OCR Blocks as Primary Truth

PaddleOCR output is the authoritative source:
- Text content comes only from OCR blocks
- Bounding boxes from OCR are ground truth for spatial relationships
- PPStructure cannot override or modify OCR block data

### 2. PPStructure as Proposal Only

PPStructure suggestions are verified before use:
- Table region proposals verified by OCR block density
- Table region proposals verified by OCR block alignment
- Rejected proposals logged for debugging

### 3. No Rule-Based Extraction

All field extraction performed by LLM:
- No keyword/regex pattern matching
- No anchor label detection with spatial proximity rules
- AnchorExtractor component removed from pipeline

### 4. Validation as Soft Constraint

Validation informs confidence, doesn't reject:
- Validation failures trigger re-extraction with feedback
- Multiple attempts before final failure
- All attempts logged for debugging

## Components and Interfaces

### 1. Region Verifier (NEW)

Verifies PPStructure proposals using OCR block analysis.

```python
@dataclass
class RegionVerification:
    """Result of region verification."""
    accepted: bool
    density_score: float
    alignment_score: float
    rejection_reason: Optional[str] = None


class RegionVerifier:
    """Verify PPStructure region proposals using OCR block analysis."""
    
    def __init__(
        self,
        density_threshold: float = 0.5,  # Relative to document average
        alignment_threshold: float = 0.3  # Minimum alignment score
    ):
        self.density_threshold = density_threshold
        self.alignment_threshold = alignment_threshold
    
    def verify_table_region(
        self,
        region_bbox: List[float],
        ocr_blocks: List[TextBlock],
        document_density: float
    ) -> RegionVerification:
        """
        Verify a proposed table region using OCR block density and alignment.
        
        Returns:
            RegionVerification with acceptance decision and scores
        """
        pass
    
    def compute_block_density(
        self,
        region_bbox: List[float],
        blocks: List[TextBlock]
    ) -> float:
        """
        Compute OCR block density within a region.
        
        Density = (number of blocks) / (region area in pixels)
        """
        pass
    
    def compute_alignment_score(
        self,
        blocks: List[TextBlock]
    ) -> float:
        """
        Compute alignment score for blocks in a region.
        
        Score = (blocks in aligned groups) / (total blocks)
        """
        pass
    
    def compute_document_density(
        self,
        image_shape: tuple,
        all_blocks: List[TextBlock]
    ) -> float:
        """Compute average block density for the entire document."""
        pass
```
