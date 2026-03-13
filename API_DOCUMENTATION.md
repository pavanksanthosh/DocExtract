# Invoice Extraction Platform - API Documentation

## Base URL

```
http://localhost:8000
```

All API requests go through the API Server (port 8000), which handles authentication and routes to internal services.

## Authentication

### JWT Token Authentication

Include JWT token in Authorization header:

```
Authorization: Bearer <access_token>
```

### Personal Access Token (PAT)

Alternative authentication using PAT:

```
Authorization: Bearer sk_live_<token>
```

## API Endpoints

### Authentication

#### POST /api/auth/v1/auth/signup

Create a new user account.

**Request:**
```json
{
  "email": "user@example.com",
  "password": "securepassword123"
}
```

**Response:** `200 OK`
```json
{
  "data": {
    "user_id": 1,
    "email": "user@example.com"
  }
}
```

#### POST /api/auth/v1/auth/login

Authenticate user and receive tokens.

**Request:**
```json
{
  "email": "user@example.com",
  "password": "securepassword123"
}
```

**Response:** `200 OK`
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "refresh_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "token_type": "bearer"
}
```

#### POST /api/auth/v1/auth/refresh

Refresh access token using refresh token.

**Request:**
```json
{
  "refresh_token": "eyJ0eXAiOiJKV1QiLCJhbGc..."
}
```

**Response:** `200 OK`
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "refresh_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "token_type": "bearer"
}
```

#### GET /api/auth/v1/auth/me

Get current user information.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": {
    "id": 1,
    "email": "user@example.com",
    "role": "user",
    "created_at": "2026-03-12T10:00:00Z"
  }
}
```

### Personal Access Tokens

#### POST /api/auth/v1/auth/pat

Create a new PAT token.

**Headers:** `Authorization: Bearer <token>`

**Request:**
```json
{
  "name": "My API Token",
  "expires_in_days": 90
}
```

**Response:** `200 OK`
```json
{
  "id": 1,
  "name": "My API Token",
  "token": "sk_live_abc123...",
  "expires_at": "2026-06-10T10:00:00Z",
  "created_at": "2026-03-12T10:00:00Z"
}
```

**Note:** Token value is only shown once on creation.

#### GET /api/auth/v1/auth/pat

List all PAT tokens for current user.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": [
    {
      "id": 1,
      "name": "My API Token",
      "expires_at": "2026-06-10T10:00:00Z",
      "last_used_at": "2026-03-12T11:00:00Z",
      "created_at": "2026-03-12T10:00:00Z"
    }
  ]
}
```

#### DELETE /api/auth/v1/auth/pat/{token_id}

Revoke a PAT token.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": {
    "message": "Token revoked"
  }
}
```

### Invoice Upload

#### POST /api/upload/v1/invoices

Upload a single invoice file.

**Headers:** 
- `Authorization: Bearer <token>`
- `Content-Type: multipart/form-data`

**Request:**
```
file: <binary file data>
```

**Supported formats:** PDF, PNG, JPG, JPEG  
**Max file size:** 10MB

**Response:** `200 OK`
```json
{
  "data": {
    "job_id": "inv_abc123xyz",
    "filename": "invoice.pdf",
    "status": "pending"
  }
}
```

#### POST /api/upload/v1/invoices/bulk

Upload multiple invoice files.

**Headers:** 
- `Authorization: Bearer <token>`
- `Content-Type: multipart/form-data`

**Request:**
```
files: <multiple binary file data>
```

**Response:** `200 OK`
```json
{
  "data": {
    "batch_id": "batch_xyz789",
    "total_files": 5,
    "jobs": [
      {
        "job_id": "inv_abc123",
        "filename": "invoice1.pdf",
        "status": "pending"
      },
      {
        "job_id": "inv_def456",
        "filename": "invoice2.pdf",
        "status": "pending"
      }
    ]
  }
}
```

### Job Management

#### GET /api/job/v1/invoices/{job_id}

Get job status and extraction results.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": {
    "job_id": "inv_abc123",
    "filename": "invoice.pdf",
    "status": "completed",
    "error_message": null,
    "created_at": "2026-03-12T10:00:00Z",
    "completed_at": "2026-03-12T10:01:30Z",
    "result": {
      "invoice_number": "INV-2024-001",
      "date": "2024-03-01",
      "vendor": "Acme Corp",
      "total": 1250.00,
      "currency": "USD",
      "confidence": 0.95,
      "line_items": [
        {
          "description": "Product A",
          "quantity": 10,
          "unit_price": 100.00,
          "total": 1000.00
        },
        {
          "description": "Product B",
          "quantity": 5,
          "unit_price": 50.00,
          "total": 250.00
        }
      ]
    }
  }
}
```

**Status values:**
- `pending`: Job created, waiting for processing
- `processing`: OCR in progress
- `ocr_complete`: OCR completed, LLM extraction in progress
- `llm_complete`: LLM extraction completed, validation in progress
- `completed`: Processing completed successfully
- `failed`: Processing failed (see error_message)

#### GET /api/job/v1/invoices

List user's invoices with pagination.

**Headers:** `Authorization: Bearer <token>`

**Query Parameters:**
- `page` (optional): Page number (default: 1)
- `limit` (optional): Items per page (default: 50, max: 100)
- `status` (optional): Filter by status

**Response:** `200 OK`
```json
{
  "data": [
    {
      "job_id": "inv_abc123",
      "filename": "invoice.pdf",
      "status": "completed",
      "created_at": "2026-03-12T10:00:00Z",
      "completed_at": "2026-03-12T10:01:30Z"
    }
  ],
  "total": 42,
  "page": 1,
  "limit": 50
}
```

#### GET /api/job/v1/batches/{batch_id}

Get batch processing status.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": {
    "batch_id": "batch_xyz789",
    "total_files": 5,
    "completed": 3,
    "failed": 1,
    "status": "processing",
    "created_at": "2026-03-12T10:00:00Z"
  }
}
```

#### GET /api/job/v1/batches/{batch_id}/results

Get all results for a batch.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": [
    {
      "job_id": "inv_abc123",
      "filename": "invoice1.pdf",
      "status": "completed",
      "result": { /* extraction result */ }
    },
    {
      "job_id": "inv_def456",
      "filename": "invoice2.pdf",
      "status": "failed",
      "error_message": "OCR confidence below threshold"
    }
  ]
}
```

### Configuration (Admin Only)

#### GET /api/config/v1/config

Get system configuration.

**Headers:** `Authorization: Bearer <admin_token>`

**Response:** `200 OK`
```json
{
  "data": {
    "llm_model": "gpt-3.5-turbo",
    "llm_temperature": 0.1,
    "ocr_confidence_threshold": 0.7,
    "validation_timeout_seconds": 30
  }
}
```

#### PUT /api/config/v1/config

Update system configuration.

**Headers:** `Authorization: Bearer <admin_token>`

**Request:**
```json
{
  "config": {
    "llm_model": "gpt-4",
    "llm_temperature": 0.1,
    "ocr_confidence_threshold": 0.75
  }
}
```

**Response:** `200 OK`
```json
{
  "data": {
    "message": "Configuration updated successfully"
  }
}
```

#### POST /api/config/v1/config/llm-keys

Add LLM API key.

**Headers:** `Authorization: Bearer <admin_token>`

**Request:**
```json
{
  "key": "sk-...",
  "provider": "openai"
}
```

**Response:** `200 OK`
```json
{
  "data": {
    "id": 1,
    "provider": "openai",
    "created_at": "2026-03-12T10:00:00Z"
  }
}
```

#### GET /api/config/v1/config/llm-keys

List LLM API keys (without revealing actual keys).

**Headers:** `Authorization: Bearer <admin_token>`

**Response:** `200 OK`
```json
{
  "data": [
    {
      "id": 1,
      "provider": "openai",
      "updated_at": "2026-03-12T10:00:00Z"
    }
  ]
}
```

#### DELETE /api/config/v1/config/llm-keys/{key_id}

Delete LLM API key.

**Headers:** `Authorization: Bearer <admin_token>`

**Response:** `200 OK`
```json
{
  "data": {
    "message": "LLM API key deleted successfully"
  }
}
```

### Dashboard

#### GET /api/dashboard

Get aggregated dashboard data.

**Headers:** `Authorization: Bearer <token>`

**Response:** `200 OK`
```json
{
  "data": {
    "recent_invoices": [
      {
        "job_id": "inv_abc123",
        "filename": "invoice.pdf",
        "status": "completed",
        "created_at": "2026-03-12T10:00:00Z"
      }
    ],
    "user": {
      "id": 1,
      "email": "user@example.com",
      "role": "user"
    }
  }
}
```

## Error Responses

All errors follow a consistent format:

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable error message",
    "details": {
      /* Additional error context */
    }
  }
}
```

### Common Error Codes

**Authentication Errors (401):**
- `INVALID_CREDENTIALS`: Wrong email/password
- `TOKEN_EXPIRED`: JWT token expired
- `TOKEN_INVALID`: JWT token malformed
- `TOKEN_REVOKED`: PAT token revoked
- `MISSING_USER_CONTEXT`: User context not found

**Authorization Errors (403):**
- `INSUFFICIENT_PERMISSIONS`: User lacks required permissions
- `ADMIN_ONLY`: Endpoint requires admin role

**Validation Errors (422):**
- `INVALID_FILE_TYPE`: Unsupported file format
- `FILE_TOO_LARGE`: File exceeds 10MB limit
- `MISSING_REQUIRED_FIELD`: Required field not provided
- `INVALID_EMAIL_FORMAT`: Email format invalid
- `WEAK_PASSWORD`: Password doesn't meet requirements

**Not Found Errors (404):**
- `JOB_NOT_FOUND`: Job ID doesn't exist
- `BATCH_NOT_FOUND`: Batch ID doesn't exist
- `USER_NOT_FOUND`: User doesn't exist
- `TOKEN_NOT_FOUND`: Token not found

**Rate Limiting (429):**
- `RATE_LIMIT_EXCEEDED`: Too many requests (100 req/min per user)

**Server Errors (500):**
- `UPLOAD_FAILED`: File upload failed
- `DATABASE_ERROR`: Database operation failed
- `REDIS_ERROR`: Redis operation failed
- `S3_ERROR`: S3 operation failed

## Rate Limiting

- **Rate:** 100 requests per minute per user
- **Response:** 429 Too Many Requests with `Retry-After` header

## Internal Architecture

### API Server Pattern

The API Server (port 8000) acts as a Backend-for-Frontend (BFF):
- Single entry point for all frontend requests
- Validates JWT/PAT tokens once
- Forwards trusted user context to internal services via headers:
  - `X-User-ID`: User identifier
  - `X-User-Role`: User role (user/admin)
  - `X-Request-ID`: Unique request identifier
  - `X-Internal-Token`: Shared secret for service verification

### Internal Services

Internal services (ports 8001-8005) are NOT exposed directly:
- Verify `X-Internal-Token` header
- Trust user context from API server
- No CORS configuration needed
- No JWT validation needed

## Interactive API Documentation

Visit http://localhost:8000/docs for interactive Swagger UI documentation where you can test all endpoints.
