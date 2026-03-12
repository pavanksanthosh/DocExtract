# Invoice Extraction Platform
## Enterprise Product Specification

## 1. Product Overview

The platform provides an API and UI for extracting structured data from invoices.

**Capabilities:**
- Upload invoice images or PDFs (max 10MB per file)
- Extract structured JSON with high accuracy (≥95%)
- Bulk processing with progress tracking
- User authentication with JWT and PAT tokens
- API access with role-based permissions
- Review and correction UI
- Scalable worker processing with auto-scaling
- Admin dashboard for system configuration

**Core technologies:**
- OCR: PaddleOCR
- Extraction: LLM (configurable model)
- Infrastructure: Docker containers
- Orchestration: Redis Streams + workers

**Deployment:**
- Docker Compose (local development)
- Kubernetes optional (production)
- Cloud agnostic

**SLA Targets:**
- System uptime: 99.9%
- API response: <200ms
- Extraction time: <10s per invoice
- Accuracy: ≥95%

## 2. System Architecture

### Service Architecture

The platform consists of:

**Backend Services (REST APIs)**:
- **auth-service** (port 8001): User authentication, JWT/PAT management, RBAC
- **upload-service** (port 8002): Invoice file uploads, S3 storage
- **job-service** (port 8003): Job lifecycle management, status tracking
- **validation-service** (port 8004): Extracted data validation
- **config-service** (port 8005): System configuration, LLM API keys

**Workers (Queue Consumers)**:
- **ocr-worker**: Pulls jobs from Redis, runs PaddleOCR
- **llm-worker**: Extracts structured data using LLM

**Frontend**:
- **Next.js application** (port 3000): User dashboard + admin dashboard (role-based)

**Infrastructure**:
- **PostgreSQL** (port 5432): Primary database
- **Redis** (port 6379): Message queue (Redis Streams)
- **MinIO/S3** (port 9000): Object storage

### Communication Flow

```
┌──────────────────────┐
│   Frontend (3000)    │
│  User + Admin UI     │
└──────────┬───────────┘
           │ REST/JSON
           ▼
┌──────────────────────────────────────────┐
│         Backend Services                  │
│  auth(8001) upload(8002) job(8003)       │
│  validation(8004) config(8005)           │
└──────────┬───────────────────────────────┘
           │
    ┌──────┼──────┐
    ▼      ▼      ▼
┌────────┐ ┌──────────┐ ┌─────────────┐
│Postgres│ │  Redis   │ │   S3/MinIO  │
│ (5432) │ │  (6379)  │ │   (9000)    │
└────────┘ └────┬─────┘ └─────────────┘
                │
         ┌──────┴──────┐
         ▼             ▼
    ┌─────────┐  ┌──────────┐
    │   OCR   │  │   LLM    │
    │ Worker  │  │  Worker  │
    └─────────┘  └──────────┘
```

### Processing Pipeline

1. **Upload**: User uploads invoice → upload-service → S3 + Redis queue
2. **OCR**: ocr-worker pulls job → PaddleOCR → text extraction → Redis
3. **Extraction**: llm-worker pulls OCR result → LLM → structured JSON → Redis
4. **Validation**: validation-service validates data → stores in PostgreSQL
5. **Retrieval**: User queries job-service → returns results from PostgreSQL

## 3. Authentication & Authorization

### User Authentication

**Signup & Login**:
```
POST /auth/signup
{
  "email": "user@example.com",
  "password": "securepassword"  // Min 8 chars, complexity enforced
}

POST /auth/login
{
  "email": "user@example.com",
  "password": "securepassword"
}

Response:
{
  "access_token": "eyJ...",      // 15-minute expiration
  "refresh_token": "eyJ...",     // 24-hour expiration
  "user": {
    "id": 123,
    "email": "user@example.com",
    "role": "user"               // or "admin"
  }
}
```

### API Token Management

**Create PAT Token**:
```
POST /auth/pat
{
  "name": "Production API Key",
  "expires_in_days": 90,         // Optional, default 90
  "scopes": ["read", "write"]    // Optional, default all
}

Response:
{
  "token": "sk_live_xxxxxx",     // Shown only once
  "created_at": "2026-03-11T10:00:00Z",
  "expires_at": "2026-06-09T10:00:00Z"
}
```

**Token Prefixes**:
- Production: `sk_live_`
- Development: `sk_test_`

### Role-Based Access Control

**Roles**:
- `user`: Standard user, can upload/view own invoices
- `admin`: Full access including system configuration

**Admin-Only Features**:
- LLM API key management
- System parameter configuration
- User management
- System-wide metrics

## 4. Invoice Processing APIs

### Upload Single Invoice

```
POST /v1/invoices
Headers:
  Authorization: Bearer <PAT_TOKEN>
  Content-Type: multipart/form-data

Body:
  file: invoice.pdf  // Max 10MB, PDF or image formats

Response (201 Created):
{
  "job_id": "inv_12345",
  "status": "pending",
  "created_at": "2026-03-11T10:00:00Z"
}
```

### Get Invoice Result

```
GET /v1/invoices/{job_id}
Headers:
  Authorization: Bearer <PAT_TOKEN>

Response (200 OK):
{
  "job_id": "inv_12345",
  "status": "completed",  // or "pending", "processing", "failed"
  "result": {
    "invoice_number": "INV-2024-001",
    "date": "2024-03-10",
    "vendor": "Acme Corp",
    "total": 1250.00,
    "currency": "USD",
    "line_items": [
      {
        "description": "Product A",
        "quantity": 2,
        "unit_price": 500.00,
        "total": 1000.00
      },
      {
        "description": "Product B",
        "quantity": 1,
        "unit_price": 250.00,
        "total": 250.00
      }
    ]
  },
  "confidence": 0.95,
  "processing_time_ms": 8500,
  "completed_at": "2026-03-11T10:00:08Z"
}
```

### Bulk Upload

```
POST /v1/invoices/bulk
Headers:
  Authorization: Bearer <PAT_TOKEN>
  Content-Type: multipart/form-data

Body:
  files: [invoice1.pdf, invoice2.pdf, ...]  // or ZIP file

Response (201 Created):
{
  "batch_id": "batch_123",
  "total_files": 100,
  "created_at": "2026-03-11T10:00:00Z"
}
```

### Batch Status

```
GET /v1/batches/{batch_id}
Headers:
  Authorization: Bearer <PAT_TOKEN>

Response (200 OK):
{
  "batch_id": "batch_123",
  "status": "processing",
  "total": 100,
  "completed": 45,
  "failed": 2,
  "progress_percent": 47,
  "estimated_completion": "2026-03-11T10:15:00Z"
}
```

### Batch Results

```
GET /v1/batches/{batch_id}/results
Headers:
  Authorization: Bearer <PAT_TOKEN>

Response (200 OK):
{
  "batch_id": "batch_123",
  "results": [
    {
      "job_id": "inv_12345",
      "filename": "invoice1.pdf",
      "status": "completed",
      "result": { ... }
    },
    {
      "job_id": "inv_12346",
      "filename": "invoice2.pdf",
      "status": "completed",
      "result": { ... }
    }
  ]
}
```

### Rate Limits

- Standard API calls: 100 requests/minute per user
- Bulk uploads: 10 requests/hour per user
- Admin users: No rate limits

## 5. Job Processing Architecture

### Processing Flow

1. **Upload** → Invoice file stored in S3, job created in PostgreSQL
2. **Queue** → Job pushed to Redis Streams (`invoice:jobs`)
3. **OCR** → Worker pulls job, runs PaddleOCR, extracts text
4. **LLM** → Worker pulls OCR result, sends to LLM, gets structured JSON
5. **Validation** → Validates extracted data (required fields, data types)
6. **Storage** → Stores result in PostgreSQL, updates job status
7. **Notification** → (Optional) Webhook notification to user

### Job States

- `pending`: Job created, waiting in queue
- `processing`: Worker actively processing
- `completed`: Successfully extracted and validated
- `failed`: Processing failed (with error details)

### Retry Strategy

- Transient failures: 3 retries with exponential backoff (1s, 2s, 4s)
- Permanent failures: Moved to dead letter queue for manual review
- Workers are idempotent: Can safely retry same job

### Worker Scaling

- **Auto-scaling**: Based on queue depth
  - Queue depth <100: Minimum workers (2 OCR, 2 LLM)
  - Queue depth >100: Scale up (max 10 OCR, 10 LLM)
- **Resource allocation**: 1 CPU core, 2GB RAM per worker
- **GPU support**: Optional for faster OCR/LLM inference

## 6. Database Design

**Primary Database**: PostgreSQL

### Core Tables

**users**
- id (PK), email, password_hash, role, created_at, updated_at

**api_tokens**
- id (PK), user_id (FK), token_hash, name, scopes, expires_at, last_used_at, created_at

**jobs**
- id (PK), job_id (unique), user_id (FK), batch_id (FK, nullable), filename, status, s3_key, created_at, updated_at, completed_at

**invoice_results**
- id (PK), job_id (FK), invoice_number, date, vendor, total, currency, confidence, raw_json, created_at

**invoice_line_items**
- id (PK), invoice_result_id (FK), description, quantity, unit_price, total, created_at

**batches**
- id (PK), batch_id (unique), user_id (FK), total_files, completed, failed, status, created_at, updated_at

**system_config**
- id (PK), key, value_encrypted, updated_by (FK), updated_at

**audit_logs**
- id (PK), user_id (FK), action, resource_type, resource_id, details, ip_address, created_at

### Indexes

- `idx_jobs_user_id` on jobs(user_id)
- `idx_jobs_status` on jobs(status)
- `idx_jobs_batch_id` on jobs(batch_id)
- `idx_api_tokens_user_id` on api_tokens(user_id)
- `idx_audit_logs_user_id` on audit_logs(user_id)
- `idx_audit_logs_created_at` on audit_logs(created_at)

## 7. User Interface

The UI is a modern SaaS dashboard built with Next.js, TypeScript, and Tailwind CSS.

### Dashboard (User View)

**Metrics Cards**:
- Total invoices processed
- Average processing time
- Success rate
- Current month usage

**Recent Invoices Table**:
- Filename, status, date processed, confidence score
- Quick actions: View, Download JSON, Re-process

### Upload Page

**Features**:
- Drag-and-drop invoice upload
- File validation (type, size)
- Progress bar with real-time status
- Bulk upload via ZIP file
- Upload history

### Invoice Viewer

**Layout**:
- Left: Original invoice image (zoomable)
- Right: Extracted fields (editable)
  - Invoice number, date, vendor
  - Total amount, currency
  - Line items table

**Actions**:
- Save corrections
- Download JSON
- Export to CSV
- Re-process invoice

### Batch Processing

**Features**:
- Upload multiple invoices
- Real-time progress tracking
- Individual job status
- Bulk download results (JSON/CSV)
- Filter by status (completed, failed, processing)

### API Token Management

**Features**:
- Create new PAT tokens with custom expiration
- View token list (masked values)
- Revoke tokens
- View usage statistics per token
- Copy token to clipboard (shown once on creation)

### Admin Dashboard (Admin Role Only)

**LLM Configuration**:
- Add/update/delete LLM API keys (encrypted storage)
- Select LLM model (GPT-4, Claude, etc.)
- Configure temperature, max tokens
- Test LLM connection

**System Parameters**:
- OCR confidence threshold
- Validation rules
- Timeout settings
- Worker scaling parameters

**User Management**:
- View all users
- Assign roles
- Disable/enable accounts

**System Metrics**:
- Real-time queue depth
- Worker status and health
- Error rates and latency (p50, p95, p99)
- Storage usage

**Note**: Admin routes (`/admin/*`) are only visible to users with admin role. Navigation menu dynamically shows/hides admin options based on user role.

## 8. Security & Compliance

### Data Security

**Encryption**:
- In transit: TLS 1.3 for all HTTPS communication
- At rest: AES-256 for sensitive fields (API keys, LLM keys, tokens)
- Invoice files: Server-side encryption in S3

**Authentication**:
- JWT access tokens: 15-minute expiration
- Refresh tokens: 24-hour expiration with rotation
- PAT tokens: Bcrypt hashed, configurable expiration
- Password requirements: Min 8 characters, complexity enforced

**Authorization**:
- Role-based access control (RBAC)
- Principle of least privilege
- Admin-only endpoints protected

### Audit Logging

**Logged Events**:
- All authentication attempts (success/failure)
- Invoice uploads and access
- Admin configuration changes
- User management actions
- API token creation/revocation

**Retention**: 90 days minimum

### Rate Limiting

- API calls: 100 requests/minute per user
- Bulk uploads: 10 requests/hour per user
- Admin users: Exempt from rate limits
- Response: 429 Too Many Requests with Retry-After header

### Input Validation

- File uploads: MIME type and size validation (max 10MB)
- All API inputs: Pydantic schema validation
- SQL injection prevention: ORM only, no raw SQL
- XSS prevention: Input sanitization

### Compliance Considerations

- PII handling: Invoice data encrypted at rest
- Data retention: Configurable per user/organization
- Right to deletion: API endpoint for data removal
- Access logs: Track who accessed what invoice

## 9. Monitoring & Observability

### Metrics (Prometheus)

**System Metrics**:
- Request count, latency (p50, p95, p99)
- Error rate by endpoint
- Queue depth (Redis Streams)
- Worker health and count

**Business Metrics**:
- Invoices processed per hour/day
- Average OCR confidence score
- Extraction accuracy rate
- Processing time distribution

**Resource Metrics**:
- CPU and memory usage per service
- Database connection pool usage
- S3 storage usage
- Redis memory usage

### Logging (Structured JSON)

**Log Format**:
```json
{
  "timestamp": "2026-03-11T10:00:00Z",
  "level": "INFO",
  "service": "upload-service",
  "request_id": "req_abc123",
  "user_id": 456,
  "message": "Invoice uploaded successfully",
  "context": {
    "job_id": "inv_12345",
    "filename": "invoice.pdf",
    "file_size_bytes": 245678
  }
}
```

**Correlation**: request_id propagated across all services and workers

### Alerting

**Critical Alerts**:
- Error rate >5% for 5 minutes
- API latency p95 >1 second
- Queue depth >1000 jobs
- Worker failures >3 in 10 minutes
- Database connection failures

**Warning Alerts**:
- OCR confidence <80% for >10% of jobs
- Storage usage >80%
- Memory usage >85%

### Health Checks

**Endpoints**:
- `/health`: Liveness probe (always returns 200 if service is running)
- `/ready`: Readiness probe (checks database, Redis, S3 connectivity)

**Monitoring Stack**:
- Prometheus: Metrics collection
- Grafana: Dashboards and visualization
- Alertmanager: Alert routing and notification

## 10. Deployment Architecture

### Containerization

**All services packaged as Docker containers**:
- Base images: `python:3.11-slim`, `node:20-alpine`
- Multi-stage builds for optimized production images
- Run as non-root user for security
- Health checks included in Dockerfile

**Container Images**:
- auth-service:1.0.0
- upload-service:1.0.0
- job-service:1.0.0
- validation-service:1.0.0
- config-service:1.0.0
- ocr-worker:1.0.0
- llm-worker:1.0.0
- frontend:1.0.0

### Local Development (Docker Compose)

```yaml
services:
  - postgres (PostgreSQL 15)
  - redis (Redis 7)
  - minio (S3-compatible storage)
  - auth-service
  - upload-service
  - job-service
  - validation-service
  - config-service
  - ocr-worker (replicas: 2)
  - llm-worker (replicas: 2)
  - frontend
```

**Features**:
- Volume mounts for hot-reloading
- Shared network for service communication
- Environment variables via `.env` file

### Production Deployment (Kubernetes Optional)

**Deployment Strategy**:
- Rolling updates for zero-downtime
- Resource limits: 1 CPU, 2GB RAM per service
- Resource requests: 0.5 CPU, 1GB RAM per service
- Horizontal Pod Autoscaling (HPA) for workers based on queue depth

**Scaling**:
- Services: 2-5 replicas (load balanced)
- Workers: 2-10 replicas (auto-scale based on queue depth)
- Database: Single instance with read replicas for scaling
- Redis: Single instance (Redis Cluster for high availability)

**Storage**:
- PostgreSQL: Persistent volume (SSD)
- Redis: Persistent volume (optional)
- S3: Managed service (AWS S3, GCS, Azure Blob)

### CI/CD Pipeline

1. **Code Push** → GitHub/GitLab
2. **Build** → Run tests, lint, type check
3. **Docker Build** → Multi-stage build, tag with version
4. **Security Scan** → Scan images for vulnerabilities
5. **Push** → Container registry (Docker Hub, ECR, GCR)
6. **Deploy** → Rolling update to Kubernetes/Docker Swarm
7. **Verify** → Health checks, smoke tests

## 11. Technology Stack Summary

### Backend
- **Language**: Python 3.11+
- **Framework**: FastAPI
- **ORM**: SQLAlchemy
- **Migrations**: Alembic
- **Validation**: Pydantic
- **Async**: asyncio, aiohttp
- **Testing**: pytest

### Frontend
- **Framework**: Next.js 14+ (App Router)
- **Language**: TypeScript (strict mode)
- **Styling**: Tailwind CSS
- **State**: React Context API / Zustand
- **Testing**: Jest, React Testing Library
- **API Client**: Fetch API with custom hooks

### Infrastructure
- **Database**: PostgreSQL 15
- **Cache/Queue**: Redis 7 (Redis Streams)
- **Object Storage**: S3-compatible (MinIO local, AWS S3 production)
- **Containers**: Docker
- **Orchestration**: Docker Compose (local), Kubernetes (production)

### ML/AI
- **OCR**: PaddleOCR
- **LLM**: Configurable (OpenAI GPT-4, Anthropic Claude, etc.)
- **GPU**: Optional for faster inference

### Monitoring
- **Metrics**: Prometheus
- **Visualization**: Grafana
- **Logging**: structlog (JSON format)
- **Tracing**: request_id correlation

## 12. Future Enhancements

### Phase 2 Features
- **Vendor template learning**: Learn invoice patterns per vendor for improved accuracy
- **Active learning**: Human corrections feed back into model training
- **Document classification**: Auto-detect document type (invoice, receipt, PO)
- **Multi-document support**: Process related documents together (PO + Invoice)
- **Webhook notifications**: Real-time notifications on job completion
- **API webhooks**: Callback URLs for async processing updates

### Advanced Features (Deferred)
- **Table Transformer**: Microsoft's transformer-based model for complex table structures
- **LayoutLM**: Document understanding model combining text and layout
- **Multi-language support**: OCR and extraction for non-English invoices
- **Custom field extraction**: User-defined fields beyond standard invoice fields
- **Approval workflows**: Multi-step approval process for extracted data
- **Integration marketplace**: Pre-built integrations with accounting software (QuickBooks, Xero, SAP)

**Note**: Advanced table detection models (Table Transformer, LayoutLM) are not planned for initial implementation. The current PaddleOCR + LLM approach handles most invoice table structures. These will only be considered if there's a demonstrated need for improved table detection accuracy.

## 13. Success Metrics

### Technical KPIs
- System uptime: 99.9%
- API response time: <200ms (p95)
- Extraction time: <10s per invoice
- Extraction accuracy: ≥95%
- OCR confidence: ≥90% average

### Business KPIs
- Invoices processed per day
- User adoption rate
- API usage growth
- Customer satisfaction score
- Time saved vs manual entry

### Operational KPIs
- Mean time to recovery (MTTR): <15 minutes
- Deployment frequency: Daily
- Change failure rate: <5%
- Lead time for changes: <1 day
