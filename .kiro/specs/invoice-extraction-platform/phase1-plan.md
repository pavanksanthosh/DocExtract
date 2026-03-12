# Phase 1: Local Implementation Plan

## Overview

Phase 1 focuses on building a functional MVP that runs entirely on a local machine using Docker Compose. This phase prioritizes core functionality over production-grade features like high availability, advanced monitoring, and enterprise security.

## Included in Phase 1

### API Server

✅ **API Server** (port 8000)
- Single entry point for all frontend requests
- JWT/PAT token validation
- CORS configuration
- Rate limiting (100 req/min per user)
- Forward trusted user context to internal services (X-User-ID, X-User-Role, X-Request-ID, X-Internal-Token)
- Response aggregation (e.g., dashboard endpoint)

### Core Services (All 5 Backend Services - Internal Only)
✅ **auth-service** (port 8001 - internal only)
- User signup/login
- JWT token generation (15-min expiration)
- PAT token management
- Basic RBAC (user/admin roles)
- Internal token verification (X-Internal-Token)

✅ **upload-service** (port 8002 - internal only)
- Single invoice upload
- Bulk upload (multiple files, not ZIP initially)
- Store files in MinIO (local S3)
- Push jobs to Redis queue
- Internal token verification

✅ **job-service** (port 8003 - internal only)
- Job creation and status tracking
- Query job results
- Batch status tracking
- Internal token verification

✅ **validation-service** (port 8004 - internal only)
- Basic validation (required fields, data types)
- Confidence threshold checking
- Internal token verification

✅ **config-service** (port 8005 - internal only)
- Store LLM API keys (encrypted)
- Basic system parameters (confidence threshold, timeout)
- Admin-only endpoints
- Internal token verification

### Workers
✅ **ocr-worker**
- Pull jobs from Redis Streams
- Run PaddleOCR (CPU-based initially)
- Extract text and push to next queue

✅ **llm-worker**
- Pull OCR results from Redis
- Call LLM API (OpenAI/Anthropic)
- Extract structured JSON
- Push to validation

### Frontend
✅ **Next.js Application** (port 3000)
- User dashboard (basic metrics)
- Upload page (drag-and-drop, single/multiple files)
- Invoice viewer (image + extracted fields)
- Batch processing view
- API token management page
- Admin dashboard (LLM config, system params)
- Role-based UI (show/hide admin routes)

### Infrastructure
✅ **PostgreSQL** (port 5432)
- All core tables (users, api_tokens, jobs, invoice_results, etc.)
- Basic indexes

✅ **Redis** (port 6379)
- Redis Streams for job queue
- Simple consumer groups

✅ **MinIO** (port 9000)
- Local S3-compatible storage
- Single bucket for invoices

### Basic Features
✅ Authentication & Authorization
- JWT + PAT tokens
- Password hashing (bcrypt)
- Role-based access (user/admin)

✅ Invoice Processing
- Single invoice upload and extraction
- Bulk processing (sequential, not parallel initially)
- Basic retry logic (3 attempts)

✅ API Endpoints
- All core CRUD operations
- RESTful design with versioning (/v1/)
- Basic error handling

✅ Basic Logging
- Console logging with timestamps
- Basic structured format

## Deferred to Phase 2 (Production)

### Advanced Features
❌ **Nginx Reverse Proxy**
- Defer: Use FastAPI API server for Phase 1
- Phase 2: Add Nginx in front of API server for TLS termination and load balancing

❌ **mTLS for Internal Services**
- Defer: Use shared secret (X-Internal-Token) for Phase 1
- Phase 2: Replace with mutual TLS for production security

❌ **Advanced Monitoring**
- Defer: Prometheus, Grafana, Alertmanager
- Phase 1: Basic console logs and health endpoints only

❌ **Distributed Tracing**
- Defer: OpenTelemetry, Jaeger
- Phase 1: Simple request_id in logs

❌ **Advanced Security**
- Defer: mTLS, advanced encryption, secret management services
- Phase 1: Basic HTTPS (self-signed cert for local), AES-256 for sensitive fields

❌ **High Availability**
- Defer: Multiple replicas, load balancing, failover
- Phase 1: Single instance of each service

❌ **Auto-scaling**
- Defer: HPA based on metrics
- Phase 1: Fixed number of workers (2 OCR, 2 LLM)

❌ **Advanced Audit Logging**
- Defer: Comprehensive audit trail with 90-day retention
- Phase 1: Basic action logging to database

❌ **Webhook Notifications**
- Defer: Real-time webhooks on job completion
- Phase 1: Poll for status

❌ **Advanced Rate Limiting**
- Defer: Distributed rate limiting with Redis
- Phase 1: Simple per-user counter in memory

❌ **Image Scanning**
- Defer: Container vulnerability scanning
- Phase 1: Use base images as-is

❌ **CI/CD Pipeline**
- Defer: Automated testing, building, deployment
- Phase 1: Manual docker-compose up

❌ **Read Replicas**
- Defer: Database read replicas for scaling
- Phase 1: Single PostgreSQL instance

❌ **Dead Letter Queue**
- Defer: Separate DLQ for failed jobs
- Phase 1: Mark jobs as failed in database

❌ **Advanced Validation**
- Defer: Complex business rules, cross-field validation
- Phase 1: Basic required field and type checking

❌ **Invoice Editing**
- Defer: Full CRUD for invoice corrections
- Phase 1: View-only (corrections tracked but not saved)

❌ **Export Formats**
- Defer: CSV, Excel, PDF exports
- Phase 1: JSON download only

❌ **ZIP Upload**
- Defer: Extract and process ZIP files
- Phase 1: Multiple file upload (not zipped)

❌ **GPU Support**
- Defer: GPU acceleration for OCR/LLM
- Phase 1: CPU-based processing

## Phase 1 Architecture

```
┌──────────────────────┐
│   Frontend (3000)    │
│  Next.js (Dev Mode)  │
└──────────┬───────────┘
           │ HTTP
           ▼
┌──────────────────────────────────────────┐
│         Backend Services                  │
│  (FastAPI, single instance each)         │
│  auth(8001) upload(8002) job(8003)       │
│  validation(8004) config(8005)           │
└──────────┬───────────────────────────────┘
           │
    ┌──────┼──────┐
    ▼      ▼      ▼
┌────────┐ ┌──────────┐ ┌─────────────┐
│Postgres│ │  Redis   │ │   MinIO     │
│ (5432) │ │  (6379)  │ │   (9000)    │
│ Single │ │ Single   │ │  Single     │
└────────┘ └────┬─────┘ └─────────────┘
                │
         ┌──────┴──────┐
         ▼             ▼
    ┌─────────┐  ┌──────────┐
    │   OCR   │  │   LLM    │
    │ Worker  │  │  Worker  │
    │  x2     │  │   x2     │
    └─────────┘  └──────────┘
```

## Docker Compose Setup

**Services**:
- postgres (PostgreSQL 15)
- redis (Redis 7)
- minio (MinIO latest)
- auth-service
- upload-service
- job-service
- validation-service
- config-service
- ocr-worker (replicas: 2)
- llm-worker (replicas: 2)
- frontend (Next.js dev server)

**Volumes**:
- postgres-data (persist database)
- minio-data (persist uploaded files)
- redis-data (optional, for queue persistence)

**Networks**:
- Single bridge network for all services

## Development Workflow

1. **Setup**: `docker-compose up -d`
2. **Database**: Auto-migrate on service startup (Alembic)
3. **Frontend**: Hot-reload enabled (volume mount)
4. **Backend**: Hot-reload enabled (volume mount)
5. **Logs**: `docker-compose logs -f <service>`
6. **Teardown**: `docker-compose down -v`

## Environment Variables (.env)

```
# Database
DATABASE_URL=postgresql://postgres:postgres@postgres:5432/invoice_db

# Redis
REDIS_URL=redis://redis:6379

# MinIO (S3)
S3_ENDPOINT=http://minio:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
S3_BUCKET=invoices

# Auth
JWT_SECRET=your-local-dev-secret-key-change-in-production
JWT_ALGORITHM=HS256
JWT_EXPIRATION_MINUTES=15

# LLM (Set via admin UI, stored in DB)
# LLM_API_KEY=<set-via-admin-ui>
# LLM_MODEL=gpt-4
# LLM_TEMPERATURE=0.1

# Service URLs
AUTH_SERVICE_URL=http://auth-service:8001
UPLOAD_SERVICE_URL=http://upload-service:8002
JOB_SERVICE_URL=http://job-service:8003
VALIDATION_SERVICE_URL=http://validation-service:8004
CONFIG_SERVICE_URL=http://config-service:8005

# Logging
LOG_LEVEL=INFO
```

## Testing Strategy (Phase 1)

**Manual Testing**:
- Test each API endpoint using Postman/Insomnia
- Test UI flows manually
- Verify invoice extraction accuracy with sample invoices

**Automated Testing** (Minimal):
- Unit tests for critical business logic only
- No integration tests initially
- No E2E tests initially

**Defer to Phase 2**:
- Comprehensive test coverage (70%)
- Integration tests
- E2E tests
- Load testing
- Security testing

## Success Criteria for Phase 1

✅ User can sign up and log in  
✅ User can create PAT tokens  
✅ User can upload single invoice via UI  
✅ User can upload multiple invoices via UI  
✅ System extracts invoice data with ≥80% accuracy (lower than production target)  
✅ User can view extraction results  
✅ User can download JSON results  
✅ Admin can configure LLM API key  
✅ Admin can set confidence threshold  
✅ System processes invoices in <30s (relaxed from 10s)  
✅ All services run via docker-compose  
✅ Basic error handling works  

## Timeline Estimate

**Phase 1 Development**: 4-6 weeks

- Week 1: Infrastructure setup (Docker Compose, DB schema, Redis)
- Week 2: Auth service + Frontend auth pages
- Week 3: Upload service + Job service + Workers
- Week 4: Validation service + Config service + Admin UI
- Week 5: Invoice viewer + Batch processing UI
- Week 6: Testing, bug fixes, documentation

## Migration to Phase 2 (Production)

When ready for production:
1. Add Prometheus + Grafana for monitoring
2. Implement proper rate limiting with Redis
3. Add distributed tracing
4. Set up CI/CD pipeline
5. Configure Kubernetes manifests
6. Add comprehensive test suite
7. Implement advanced security (mTLS, secret management)
8. Add auto-scaling for workers
9. Set up read replicas for database
10. Implement webhook notifications
