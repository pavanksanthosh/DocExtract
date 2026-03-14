# Design Document: Image Quality Warning Feature

## Overview

This feature adds quality-aware processing to the OCR pipeline with smart short-circuiting for catastrophic failures. Quality assessment runs once in the OCR worker, ordered from cheapest/highest-signal checks to more expensive ones. The user receives a single quality outcome after OCR worker processing completes: either processing continues normally, processing completes with a warning, or the job ends early with a re-upload request for an unrecoverable image.

## Key Design Principles

1. **Single Assessment**: Quality checks run once in OCR worker, metrics stored in shared context and reused
2. **Short-Circuit on Catastrophic Only**: Stop early only for unrecoverable failures (severe blur, excessive glare, cut-off document)
3. **Single User Decision Point**: User sees quality outcome only after OCR worker completes, never during upload
4. **Correctable Issues Continue**: Contrast, skew, and perspective issues are auto-fixed, processing continues
5. **Clean Pipeline**: Modular stages with shared context and configuration

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Frontend  │────▶│  API/Upload │────▶│    MinIO    │
└─────────────┘     └─────────────┘     └─────────────┘
                          │
                          ▼ Queue job (NO quality check here)
                    ┌─────────────┐
                    │    Redis    │
                    │   Stream    │
                    └─────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         OCR Worker Pipeline                              │
│                                                                          │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │ Stage 1: Quality Assessment (ordered by cost/signal)              │  │
│  │                                                                    │  │
│  │  1. Blur check (~100ms) ──► IF catastrophic → SHORT-CIRCUIT      │  │
│  │  2. Contrast check (~50ms) ──► correctable, no short-circuit     │  │
│  │  3. Glare check (~50ms) ──► IF catastrophic → SHORT-CIRCUIT      │  │
│  │  4. Crop check (~50ms) ──► IF catastrophic → SHORT-CIRCUIT       │  │
│  │  5. Skew check (~500ms) ──► correctable, no short-circuit        │  │
│  │  6. Perspective check (~800ms) ──► correctable, no short-circuit │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                          │                                              │
│            ┌─────────────┴─────────────┐                               │
│            ▼                           ▼                                │
│   [Catastrophic Failure]        [Continue Processing]                   │
│            │                           │                                │
│            ▼                           ▼                                │
│  ┌──────────────────┐    ┌──────────────────────────────────────────┐ │
│  │ Skip OCR         │    │ Stage 2: Preprocessing (conditional)     │ │
│  │ Set status:      │    │  - Perspective correction (if needed)    │ │
│  │ quality_failed   │    │  - Deskew (if needed)                    │ │
│  │ Store metrics    │    │  - Contrast enhancement (if needed)      │ │
│  └──────────────────┘    └──────────────────────────────────────────┘ │
│                                        │                               │
│                                        ▼                               │
│                          ┌──────────────────────────────────────────┐ │
│                          │ Stage 3: OCR + Post-processing           │ │
│                          │  - PaddleOCR                             │ │
│                          │  - Layout analysis                       │ │
│                          │  - Table parsing                         │ │
│                          │  - Structured text building              │ │
│                          └──────────────────────────────────────────┘ │
│                                        │                               │
│                                        ▼                               │
│                          ┌──────────────────────────────────────────┐ │
│                          │ Stage 4: Result + Quality Report         │ │
│                          │  - OCR results                           │ │
│                          │  - Quality metrics (all computed)        │ │
│                          │  - Quality warnings (if any)             │ │
│                          │  - Confidence score                      │ │
│                          └──────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
                    ┌─────────────────────────────────────┐
                    │ Frontend: Single Quality Outcome    │
                    │                                     │
                    │  CASE 1: No issues                  │
                    │    → Show results only              │
                    │                                     │
                    │  CASE 2: Warning (non-catastrophic) │
                    │    → Show results + warning banner  │
                    │    → Optional re-upload             │
                    │                                     │
                    │  CASE 3: Catastrophic failure       │
                    │    → Show failure + re-upload       │
                    │    → No results (OCR skipped)       │
                    └─────────────────────────────────────┘
```

## Components and Interfaces

### 1. Refactored OCR Preprocessing Pipeline

The current OCR worker has preprocessing logic scattered throughout. We'll refactor into a clean, modular pipeline.

**New Module: `workers/ocr/pipeline/`**

```
workers/ocr/pipeline/
├── __init__.py
├── base.py           # Base classes and interfaces
├── quality.py        # Quality assessment stage
├── preprocessing.py  # Image preprocessing stage
├── ocr.py           # OCR execution stage
├── postprocessing.py # Layout, tables, structured text
└── config.py        # Pipeline configuration
```

**Pipeline Base Classes:**

```python
# workers/ocr/pipeline/base.py
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum

class StageResult(Enum):
    CONTINUE = "continue"      # Proceed to next stage
    SHORT_CIRCUIT = "short_circuit"  # Stop pipeline, critical failure
    SKIP = "skip"              # Skip this stage (disabled)

@dataclass
class PipelineContext:
    """Shared context passed through all pipeline stages."""
    job_id: str
    image: Any  # numpy array
    image_bytes: bytes
    
    # Quality assessment results
    quality_metrics: Optional[Dict] = None
    quality_issues: List[Dict] = field(default_factory=list)
    quality_passed: bool = True
    
    # Preprocessing results
    preprocessed_image: Any = None
    preprocessing_applied: List[str] = field(default_factory=list)
    
    # OCR results
    ocr_result: Any = None
    text_blocks: List = field(default_factory=list)
    confidence: float = 0.0
    
    # Post-processing results
    layout_result: Any = None
    table_results: List = field(default_factory=list)
    structured_text: str = ""
    
    # Flags
    short_circuited: bool = False
    short_circuit_reason: str = ""

class PipelineStage(ABC):
    """Base class for pipeline stages."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Stage name for logging."""
        pass
    
    @abstractmethod
    def execute(self, context: PipelineContext) -> StageResult:
        """Execute this stage. Modifies context in place."""
        pass
    
    def is_enabled(self, config: Dict) -> bool:
        """Check if this stage is enabled in config."""
        return True

class Pipeline:
    """Orchestrates execution of pipeline stages."""
    
    def __init__(self, stages: List[PipelineStage], config: Dict):
        self.stages = stages
        self.config = config
        self.logger = structlog.get_logger()
    
    def execute(self, context: PipelineContext) -> PipelineContext:
        """Run all stages in order, respecting short-circuits."""
        for stage in self.stages:
            if not stage.is_enabled(self.config):
                self.logger.info("stage_skipped", stage=stage.name, job_id=context.job_id)
                continue
            
            self.logger.info("stage_starting", stage=stage.name, job_id=context.job_id)
            result = stage.execute(context)
            
            if result == StageResult.SHORT_CIRCUIT:
                context.short_circuited = True
                self.logger.warning("pipeline_short_circuited", 
                    stage=stage.name, 
                    reason=context.short_circuit_reason,
                    job_id=context.job_id)
                break
            
            self.logger.info("stage_completed", stage=stage.name, job_id=context.job_id)
        
        return context
```

### 2. Quality Assessment Stage with Short-Circuit

```python
# workers/ocr/pipeline/quality.py
from dataclasses import dataclass
from typing import List, Tuple
import cv2
import numpy as np

@dataclass
class QualityCheck:
    """Single quality check definition."""
    name: str
    check_fn: callable
    threshold: float
    critical_threshold: float  # Below this = short-circuit
    is_correctable: bool
    order: int  # Lower = run first

class QualityStage(PipelineStage):
    """
    Quality assessment with ordered checks and short-circuiting.
    
    Checks are ordered by: cost (fast first) and signal (high-impact first).
    Short-circuits only on critical, uncorrectable failures.
    """
    
    name = "quality_assessment"
    
    def __init__(self, config: Dict):
        self.config = config
        self.checks = self._build_checks()
    
    def _build_checks(self) -> List[QualityCheck]:
        """Build ordered list of quality checks."""
        return sorted([
            QualityCheck(
                name="blur",
                check_fn=self._check_blur,
                threshold=self.config.get("blur_threshold", 100),
                critical_threshold=self.config.get("blur_critical", 30),
                is_correctable=False,
                order=1  # Fast, high signal, run first
            ),
            QualityCheck(
                name="contrast",
                check_fn=self._check_contrast,
                threshold=self.config.get("contrast_min", 30),
                critical_threshold=self.config.get("contrast_critical", 10),
                is_correctable=True,  # CLAHE can help - never short-circuits
                order=2
            ),
            QualityCheck(
                name="glare",
                check_fn=self._check_glare,
                threshold=0.05,  # 5% bright pixels
                critical_threshold=0.20,  # 20% = catastrophic, short-circuit
                is_correctable=False,
                order=3
            ),
            QualityCheck(
                name="crop",
                check_fn=self._check_crop,
                threshold=0.5,  # Warning threshold
                critical_threshold=0.2,  # Document materially cut off = catastrophic
                is_correctable=False,
                order=4
            ),
            QualityCheck(
                name="skew",
                check_fn=self._check_skew,
                threshold=self.config.get("skew_max", 5),
                critical_threshold=45,  # Extreme skew
                is_correctable=True,  # Deskew fixes this
                order=5  # Expensive, run later
            ),
            QualityCheck(
                name="perspective",
                check_fn=self._check_perspective,
                threshold=10,
                critical_threshold=30,
                is_correctable=True,  # Warp fixes this
                order=6  # Most expensive, run last
            ),
        ], key=lambda c: c.order)
    
    def execute(self, context: PipelineContext) -> StageResult:
        """Run quality checks in order, short-circuit on critical failures."""
        gray = self._to_grayscale(context.image)
        metrics = {}
        issues = []
        
        for check in self.checks:
            value = check.check_fn(gray)
            metrics[check.name] = value
            
            # Check for critical failure (short-circuit)
            is_critical = self._is_critical(check, value)
            is_warning = self._is_warning(check, value)
            
            if is_critical and not check.is_correctable:
                issues.append({
                    "type": check.name,
                    "severity": "critical",
                    "value": value,
                    "threshold": check.threshold,
                    "message": self._get_message(check.name, "critical")
                })
                context.quality_metrics = metrics
                context.quality_issues = issues
                context.quality_passed = False
                context.short_circuit_reason = f"Critical {check.name} failure: {value}"
                return StageResult.SHORT_CIRCUIT
            
            if is_warning:
                issues.append({
                    "type": check.name,
                    "severity": "warning" if not is_critical else "critical",
                    "value": value,
                    "threshold": check.threshold,
                    "message": self._get_message(check.name, "warning"),
                    "correctable": check.is_correctable
                })
        
        context.quality_metrics = metrics
        context.quality_issues = issues
        context.quality_passed = len([i for i in issues if i["severity"] == "critical"]) == 0
        
        return StageResult.CONTINUE
    
    def _is_critical(self, check: QualityCheck, value: float) -> bool:
        """Check if value is below critical threshold."""
        if check.name in ["blur", "contrast"]:
            return value < check.critical_threshold
        elif check.name == "glare":
            return value > check.critical_threshold
        elif check.name in ["skew", "perspective"]:
            return abs(value) > check.critical_threshold
        return False
    
    def _is_warning(self, check: QualityCheck, value: float) -> bool:
        """Check if value is below warning threshold."""
        if check.name in ["blur", "contrast"]:
            return value < check.threshold
        elif check.name == "glare":
            return value > check.threshold
        elif check.name in ["skew", "perspective"]:
            return abs(value) > check.threshold
        elif check.name == "crop":
            return value < check.threshold
        return False
    
    # Individual check implementations (moved from quality_assessor.py)
    def _check_blur(self, gray: np.ndarray) -> float:
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())
    
    def _check_contrast(self, gray: np.ndarray) -> float:
        return float(np.std(gray))
    
    def _check_glare(self, gray: np.ndarray) -> float:
        _, bright = cv2.threshold(gray, 250, 255, cv2.THRESH_BINARY)
        return float(np.sum(bright > 0) / gray.size)
    
    # ... other check methods
```

### 3. Preprocessing Stage (Uses Metrics from Stage 1 - No Recomputation)

```python
# workers/ocr/pipeline/preprocessing.py
class PreprocessingStage(PipelineStage):
    """
    Image preprocessing with conditional operations.
    
    IMPORTANT: This stage does NOT recompute any quality metrics.
    It reads metrics from context.quality_metrics (computed in Stage 1)
    and applies corrections based on those stored values.
    
    This ensures:
    - No duplicate computation
    - Consistent decision-making (same metrics used for assessment and correction)
    - Faster processing
    """
    
    name = "preprocessing"
    
    def execute(self, context: PipelineContext) -> StageResult:
        image = context.image
        applied = []
        
        # Read metrics computed in Quality Assessment stage (Stage 1)
        # These are already stored in context - no recomputation needed
        metrics = context.quality_metrics or {}
        
        # Perspective correction - uses metrics["perspective"] from Stage 1
        if metrics.get("perspective", 0) > 5:
            image = self._correct_perspective(image)
            applied.append("perspective_correction")
        
        # Deskew - uses metrics["skew"] from Stage 1
        if abs(metrics.get("skew", 0)) > 2:
            image = self._deskew(image, metrics["skew"])  # Reuse the computed angle
            applied.append("deskew")
        
        # Contrast enhancement - uses metrics["contrast"] from Stage 1
        if metrics.get("contrast", 100) < 40:
            image = self._enhance_contrast(image)
            applied.append("clahe")
        
        # Denoising (optional, based on config)
        if self.config.get("denoising_enabled", False):
            image = self._denoise(image)
            applied.append("denoise")
        
        context.preprocessed_image = image
        context.preprocessing_applied = applied
        
        return StageResult.CONTINUE
```

### Data Flow: Compute Once, Reuse Everywhere

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    PipelineContext (Shared State)                        │
│                                                                          │
│  quality_metrics: {                                                      │
│    "blur": 45.2,        ← Computed in Stage 1                           │
│    "contrast": 25.0,    ← Computed in Stage 1, used in Stage 2          │
│    "skew": 3.5,         ← Computed in Stage 1, used in Stage 2          │
│    "perspective": 8.2,  ← Computed in Stage 1, used in Stage 2          │
│    "glare": 0.02,       ← Computed in Stage 1                           │
│    "crop": 0.85         ← Computed in Stage 1                           │
│  }                                                                       │
│                                                                          │
│  Stage 1 (Quality) ──writes──► quality_metrics                          │
│  Stage 2 (Preprocessing) ──reads──► quality_metrics (no recomputation)  │
│  Stage 3 (OCR) ──reads──► preprocessed_image                            │
│  Stage 4 (Results) ──reads──► all fields for final report               │
└─────────────────────────────────────────────────────────────────────────┘
```

### 4. Job Status and API Changes

**New Job Statuses:**

| Status | Description |
|--------|-------------|
| `pending` | Queued, waiting for OCR worker |
| `processing` | OCR worker is processing |
| `quality_failed` | Critical quality failure, short-circuited |
| `ocr_complete` | OCR done, waiting for LLM |
| `completed` | Fully processed |
| `failed` | Processing error |

**Modified Job Response (includes quality info):**

```json
{
  "job_id": "uuid",
  "status": "completed",
  "result": { ... },
  "quality": {
    "passed": false,
    "metrics": {
      "blur": 45.2,
      "contrast": 52.1,
      "skew": 1.2,
      "glare": 0.02,
      "perspective": 3.5
    },
    "issues": [
      {
        "type": "blur",
        "severity": "warning",
        "value": 45.2,
        "threshold": 100,
        "message": "Image appears blurry. OCR accuracy may be reduced.",
        "correctable": false
      }
    ]
  }
}
```

**New Endpoint: `POST /v1/jobs/{job_id}/reprocess`**

Allows user to re-upload a better image for the same job.

```json
// Request: multipart/form-data with new file
// Response:
{
  "job_id": "uuid",
  "status": "pending",
  "message": "Job requeued with new image"
}
```
```

### 5. Frontend Quality Warning Panel

Quality warnings are shown alongside results, not as a blocking modal.

**New Component: `QualityWarningBanner.tsx`**

```typescript
interface QualityWarningBannerProps {
  jobId: string;
  quality: {
    passed: boolean;
    issues: QualityIssue[];
    metrics: Record<string, number>;
  };
  onReupload: () => void;
}

// Renders as a collapsible banner above results:
// ⚠️ Image quality issues detected (2)
//    • Blur: 45 (threshold: 100) - Image appears blurry
//    • Contrast: 25 (threshold: 30) - Low contrast detected
//    [Re-upload Better Image]
```

**Modified: Job Results View**

```typescript
// In job results component
{job.quality && !job.quality.passed && (
  <QualityWarningBanner 
    jobId={job.job_id}
    quality={job.quality}
    onReupload={() => handleReupload(job.job_id)}
  />
)}
<JobResults data={job.result} />
```

## Data Models

### Quality Types (Pydantic Schema)

```python
class QualityIssue(BaseModel):
    type: Literal["blur", "contrast", "glare", "skew", "perspective", "crop"]
    severity: Literal["warning", "critical"]
    value: float
    threshold: float
    message: str
    correctable: bool

class QualityReport(BaseModel):
    passed: bool
    metrics: Dict[str, float]
    issues: List[QualityIssue]
    short_circuited: bool = False
    short_circuit_reason: Optional[str] = None

class JobResponse(BaseModel):
    job_id: str
    status: str
    result: Optional[Dict] = None
    quality: Optional[QualityReport] = None
```

### Database Schema Changes

```sql
-- Add quality columns to jobs table
ALTER TABLE jobs ADD COLUMN quality_metrics JSONB;
ALTER TABLE jobs ADD COLUMN quality_issues JSONB;
ALTER TABLE jobs ADD COLUMN quality_passed BOOLEAN;
ALTER TABLE jobs ADD COLUMN short_circuited BOOLEAN DEFAULT FALSE;

-- Add index for quality-failed jobs (for monitoring)
CREATE INDEX ix_jobs_quality_passed ON jobs(quality_passed) WHERE quality_passed = FALSE;
```

## Error Handling

| Scenario | Handling |
|----------|----------|
| Quality check throws exception | Log error, continue with OCR (graceful degradation) |
| Short-circuit triggered | Set status to `quality_failed`, store metrics, notify user |
| User re-uploads | Delete old file, create new job, queue for processing |
| Pipeline stage timeout | Log warning, skip stage, continue |

## Testing Strategy

### Unit Tests
- Each pipeline stage in isolation
- Quality check thresholds and short-circuit logic
- Preprocessing conditional application

### Integration Tests
- Full pipeline execution with various image qualities
- Short-circuit behavior verification
- Re-upload flow

### Test Images
- `clear_invoice.png` - passes all checks
- `very_blurry_invoice.png` - triggers blur short-circuit
- `low_contrast_invoice.png` - triggers contrast warning
- `skewed_invoice.png` - correctable, no short-circuit
- `glare_invoice.png` - warning only

## Configuration

Environment variables for pipeline configuration:

```env
# Pipeline feature toggles
OCR_PIPELINE_ENABLED=true
OCR_QUALITY_ASSESSMENT_ENABLED=true
OCR_PREPROCESSING_ENABLED=true

# Quality thresholds
IMAGE_QUALITY_BLUR_THRESHOLD=100      # Warning threshold
IMAGE_QUALITY_BLUR_CRITICAL=30        # Short-circuit threshold
IMAGE_QUALITY_CONTRAST_MIN=30         # Warning threshold
IMAGE_QUALITY_CONTRAST_CRITICAL=10    # Short-circuit threshold
IMAGE_QUALITY_SKEW_MAX=5              # Warning threshold (correctable)
IMAGE_QUALITY_GLARE_MAX=0.05          # 5% bright pixels = warning
IMAGE_QUALITY_GLARE_CRITICAL=0.20     # 20% = short-circuit

# Preprocessing options
OCR_DENOISING_ENABLED=false           # Optional, adds latency
```

## Performance Considerations

### Quality Assessment (ordered by cost)

| Check | Time | Short-Circuit? |
|-------|------|----------------|
| Blur | ~100ms | Yes (if catastrophic, uncorrectable) |
| Contrast | ~50ms | No (correctable via CLAHE) |
| Glare | ~50ms | Yes (if >20% catastrophic) |
| Crop | ~50ms | Yes (if document materially cut off) |
| Skew | ~500ms | No (correctable via deskew) |
| Perspective | ~800ms | No (correctable via warp) |

**Best case** (good image): All checks run, ~1.5s total
**Worst case** (very blurry): Short-circuit after blur check, ~100ms

### Why This Order?

1. **Blur first**: Fastest high-signal check, most common failure
2. **Contrast second**: Fast, high impact, partially correctable
3. **Glare third**: Fast, but less common
4. **Crop fourth**: Fast, informational only
5. **Skew/Perspective last**: Expensive but correctable (no short-circuit)

## Sequence Diagram

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant A as API Server
    participant US as Upload Service
    participant S as MinIO
    participant R as Redis
    participant OCR as OCR Worker
    participant DB as Database

    U->>F: Select file
    F->>A: POST /api/upload/v1/upload
    A->>US: Forward request
    US->>S: Store file
    US->>R: Queue job
    US-->>A: {status: "pending"}
    A-->>F: Response
    F->>U: Show "Processing..."
    
    R->>OCR: Job message
    OCR->>S: Download file
    
    Note over OCR: Quality Assessment Stage
    OCR->>OCR: Check blur (~100ms)
    
    alt Critical blur failure
        OCR->>DB: Update job (quality_failed)
        OCR->>R: Push to results stream
        R-->>F: Job update
        F->>U: Show quality failure + re-upload option
    else Continue
        OCR->>OCR: Check contrast, glare, crop
        OCR->>OCR: Check skew, perspective (expensive)
        
        Note over OCR: Preprocessing Stage
        OCR->>OCR: Apply corrections (if needed)
        
        Note over OCR: OCR Stage
        OCR->>OCR: PaddleOCR
        OCR->>OCR: Layout analysis
        OCR->>OCR: Table parsing
        
        OCR->>DB: Update job (ocr_complete) + quality metrics
        OCR->>R: Push to LLM stream
    end
    
    Note over F: Results with quality warnings
    F->>U: Show results + quality banner
    
    alt User wants to re-upload
        U->>F: Click "Re-upload"
        F->>A: POST /api/job/v1/jobs/{id}/reprocess
        Note over A,S: Delete old file, upload new
        A-->>F: {status: "pending"}
        F->>U: Show "Processing..."
    end
```
