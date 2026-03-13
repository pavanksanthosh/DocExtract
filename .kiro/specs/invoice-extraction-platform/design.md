# Design Document

## Overview

The Invoice Extraction Platform is designed as a microservices architecture with 5 backend services, 2 worker types, and a unified frontend application. The system uses REST APIs for synchronous communication and Redis Streams for asynchronous job processing. All services are containerized and orchestrated using Docker Compose for Phase 1 local development.

**Design Principles**:
- Separation of concerns: Each service has a single, well-defined responsibility
- Stateless services: All state stored in PostgreSQL or Redis
- Idempotent workers: Safe to retry failed jobs
- Fail-fast validation: Validate inputs early at API boundaries
- Security by default: Authentication required for all endpoints except signup/login

## Architecture

### System Components

```
┌─────────────────────────────────────────────────────────────┐
│                        Frontend (Next.js)                    │
│                          Port 3000                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐  │
│  │ User Pages   │  │ Admin Pages  │  │ API Client       │  │
│  │ (Dashboard,  │  │ (LLM Config, │  │ (Single Base URL)│  │
│  │  Upload,     │  │  System      │  │   http://api/    │  │
│  │  Viewer)     │  │  Params)     │  │      api/*       │  │
│  └──────────────┘  └──────────────┘  └──────────────────┘  │
└────────────────────────────┬────────────────────────────────┘
                             │ HTTP/JSON (CORS enabled)
                             ▼
                ┌─────────────────────────────┐
                │   FastAPI API server (Gateway)     │
                │         Port 8000           │
                │                             │
                │ - JWT Validation (once)     │
                │ - CORS Configuration        │
                │ - Rate Limiting             │
                │ - Request Routing           │
                │ - Response Aggregation      │
                │ - Error Transformation      │
                │ - Audit Logging             │
                └────────┬────────────────────┘
                         │ Internal Network (No CORS)
                         │ Forwards user context
        ┌────────────────┼────────────────────┬────────────┐
        ▼                ▼                    ▼            ▼
┌──────────────────────────────────────────────────────────────┐
│                Internal Domain Services                       │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐    │
│  │  Auth    │  │  Upload  │  │   Job    │  │Validation│    │
│  │  :8001   │  │  :8002   │  │  :8003   │  │  :8004   │    │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘    │
│  ┌──────────┐                                                │
│  │  Config  │                                                │
│  │  :8005   │                                                │
│  └──────────┘                                                │
└────────────────────────────┬─────────────────────────────────┘
                             │
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
┌──────────────┐     ┌──────────────┐    ┌──────────────┐
│  PostgreSQL  │     │    Redis     │    │    MinIO     │
│   :5432      │     │    :6379     │    │    :9000     │
│              │     │              │    │              │
│ - users      │     │ - Streams:   │    │ - Invoice    │
│ - api_tokens │     │   invoice:   │    │   files      │
│ - jobs       │     │   jobs       │    │   (PDF/IMG)  │
│ - results    │     │              │    │              │
│ - audit_logs │     │              │    │              │
└──────────────┘     └──────┬───────┘    └──────────────┘
                            │
                     ┌──────┴──────┐
                     ▼             ▼
              ┌──────────┐  ┌──────────┐
              │   OCR    │  │   LLM    │
              │  Worker  │  │  Worker  │
              │   x2     │  │   x2     │
              └──────────┘  └──────────┘
```

### Key Architectural Decisions

**API Server Pattern**:
- FastAPI API server acts as single entry point for all frontend requests
- API server validates JWT tokens once and forwards user context to domain services
- Internal domain services are NOT exposed directly to frontend
- CORS configured only at API server level (eliminates per-service CORS complexity)
- API server can aggregate responses from multiple services if needed
- API server shapes data specifically for frontend needs

**Benefits**:
- Single authentication/authorization point (validate JWT once)
- Can aggregate multiple service calls into single frontend request
- Custom business logic for frontend needs (e.g., dashboard data aggregation)
- Reduced frontend chattiness (fewer round trips)
- Internal services remain private and secure
- Easy to add caching, request transformation, and custom middleware
- Python-based (matches backend stack)
- Flexible and easy to extend with custom logic
- Better error handling and transformation for frontend

### Authentication and Authorization Flow

**External Request Authentication** (Frontend → API server):
1. Frontend sends JWT or PAT token in Authorization header: `Bearer <token>`
2. API server validates token (signature, expiration, revocation)
3. API server resolves user identity (user_id, role, scopes)
4. API server creates trusted internal identity context
5. API server forwards request to internal services with context headers

**Internal Service Communication** (API server → Domain Services):
- API server adds trusted internal headers to all downstream requests:
  - `X-User-ID`: User identifier from validated token
  - `X-User-Role`: User role (user, admin)
  - `X-Request-ID`: Unique request identifier for tracing
  - `X-Internal-Token`: Shared secret to verify request came from API server

**Internal Service Verification**:
- All internal services MUST verify `X-Internal-Token` header
- Internal services MUST NOT blindly trust user headers from internet
- Internal services trust user context ONLY if internal token is valid
- Prevents header injection attacks from malicious clients

**Security Model**:
```
┌─────────────────────────────────────────────────────────┐
│ Frontend                                                 │
│ Sends: Authorization: Bearer <jwt_or_pat>               │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│ API server (Trust Boundary)                                     │
│ 1. Validates JWT/PAT                                     │
│ 2. Extracts user_id, role                               │
│ 3. Generates X-Internal-Token                           │
│ 4. Adds trusted headers                                 │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│ Internal Services                                        │
│ 1. Verify X-Internal-Token (shared secret)              │
│ 2. Trust X-User-ID, X-User-Role if token valid         │
│ 3. Process request with user context                    │
│ 4. NO JWT validation needed (API server already did it)        │
└─────────────────────────────────────────────────────────┘
```

**Configuration**:
- `INTERNAL_SERVICE_TOKEN`: Shared secret between API server and internal services
- Generated once, stored in environment variables
- Minimum 32 characters, cryptographically random
- Rotated periodically (Phase 2: use mTLS instead)

### Data Flow

**Invoice Upload Flow**:
1. User uploads invoice via Frontend
2. Frontend → API server (POST /api/upload/v1/invoices) with `Authorization: Bearer <jwt>`
3. API server validates JWT token and extracts user context (user_id, role)
4. API server generates unique request_id
5. API server forwards request to upload-service with headers:
   - `X-User-ID: 123`
   - `X-User-Role: user`
   - `X-Request-ID: req_abc123`
   - `X-Internal-Token: <shared_secret>`
6. upload-service verifies X-Internal-Token
7. upload-service validates file, stores in MinIO
8. upload-service creates job record in PostgreSQL with user_id
9. upload-service pushes job to Redis Stream (invoice:jobs)
10. upload-service returns job_id to API server
11. API server returns response to Frontend

**Processing Flow**:
1. OCR worker pulls job from Redis Stream
2. OCR worker downloads file from MinIO
3. OCR worker runs PaddleOCR, extracts text
4. OCR worker pushes result to Redis Stream (invoice:ocr_results)
5. LLM worker pulls OCR result from Redis
6. LLM worker calls LLM API with extracted text
7. LLM worker receives structured JSON
8. LLM worker pushes to Redis Stream (invoice:llm_results)
9. validation-service pulls LLM result
10. validation-service validates data quality
11. validation-service stores result in PostgreSQL
12. validation-service updates job status to "completed"

**Status Check Flow**:
1. Frontend polls API server (GET /api/job/v1/invoices/{job_id}) with `Authorization: Bearer <jwt>`
2. API server validates JWT token and extracts user_id
3. API server forwards request to job-service with headers:
   - `X-User-ID: 123`
   - `X-User-Role: user`
   - `X-Request-ID: req_xyz789`
   - `X-Internal-Token: <shared_secret>`
4. job-service verifies X-Internal-Token
5. job-service queries PostgreSQL for job status (filtered by user_id for security)
6. job-service returns status and results (if complete) to API server
7. API server returns response to Frontend

**Dashboard Aggregation Flow** (example of API server benefit):
1. Frontend requests dashboard data (GET /api/dashboard)
2. API server validates JWT token
3. API server calls job-service for recent invoices
4. API server calls job-service for statistics
5. API server aggregates responses into single dashboard payload
6. API server returns combined response to Frontend (single round trip)

## Components and Interfaces

### 0. FastAPI API Server - Port 8000

**Responsibility**: API Gateway and frontend-specific backend logic

**API Endpoints** (exposed to frontend):
```
# Authentication routes (proxied to auth-service)
POST   /api/auth/v1/auth/signup
POST   /api/auth/v1/auth/login
POST   /api/auth/v1/auth/refresh
POST   /api/auth/v1/auth/pat
GET    /api/auth/v1/auth/pat
DELETE /api/auth/v1/auth/pat/{token_id}
GET    /api/auth/v1/auth/me

# Upload routes (proxied to upload-service)
POST   /api/upload/v1/invoices
POST   /api/upload/v1/invoices/bulk

# Job routes (proxied to job-service)
GET    /api/job/v1/invoices/{job_id}
GET    /api/job/v1/batches/{batch_id}
GET    /api/job/v1/batches/{batch_id}/results
GET    /api/job/v1/invoices

# Config routes (proxied to config-service)
GET    /api/config/v1/config
PUT    /api/config/v1/config
POST   /api/config/v1/config/llm-keys
GET    /api/config/v1/config/llm-keys
DELETE /api/config/v1/config/llm-keys/{key_id}

# API server-specific aggregation endpoints
GET    /api/dashboard              - Aggregate dashboard data from multiple services
GET    /api/batch-status/{batch_id} - Aggregate batch status with detailed job info

# Health checks
GET    /health
GET    /ready
```

**Key Features**:
- CORS configuration (single point)
- JWT/PAT token validation (validates once, forwards user context)
- Rate limiting (100 req/min per user)
- Request routing to internal services with trusted headers
- Response aggregation for complex frontend needs
- Error transformation and standardization
- Audit logging with user context
- Request/response caching (optional)
- File upload handling and validation
- Internal service token generation and verification

**Dependencies**:
- All internal domain services (auth, upload, job, config)
- Redis for rate limiting (optional)
- No database access (stateless)
- Shared secret (INTERNAL_SERVICE_TOKEN) for internal service authentication

**Middleware**:
- CORS middleware (allows frontend origin)
- Authentication middleware (validates JWT/PAT, extracts user)
- Internal token middleware (adds X-Internal-Token to downstream requests)
- Rate limiting middleware (per user)
- Request ID middleware (generates unique request_id)
- Request logging middleware (with user context)
- Error handling middleware (transforms errors for frontend)

**Authentication Logic**:
```python
# Middleware: Validate JWT and extract user
async def authenticate_request(request: Request):
    # Extract token from Authorization header
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(401, "Missing or invalid authorization header")
    
    token = auth_header.replace("Bearer ", "")
    
    # Validate JWT token (or PAT)
    user = await validate_token(token)  # Calls auth-service or validates locally
    if not user:
        raise HTTPException(401, "Invalid or expired token")
    
    # Store user in request state
    request.state.user = user
    return user

# Middleware: Add internal headers to downstream requests
def add_internal_headers(user, request_id):
    return {
        "X-User-ID": str(user.id),
        "X-User-Role": user.role,
        "X-Request-ID": request_id,
        "X-Internal-Token": settings.INTERNAL_SERVICE_TOKEN
    }
```

**Internal Service Communication**:
```python
# Example: API server forwards request to upload-service
async def upload_invoice(file, current_user, request_id):
    # Add trusted internal headers
    headers = {
        "X-User-ID": str(current_user.id),
        "X-User-Role": current_user.role,
        "X-Request-ID": request_id,
        "X-Internal-Token": settings.INTERNAL_SERVICE_TOKEN
    }
    
    # Forward to upload-service
    response = await http_client.post(
        f"{UPLOAD_SERVICE_URL}/v1/invoices",
        files={"file": file},
        headers=headers
    )
    return response.json()
```

**Configuration**:
- `INTERNAL_SERVICE_TOKEN`: Shared secret for internal service authentication
- `JWT_SECRET`: Secret for JWT validation (same as auth-service)
- `AUTH_SERVICE_URL`: URL for auth-service (for token validation)
- `UPLOAD_SERVICE_URL`, `JOB_SERVICE_URL`, `CONFIG_SERVICE_URL`: Internal service URLs

### 1. Auth Service (Port 8001 - Internal Only)

**Responsibility**: User authentication, token management, RBAC

**API Endpoints** (Internal - accessed via API server):
```
POST   /v1/auth/signup          - Create new user account
POST   /v1/auth/login           - Authenticate user, return JWT
POST   /v1/auth/refresh         - Refresh access token
POST   /v1/auth/validate        - Validate JWT token (called by API server)
POST   /v1/auth/pat             - Create Personal Access Token
GET    /v1/auth/pat             - List user's PAT tokens
DELETE /v1/auth/pat/{token_id}  - Revoke PAT token
GET    /v1/auth/me              - Get current user info
GET    /health                  - Health check
GET    /ready                   - Readiness check
```

**External Access** (via API server):
```
Frontend calls: http://api:8000/api/auth/v1/auth/login
API server validates and routes to: http://auth-service:8001/v1/auth/login
```

**Dependencies**:
- PostgreSQL for user/token storage
- bcrypt for password hashing
- JWT library for token generation
- NO CORS configuration needed (API server handles it)
- Shared secret (INTERNAL_SERVICE_TOKEN) for verifying API server requests

**Key Logic**:
- Password validation: Min 8 chars, complexity check
- JWT generation: HS256, 15-min expiration, includes user_id and role
- PAT generation: Random 32-byte token, bcrypt hashed, prefix sk_live_ or sk_test_
- Token validation endpoint: Used by API server to validate tokens
- Internal token verification: Verify X-Internal-Token header on all requests
- Trust user context (X-User-ID, X-User-Role) ONLY if X-Internal-Token is valid

**Internal Request Verification**:
```python
# Middleware: Verify internal token
async def verify_internal_token(request: Request):
    internal_token = request.headers.get("X-Internal-Token")
    if not internal_token:
        raise HTTPException(401, "Missing internal token")
    
    if internal_token != settings.INTERNAL_SERVICE_TOKEN:
        raise HTTPException(401, "Invalid internal token")
    
    # Extract trusted user context
    user_id = request.headers.get("X-User-ID")
    user_role = request.headers.get("X-User-Role")
    request_id = request.headers.get("X-Request-ID")
    
    # Store in request state
    request.state.user_id = user_id
    request.state.user_role = user_role
    request.state.request_id = request_id
```

### 2. Upload Service (Port 8002 - Internal Only)

**Responsibility**: Handle file uploads, store to MinIO, create jobs

**API Endpoints** (Internal - accessed via API server):
```
POST   /v1/invoices          - Upload single invoice
POST   /v1/invoices/bulk     - Upload multiple invoices
GET    /health               - Health check
GET    /ready                - Readiness check
```

**External Access** (via API server):
```
Frontend calls: http://api:8000/api/upload/v1/invoices
API server routes to: http://upload-service:8002/v1/invoices (with internal headers)
```

**Dependencies**:
- MinIO (S3 API) for file storage
- Redis Streams for job queue
- PostgreSQL for job metadata
- NO CORS configuration needed (API server handles it)
- Shared secret (INTERNAL_SERVICE_TOKEN) for verifying API server requests

**Key Logic**:
- Verify X-Internal-Token header on all requests
- Trust X-User-ID header ONLY if internal token is valid
- File validation: Check MIME type (PDF, PNG, JPG), max size 10MB
- S3 key generation: `{user_id}/{job_id}/{filename}`
- Job ID generation: `inv_` + random string
- Batch ID generation: `batch_` + random string
- Push to Redis: XADD invoice:jobs with job_id, user_id, s3_key

**Internal Request Verification**:
```python
# Middleware: Verify internal token and extract user context
async def verify_internal_request(request: Request):
    internal_token = request.headers.get("X-Internal-Token")
    if internal_token != settings.INTERNAL_SERVICE_TOKEN:
        raise HTTPException(401, "Unauthorized")
    
    # Trust user context from API server
    user_id = request.headers.get("X-User-ID")
    request.state.user_id = user_id
```
- NO CORS configuration needed (handled by gateway)

**Key Logic**:
- File validation: Check MIME type (PDF, PNG, JPG), max size 10MB
- S3 key generation: `{user_id}/{job_id}/{filename}`
- Job ID generation: `inv_` + random string
- Batch ID generation: `batch_` + random string
- Push to Redis: XADD invoice:jobs with job_id, user_id, s3_key

### 3. Job Service (Port 8003)

**Responsibility**: Job status tracking, result retrieval

**API Endpoints** (Internal - accessed via Gateway):
```
GET    /v1/invoices/{job_id}           - Get job status and results
GET    /v1/batches/{batch_id}          - Get batch status
GET    /v1/batches/{batch_id}/results  - Get all batch results
GET    /v1/invoices                    - List user's invoices (paginated)
GET    /health                         - Health check
GET    /ready                          - Readiness check
```

**External Access** (via Gateway):
```
Frontend calls: http://gateway/api/job/v1/invoices/{job_id}
Gateway routes to: http://job-service:8003/v1/invoices/{job_id}
```

**Dependencies**:
- PostgreSQL for job/result queries
- auth-service for token validation (internal call)
- NO CORS configuration needed (handled by gateway)

**Key Logic**:
- Query optimization: Use indexes on user_id, status, batch_id
- Pagination: Limit 50 results per page
- Result formatting: Join invoice_results with line_items
- Batch aggregation: Count completed/failed jobs

### 4. Validation Service (Port 8004)

**Responsibility**: Validate extracted invoice data

**API Endpoints** (Internal only - NOT exposed via Gateway):
```
POST   /v1/validate          - Validate invoice data (internal)
GET    /health               - Health check
GET    /ready                - Readiness check
```

**Note**: This service is NOT exposed to frontend. It only consumes from Redis Streams.

**Dependencies**:
- PostgreSQL for storing results
- Redis Streams for consuming LLM results
- NO CORS configuration needed (internal only)

**Key Logic**:
- Required field validation: invoice_number, date, total
- Data type validation: date format, numeric total
- Confidence threshold: Reject if OCR confidence <70%
- Line item validation: Sum of line items matches total (within 1% tolerance)
- Store result: Insert into invoice_results and invoice_line_items tables
- Update job status: Set to "completed" or "failed"

### 5. Config Service (Port 8005)

**Responsibility**: System configuration, LLM API key management

**API Endpoints** (Internal - accessed via Gateway):
```
GET    /v1/config                    - Get system config (admin only)
PUT    /v1/config                    - Update system config (admin only)
POST   /v1/config/llm-keys           - Add LLM API key (admin only)
GET    /v1/config/llm-keys           - List LLM API keys (admin only)
DELETE /v1/config/llm-keys/{key_id}  - Delete LLM API key (admin only)
GET    /health                       - Health check
GET    /ready                        - Readiness check
```

**External Access** (via Gateway):
```
Frontend calls: http://gateway/api/config/v1/config
Gateway routes to: http://config-service:8005/v1/config
```

**Dependencies**:
- PostgreSQL for config storage
- auth-service for token validation and role check (internal call)
- AES-256 encryption for sensitive values
- NO CORS configuration needed (handled by gateway)

**Key Logic**:
- Admin-only access: Check user role from JWT
- Encryption: Encrypt LLM API keys before storing
- Configuration keys:
  - llm_api_key (encrypted)
  - llm_model (e.g., "gpt-4")
  - llm_temperature (e.g., 0.1)
  - ocr_confidence_threshold (e.g., 0.7)
  - validation_timeout_seconds (e.g., 30)
- Worker notification: Workers poll config every 60 seconds

### 6. OCR Worker

**Responsibility**: Extract text from invoice images using PaddleOCR

**No API endpoints** (consumer only)

**Dependencies**:
- Redis Streams for job queue
- MinIO for downloading invoice files
- PaddleOCR library
- PostgreSQL for updating job status

**Key Logic**:
- Consumer group: "ocr-workers"
- Pull from stream: XREADGROUP on invoice:jobs
- Download file: Get from MinIO using s3_key
- Run OCR: PaddleOCR with language='en'
- Extract text: Concatenate all detected text blocks
- Calculate confidence: Average confidence of all text blocks
- Push result: XADD to invoice:ocr_results with job_id, text, confidence
- Update status: Set job status to "ocr_complete"
- Retry logic: 3 attempts with exponential backoff (1s, 2s, 4s)
- Error handling: If all retries fail, set job status to "failed"

### 7. LLM Worker

**Responsibility**: Extract structured data from OCR text using language models (local SLM by default, cloud LLM if configured)

**No API endpoints** (consumer only)

**Dependencies**:
- Redis Streams for OCR results
- Qwen2.5-3B Instruct (local SLM) - default
- Optional: Cloud LLM API (OpenAI, Anthropic, etc.) if configured
- PostgreSQL for config (optional LLM API key)
- Transformers library (Hugging Face) for local model inference

**Key Logic**:
- Consumer group: "llm-workers"
- Pull from stream: XREADGROUP on invoice:ocr_results
- Check LLM config: Query config-service or cache from PostgreSQL
- **Default mode (no cloud LLM configured)**:
  - Load Qwen2.5-3B Instruct model locally using transformers
  - Run inference on local CPU/GPU
  - No API key required
- **Cloud LLM mode (if API key configured)**:
  - Use configured cloud LLM (OpenAI, Anthropic, etc.)
  - Call cloud API with API key
- Build prompt: Template with OCR text and expected JSON schema
- Parse response: Extract JSON from model output
- Push result: XADD to invoice:llm_results with job_id, extracted_data
- Update status: Set job status to "llm_complete"
- Retry logic: 3 attempts with exponential backoff
- Error handling: If all retries fail, set job status to "failed"

**Model Selection Logic**:
```python
# Check if cloud LLM is configured
llm_api_key = get_config("llm_api_key")  # Returns None if not set

if llm_api_key:
    # Use cloud LLM
    model_type = get_config("llm_model") or "gpt-4"
    response = call_cloud_llm(model_type, llm_api_key, prompt)
else:
    # Use local SLM (default)
    response = call_local_slm("Qwen/Qwen2.5-3B-Instruct", prompt)
```

**Local SLM Setup**:
- Model: Qwen/Qwen2.5-3B-Instruct from Hugging Face
- Inference: CPU-based (Phase 1), GPU optional (Phase 2)
- Model loading: Load once at worker startup, cache in memory
- Quantization: Optional 4-bit/8-bit quantization for faster inference
- Context window: 32K tokens (sufficient for invoice text)

**Prompt Template**:
```
Extract the following fields from this invoice text:
- invoice_number (string)
- date (YYYY-MM-DD format)
- vendor (string)
- total (number)
- currency (string, e.g., "USD")
- line_items (array of objects with description, quantity, unit_price, total)

Invoice text:
{ocr_text}

Return only valid JSON with no additional text.
```

### 8. Frontend (Port 3000)

**Responsibility**: User interface for invoice processing and admin

**Pages**:
- `/` - Dashboard (metrics, recent invoices)
- `/upload` - Upload page (single/bulk)
- `/invoices` - Invoice list (paginated)
- `/invoices/{job_id}` - Invoice viewer (image + fields)
- `/batches` - Batch list
- `/batches/{batch_id}` - Batch details
- `/tokens` - API token management
- `/admin/config` - System configuration (admin only)
- `/admin/llm-keys` - LLM API key management (admin only)
- `/login` - Login page
- `/signup` - Signup page

**API Configuration**:
```typescript
// Single base URL for all API calls
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost';

// All requests go through gateway
// Example: POST http://localhost/api/auth/v1/auth/login
// Example: POST http://localhost/api/upload/v1/invoices
// Example: GET http://localhost/api/job/v1/invoices/{job_id}
```

**Components**:
- `<AuthProvider>` - Context for user authentication
- `<ProtectedRoute>` - HOC for authenticated routes
- `<AdminRoute>` - HOC for admin-only routes
- `<FileUpload>` - Drag-and-drop file upload
- `<InvoiceViewer>` - Split view (image + fields)
- `<DataTable>` - Reusable table with pagination
- `<MetricsCard>` - Dashboard metric display

**API Client**:
- Axios or Fetch with interceptors
- Automatic token refresh on 401
- Request/response logging
- Error handling with toast notifications
- Single base URL configuration (gateway endpoint)

**State Management**:
- React Context for auth state
- Zustand for global UI state (optional)
- React Query for server state caching

## Data Models

### Database Schema

**users**
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL DEFAULT 'user',  -- 'user' or 'admin'
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_email ON users(email);
```

**api_tokens**
```sql
CREATE TABLE api_tokens (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    scopes TEXT[],  -- e.g., ['read', 'write']
    expires_at TIMESTAMP,
    last_used_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_api_tokens_user_id ON api_tokens(user_id);
CREATE INDEX idx_api_tokens_token_hash ON api_tokens(token_hash);
```

**jobs**
```sql
CREATE TABLE jobs (
    id SERIAL PRIMARY KEY,
    job_id VARCHAR(255) UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    batch_id INTEGER REFERENCES batches(id) ON DELETE SET NULL,
    filename VARCHAR(255) NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'pending',  -- pending, processing, ocr_complete, llm_complete, completed, failed
    s3_key VARCHAR(500) NOT NULL,
    error_message TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMP
);

CREATE INDEX idx_jobs_user_id ON jobs(user_id);
CREATE INDEX idx_jobs_status ON jobs(status);
CREATE INDEX idx_jobs_batch_id ON jobs(batch_id);
CREATE INDEX idx_jobs_job_id ON jobs(job_id);
```

**batches**
```sql
CREATE TABLE batches (
    id SERIAL PRIMARY KEY,
    batch_id VARCHAR(255) UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    total_files INTEGER NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(50) NOT NULL DEFAULT 'processing',  -- processing, completed, partial
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_batches_user_id ON batches(user_id);
CREATE INDEX idx_batches_batch_id ON batches(batch_id);
```

**invoice_results**
```sql
CREATE TABLE invoice_results (
    id SERIAL PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    invoice_number VARCHAR(255),
    date DATE,
    vendor VARCHAR(255),
    total DECIMAL(10, 2),
    currency VARCHAR(10),
    confidence DECIMAL(3, 2),  -- 0.00 to 1.00
    raw_json JSONB,  -- Full LLM response
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_invoice_results_job_id ON invoice_results(job_id);
```

**invoice_line_items**
```sql
CREATE TABLE invoice_line_items (
    id SERIAL PRIMARY KEY,
    invoice_result_id INTEGER NOT NULL REFERENCES invoice_results(id) ON DELETE CASCADE,
    description TEXT,
    quantity DECIMAL(10, 2),
    unit_price DECIMAL(10, 2),
    total DECIMAL(10, 2),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_invoice_line_items_invoice_result_id ON invoice_line_items(invoice_result_id);
```

**system_config**
```sql
CREATE TABLE system_config (
    id SERIAL PRIMARY KEY,
    key VARCHAR(255) UNIQUE NOT NULL,
    value_encrypted TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_system_config_key ON system_config(key);
```

**audit_logs**
```sql
CREATE TABLE audit_logs (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(255) NOT NULL,  -- e.g., 'login', 'upload_invoice', 'update_config'
    resource_type VARCHAR(100),  -- e.g., 'invoice', 'config', 'user'
    resource_id VARCHAR(255),
    details JSONB,
    ip_address VARCHAR(45),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_logs_user_id ON audit_logs(user_id);
CREATE INDEX idx_audit_logs_created_at ON audit_logs(created_at);
CREATE INDEX idx_audit_logs_action ON audit_logs(action);
```

### Redis Streams

**invoice:jobs**
- Fields: job_id, user_id, s3_key, filename
- Consumer group: ocr-workers

**invoice:ocr_results**
- Fields: job_id, text, confidence
- Consumer group: llm-workers

**invoice:llm_results**
- Fields: job_id, extracted_data (JSON string)
- Consumer group: validation-workers

## Error Handling

### Error Response Format

All services return errors in consistent format:
```json
{
  "error": {
    "code": "INVALID_FILE_TYPE",
    "message": "Only PDF and image files are supported",
    "details": {
      "allowed_types": ["application/pdf", "image/png", "image/jpeg"],
      "received_type": "application/zip"
    }
  }
}
```

### Error Codes

**Authentication Errors (401)**:
- `INVALID_CREDENTIALS` - Wrong email/password
- `TOKEN_EXPIRED` - JWT token expired
- `TOKEN_INVALID` - JWT token malformed or invalid signature
- `TOKEN_REVOKED` - PAT token has been revoked

**Authorization Errors (403)**:
- `INSUFFICIENT_PERMISSIONS` - User lacks required role
- `ADMIN_ONLY` - Endpoint requires admin role

**Validation Errors (422)**:
- `INVALID_FILE_TYPE` - Unsupported file format
- `FILE_TOO_LARGE` - File exceeds 10MB limit
- `MISSING_REQUIRED_FIELD` - Required field not provided
- `INVALID_EMAIL_FORMAT` - Email format invalid
- `WEAK_PASSWORD` - Password doesn't meet requirements

**Not Found Errors (404)**:
- `JOB_NOT_FOUND` - Job ID doesn't exist
- `BATCH_NOT_FOUND` - Batch ID doesn't exist
- `USER_NOT_FOUND` - User doesn't exist

**Server Errors (500)**:
- `DATABASE_ERROR` - Database connection or query failed
- `S3_ERROR` - MinIO/S3 operation failed
- `REDIS_ERROR` - Redis operation failed
- `LLM_API_ERROR` - LLM API call failed
- `OCR_ERROR` - PaddleOCR processing failed

### Retry Strategy

**Service-to-Service Calls**:
- Timeout: 30 seconds
- Retries: 3 attempts
- Backoff: Exponential (1s, 2s, 4s)
- Retry on: 5xx errors, timeouts, connection errors
- No retry on: 4xx errors (client errors)

**Worker Processing**:
- Retries: 3 attempts
- Backoff: Exponential (1s, 2s, 4s)
- Retry on: LLM API errors, OCR errors, transient failures
- No retry on: Invalid file format, file not found
- Failed jobs: Mark as "failed" with error message

### Logging

**Log Format** (Structured JSON):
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
    "file_size_bytes": 245678,
    "s3_key": "456/inv_12345/invoice.pdf"
  }
}
```

**Log Levels**:
- DEBUG: Detailed diagnostic info (disabled in production)
- INFO: Normal operations (uploads, processing, completions)
- WARNING: Recoverable issues (retries, low confidence)
- ERROR: Failures (job failures, API errors)
- CRITICAL: System failures (database down, Redis down)

## Testing Strategy

### Unit Tests

**Backend Services**:
- Test business logic in service layer
- Mock database and external dependencies
- Test validation logic
- Test error handling
- Coverage target: 70%

**Frontend**:
- Test components in isolation
- Mock API calls
- Test user interactions
- Test form validation
- Coverage target: 60%

### Integration Tests

**API Endpoints**:
- Test full request/response cycle
- Use test database
- Test authentication/authorization
- Test error responses
- Test pagination

**Worker Processing**:
- Test job consumption from Redis
- Mock OCR and LLM APIs
- Test retry logic
- Test error handling

### Manual Testing

**Phase 1 Focus**:
- Upload single invoice (PDF, PNG, JPG)
- Upload multiple invoices
- View extraction results
- Create/revoke PAT tokens
- Admin: Configure LLM API key
- Admin: Update system parameters

### Test Data

**Sample Invoices**:
- Simple invoice (single page, clear text)
- Complex invoice (multiple pages, tables)
- Low-quality scan (test OCR confidence)
- Non-English invoice (test error handling)
- Invalid file (test validation)

## Security Considerations

### Authentication

- JWT tokens: Short-lived (15 min), refresh token rotation (24-hour expiration)
- PAT tokens: Bcrypt hashed, never stored in plain text
- Password requirements: Min 8 chars, complexity enforced
- Rate limiting: 5 failed login attempts = 15-min lockout

### Authorization

- RBAC: user and admin roles
- Admin endpoints: Check role in JWT claims
- Resource ownership: Users can only access their own invoices
- Token scopes: PAT tokens can have limited permissions (Phase 2)

### Data Protection

- Encryption at rest: AES-256 for LLM API keys
- Encryption in transit: HTTPS (self-signed cert for Phase 1)
- File storage: MinIO with server-side encryption
- Database: PostgreSQL with encrypted connections

### Input Validation

- File uploads: MIME type check, size limit (10MB)
- API inputs: Pydantic schema validation
- SQL injection: Use ORM, no raw SQL
- XSS: Sanitize user inputs in frontend

### Audit Logging

- Log all authentication attempts
- Log all invoice uploads and access
- Log all admin actions
- Retention: 90 days

## Performance Considerations

### Phase 1 Targets (Relaxed)

- API response time: <500ms (p95)
- Invoice processing time: <30s per invoice
- Extraction accuracy: ≥80%
- Concurrent users: 10
- Throughput: 100 invoices/hour

### Optimization Strategies

**Database**:
- Indexes on frequently queried columns
- Connection pooling (max 20 connections)
- Query optimization (avoid N+1 queries)

**Caching**:
- Cache system config in memory (60s TTL)
- Cache user roles in JWT claims
- No distributed caching in Phase 1

**File Storage**:
- Direct upload to MinIO (no intermediate storage)
- Presigned URLs for downloads (Phase 2)

**Workers**:
- Fixed 2 OCR + 2 LLM workers
- CPU-based processing (no GPU in Phase 1)
- Sequential processing (no parallelization)

## Deployment Architecture (Phase 1)

### Docker Compose

**Services**:
```yaml
services:
  # API Gateway
  gateway:
    image: nginx:alpine
    ports: ["80:80"]
    volumes:
      - ./gateway/nginx.conf:/etc/nginx/nginx.conf:ro
    depends_on:
      - auth-service
      - upload-service
      - job-service
      - config-service
    networks:
      - docextract-network
  
  # Infrastructure Services
  postgres:
    image: postgres:15
    ports: ["5432:5432"]
    volumes: [postgres-data:/var/lib/postgresql/data]
    networks:
      - docextract-network
    
  redis:
    image: redis:7
    ports: ["6379:6379"]
    networks:
      - docextract-network
    
  minio:
    image: minio/minio
    ports: ["9000:9000", "9001:9001"]
    volumes: [minio-data:/data]
    command: server /data --console-address ":9001"
    networks:
      - docextract-network
  
  # Backend Services (Internal - not exposed directly)
  auth-service:
    build: ./services/auth
    expose: ["8001"]  # Internal only
    depends_on: [postgres]
    networks:
      - docextract-network
    
  upload-service:
    build: ./services/upload
    expose: ["8002"]  # Internal only
    depends_on: [postgres, redis, minio]
    networks:
      - docextract-network
    
  job-service:
    build: ./services/job
    expose: ["8003"]  # Internal only
    depends_on: [postgres]
    networks:
      - docextract-network
    
  validation-service:
    build: ./services/validation
    expose: ["8004"]  # Internal only
    depends_on: [postgres, redis]
    networks:
      - docextract-network
    
  config-service:
    build: ./services/config
    expose: ["8005"]  # Internal only
    depends_on: [postgres]
    networks:
      - docextract-network
    
  # Workers
  ocr-worker:
    build: ./workers/ocr
    deploy:
      replicas: 2
    depends_on: [redis, minio, postgres]
    networks:
      - docextract-network
    
  llm-worker:
    build: ./workers/llm
    deploy:
      replicas: 2
    depends_on: [redis, postgres]
    networks:
      - docextract-network
    
  # Frontend
  frontend:
    build: ./frontend
    ports: ["3000:3000"]
    depends_on: [gateway]
    environment:
      - NEXT_PUBLIC_API_BASE_URL=http://localhost
    networks:
      - docextract-network

networks:
  docextract-network:
    driver: bridge

volumes:
  postgres-data:
  minio-data:
```

**Key Changes from Direct Exposure**:
- Gateway is the ONLY service with public ports (80)
- Backend services use `expose` instead of `ports` (internal only)
- Frontend connects to gateway, not individual services
- All services on same Docker network for internal communication

### Environment Variables

See `.env.example` for all required variables.

### Health Checks

All services expose:
- `/health` - Liveness probe (returns 200 if service is running)
- `/ready` - Readiness probe (checks dependencies)

### Monitoring (Phase 1)

- Console logs only
- Health check endpoints
- Manual inspection via `docker-compose logs`

## Migration Path to Phase 2

When ready for production:

1. **Infrastructure**:
   - Migrate to Kubernetes
   - Set up managed PostgreSQL (RDS, Cloud SQL)
   - Use managed Redis (ElastiCache, Cloud Memorystore)
   - Use cloud object storage (S3, GCS, Azure Blob)

2. **Monitoring**:
   - Deploy Prometheus + Grafana
   - Set up alerting (PagerDuty, Slack)
   - Implement distributed tracing (Jaeger)

3. **Security**:
   - Use proper TLS certificates (Let's Encrypt)
   - Implement mTLS for service-to-service
   - Use secret management (Vault, AWS Secrets Manager)
   - Enable audit logging with long-term retention

4. **Scaling**:
   - Implement HPA for workers
   - Add read replicas for PostgreSQL
   - Use Redis Cluster for high availability
   - Implement distributed rate limiting

5. **Features**:
   - Add webhook notifications
   - Implement export formats (CSV, Excel)
   - Add GPU support for workers
   - Implement advanced validation rules
