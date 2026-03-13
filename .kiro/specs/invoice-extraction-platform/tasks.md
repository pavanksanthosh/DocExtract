# Implementation Plan

## Overview

This implementation plan breaks down the Invoice Extraction Platform into discrete, manageable coding tasks. Each task builds incrementally on previous tasks, following the Phase 1 local development scope with FastAPI API server architecture. All context documents (requirements.md, design.md, phase1-plan.md) will be available during implementation.

**Key Architectural Note**: This implementation uses a FastAPI API server as the single entry point for all frontend requests. The API server validates JWT/PAT tokens and forwards trusted user context to internal services via headers (X-User-ID, X-User-Role, X-Request-ID, X-Internal-Token). Internal backend services verify the internal token and do NOT require CORS configuration or JWT validation.

## Task List

- [x] 1. Set up project structure and infrastructure
  - Create root directory structure with bff, services, workers, frontend, and shared folders
  - Set up Docker Compose configuration with FastAPI API server, PostgreSQL, Redis, and MinIO
  - Create .env.example with all required environment variables (including INTERNAL_SERVICE_TOKEN)
  - Write docker-compose.yml with all service definitions
  - _Requirements: 11.1, 11.2_

- [ ] 2. Implement FastAPI API server (Backend-for-Frontend) - Port 8000
  - [x] 2.1 Create API server application structure
    - Set up FastAPI app with CORS middleware (for frontend)
    - Create config.py for environment variables (JWT_SECRET, INTERNAL_SERVICE_TOKEN, service URLs)
    - Implement health and readiness endpoints
    - _Requirements: 1.1, 1.2, 9.1_
  
  - [x] 2.2 Implement authentication middleware
    - Create JWT/PAT validation middleware
    - Extract user context (user_id, role) from validated tokens
    - Generate unique request_id for each request
    - Store user in request state
    - _Requirements: 1.2, 1.4_
  
  - [x] 2.3 Implement internal service communication utilities
    - Create HTTP client for calling internal services
    - Create function to add internal headers (X-User-ID, X-User-Role, X-Request-ID, X-Internal-Token)
    - Implement retry logic with exponential backoff
    - _Requirements: 8.1_
  
  - [x] 2.4 Implement rate limiting middleware
    - Add rate limiting (100 req/min per user)
    - Return 429 with Retry-After header when limit exceeded
    - _Requirements: 9.1_
  
  - [x] 2.5 Implement proxy endpoints for auth service
    - POST /api/auth/v1/auth/signup → auth-service
    - POST /api/auth/v1/auth/login → auth-service
    - POST /api/auth/v1/auth/refresh → auth-service
    - POST /api/auth/v1/auth/pat → auth-service (authenticated)
    - GET /api/auth/v1/auth/pat → auth-service (authenticated)
    - DELETE /api/auth/v1/auth/pat/{token_id} → auth-service (authenticated)
    - GET /api/auth/v1/auth/me → auth-service (authenticated)
    - _Requirements: 1.1, 1.2, 1.3, 7.1_
  
  - [x] 2.6 Implement proxy endpoints for upload service
    - POST /api/upload/v1/invoices → upload-service (authenticated)
    - POST /api/upload/v1/invoices/bulk → upload-service (authenticated)
    - _Requirements: 2.1, 4.1_
  
  - [x] 2.7 Implement proxy endpoints for job service
    - GET /api/job/v1/invoices/{job_id} → job-service (authenticated)
    - GET /api/job/v1/batches/{batch_id} → job-service (authenticated)
    - GET /api/job/v1/batches/{batch_id}/results → job-service (authenticated)
    - GET /api/job/v1/invoices → job-service (authenticated)
    - _Requirements: 3.1, 4.4_
  
  - [x] 2.8 Implement proxy endpoints for config service
    - GET /api/config/v1/config → config-service (admin only)
    - PUT /api/config/v1/config → config-service (admin only)
    - POST /api/config/v1/config/llm-keys → config-service (admin only)
    - GET /api/config/v1/config/llm-keys → config-service (admin only)
    - DELETE /api/config/v1/config/llm-keys/{key_id} → config-service (admin only)
    - _Requirements: 10.1, 10.3_
  
  - [x] 2.9 Implement aggregation endpoint for dashboard
    - GET /api/dashboard → aggregate data from job-service (authenticated)
    - Combine recent invoices and statistics into single response
    - _Requirements: 6.4_
  
  - [x] 2.10 Create Dockerfile for API server
    - Write multi-stage Dockerfile
    - Configure health checks
    - Use PORTS to expose port 8000 publicly
    - _Requirements: 11.1_

- [ ] 3. Implement database schema and migrations
  - [ ] 3.1 Create Alembic configuration for database migrations
    - Initialize Alembic in a shared location
    - Configure connection to PostgreSQL
    - _Requirements: 1.5, 11.1_
  
  - [ ] 3.2 Create database models and initial migration
    - Write SQLAlchemy models for all tables (users, api_tokens, jobs, batches, invoice_results, invoice_line_items, system_config, audit_logs)
    - Create initial Alembic migration with all tables and indexes
    - _Requirements: 1.5, 2.4, 3.2, 4.3, 4.4, 4.5, 8.4, 10.6_

- [ ] 4. Implement Auth Service (port 8001 - internal only)
  - [x] 4.1 Create FastAPI application structure
    - Set up FastAPI app WITHOUT CORS middleware (API server handles it)
    - Create config.py for environment variables (INTERNAL_SERVICE_TOKEN, JWT_SECRET)
    - Create internal token verification middleware
    - Implement health and readiness endpoints
    - _Requirements: 1.1, 1.2, 1.4_
  
  - [x] 4.2 Implement user signup and login
    - Create Pydantic schemas for signup/login requests
    - Implement password hashing with bcrypt
    - Create repository layer for user database operations
    - Implement signup endpoint (POST /v1/auth/signup)
    - Implement login endpoint (POST /v1/auth/login) with JWT generation
    - Verify X-Internal-Token on protected endpoints
    - _Requirements: 1.1, 1.2, 1.5_
  
  - [x] 4.3 Implement JWT token management
    - Create JWT utility functions (generate, verify, decode)
    - Implement refresh token endpoint (POST /v1/auth/refresh)
    - Implement token validation endpoint (POST /v1/auth/validate) for API server
    - _Requirements: 1.2, 1.4_
  
  - [x] 4.4 Implement PAT token management
    - Create PAT token generation with sk_live_/sk_test_ prefix
    - Implement PAT creation endpoint (POST /v1/auth/pat)
    - Implement PAT listing endpoint (GET /v1/auth/pat)
    - Implement PAT revocation endpoint (DELETE /v1/auth/pat/{token_id})
    - Trust X-User-ID from API server (after verifying X-Internal-Token)
    - _Requirements: 1.3, 1.4, 7.1, 7.2, 7.3, 7.5_
  
  - [x] 4.5 Implement RBAC and user info endpoint
    - Implement get current user endpoint (GET /v1/auth/me)
    - Trust X-User-ID and X-User-Role from API server
    - _Requirements: 1.4, 9.3, 10.1, 10.7_
  
  - [x] 4.6 Create Dockerfile for auth-service
    - Write multi-stage Dockerfile
    - Configure health checks
    - Use EXPOSE (not PORTS) for internal-only access
    - _Requirements: 11.1_

- [ ] 5. Implement Upload Service (port 8002 - internal only)
  - [x] 5.1 Create FastAPI application structure
    - Set up FastAPI app WITHOUT CORS middleware (API server handles it)
    - Create config.py for S3, Redis, and INTERNAL_SERVICE_TOKEN
    - Create internal token verification middleware
    - Implement health and readiness endpoints
    - _Requirements: 2.1, 2.3_
  
  - [x] 5.2 Implement MinIO/S3 client
    - Create S3 utility class using boto3
    - Implement file upload to MinIO
    - Implement file validation (MIME type, size limit 10MB)
    - _Requirements: 2.1, 9.4_
  
  - [x] 5.3 Implement Redis Streams producer
    - Create Redis client utility
    - Implement job queue push function (XADD to invoice:jobs)
    - _Requirements: 2.2, 5.1_
  
  - [x] 5.4 Implement single invoice upload endpoint
    - Create Pydantic schema for upload response
    - Implement POST /v1/invoices endpoint
    - Verify X-Internal-Token header
    - Trust X-User-ID from API server for user context
    - Generate unique job_id (inv_ prefix)
    - Store file in MinIO
    - Create job record in PostgreSQL
    - Push job to Redis queue
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_
  
  - [x] 5.5 Implement bulk invoice upload endpoint
    - Create batch record in PostgreSQL
    - Implement POST /v1/invoices/bulk endpoint
    - Handle multiple file uploads
    - Create individual jobs for each file
    - Verify X-Internal-Token and trust X-User-ID
    - _Requirements: 4.1, 4.2, 4.3_
  
  - [x] 5.6 Create Dockerfile for upload-service
    - Write multi-stage Dockerfile
    - Configure health checks
    - Use EXPOSE (not PORTS) for internal-only access
    - _Requirements: 11.1_

- [ ] 6. Implement Job Service (port 8003 - internal only)
  - [x] 6.1 Create FastAPI application structure
    - Set up FastAPI app WITHOUT CORS middleware (API server handles it)
    - Create config.py with INTERNAL_SERVICE_TOKEN
    - Create internal token verification middleware
    - Implement health and readiness endpoints
    - _Requirements: 3.1_
  
  - [x] 6.2 Implement job status endpoint
    - Create Pydantic schemas for job responses
    - Implement GET /v1/invoices/{job_id} endpoint
    - Verify X-Internal-Token and trust X-User-ID
    - Query job status from PostgreSQL (filtered by user_id for security)
    - Return results if job is completed
    - _Requirements: 3.1, 3.2, 3.3, 3.4_
  
  - [x] 6.3 Implement batch status endpoints
    - Implement GET /v1/batches/{batch_id} endpoint
    - Implement GET /v1/batches/{batch_id}/results endpoint
    - Aggregate job statuses for batch
    - Filter by user_id from X-User-ID header
    - _Requirements: 4.4, 4.5_
  
  - [x] 6.4 Implement invoice listing endpoint
    - Implement GET /v1/invoices with pagination
    - Filter by user_id from X-User-ID header
    - Support status filtering
    - _Requirements: 3.1_
  
  - [x] 6.5 Create Dockerfile for job-service
    - Write multi-stage Dockerfile
    - Configure health checks
    - Use EXPOSE (not PORTS) for internal-only access
    - _Requirements: 11.1_

- [ ] 7. Implement Config Service (port 8005 - internal only)
  - [x] 7.1 Create FastAPI application structure
    - Set up FastAPI app WITHOUT CORS middleware (API server handles it)
    - Create config.py with INTERNAL_SERVICE_TOKEN
    - Create internal token verification middleware
    - Implement health and readiness endpoints
    - _Requirements: 10.1_
  
  - [x] 7.2 Implement encryption utilities
    - Create AES-256 encryption/decryption functions
    - Use environment variable for encryption key
    - _Requirements: 9.2, 10.6_
  
  - [x] 7.3 Implement LLM API key management endpoints
    - Implement POST /v1/config/llm-keys (verify X-User-Role is admin)
    - Implement GET /v1/config/llm-keys (verify X-User-Role is admin)
    - Implement DELETE /v1/config/llm-keys/{key_id} (verify X-User-Role is admin)
    - Encrypt keys before storing in system_config table
    - _Requirements: 10.3, 10.6, 10.7_
  
  - [x] 7.4 Implement system configuration endpoints
    - Implement GET /v1/config (verify X-User-Role is admin)
    - Implement PUT /v1/config (verify X-User-Role is admin)
    - Support configuration keys: llm_model, llm_temperature, ocr_confidence_threshold, validation_timeout_seconds
    - _Requirements: 10.4, 10.5_
  
  - [x] 7.5 Create Dockerfile for config-service
    - Write multi-stage Dockerfile
    - Configure health checks
    - Use EXPOSE (not PORTS) for internal-only access
    - _Requirements: 11.1_

- [ ] 8. Implement Validation Service (port 8004 - internal only)
  - [x] 8.1 Create FastAPI application structure
    - Set up FastAPI app WITHOUT CORS middleware (API server handles it)
    - Create config.py with INTERNAL_SERVICE_TOKEN
    - Implement health and readiness endpoints
    - _Requirements: 5.4_
  
  - [x] 8.2 Implement Redis Streams consumer
    - Create Redis consumer for invoice:llm_results stream
    - Implement consumer group "validation-workers"
    - _Requirements: 5.4_
  
  - [x] 8.3 Implement validation logic
    - Validate required fields (invoice_number, date, total)
    - Validate data types and formats
    - Check confidence threshold
    - Validate line items sum matches total (within 1% tolerance)
    - _Requirements: 3.5, 5.4_
  
  - [x] 8.4 Implement result storage
    - Store validated data in invoice_results table
    - Store line items in invoice_line_items table
    - Update job status to "completed" or "failed"
    - _Requirements: 3.2, 5.4_
  
  - [x] 8.5 Create Dockerfile for validation-service
    - Write multi-stage Dockerfile
    - Configure health checks
    - Use EXPOSE (not PORTS) for internal-only access
    - _Requirements: 11.1_

- [ ] 9. Implement OCR Worker
  - [x] 9.1 Create worker application structure
    - Set up Python application with PaddleOCR
    - Create config.py for Redis and MinIO configuration
    - _Requirements: 5.2_
  
  - [x] 9.2 Implement Redis Streams consumer
    - Create Redis consumer for invoice:jobs stream
    - Implement consumer group "ocr-workers"
    - Implement message acknowledgment
    - _Requirements: 5.1, 5.2_
  
  - [x] 9.3 Implement OCR processing
    - Download invoice file from MinIO
    - Run PaddleOCR on the file
    - Extract text and calculate confidence score
    - Handle errors and retries (3 attempts with exponential backoff)
    - _Requirements: 5.2_
  
  - [x] 9.4 Implement result publishing
    - Push OCR results to invoice:ocr_results stream
    - Update job status to "ocr_complete"
    - Handle failures and update job status to "failed"
    - _Requirements: 5.2, 5.3_
  
  - [x] 9.5 Create Dockerfile for ocr-worker
    - Write Dockerfile with PaddleOCR dependencies
    - Configure for CPU-based processing
    - _Requirements: 11.1_

- [ ] 10. Implement LLM Worker
  - [x] 10.1 Create worker application structure
    - Set up Python application
    - Create config.py for Redis and LLM API configuration
    - _Requirements: 5.3_
  
  - [x] 10.2 Implement Redis Streams consumer
    - Create Redis consumer for invoice:ocr_results stream
    - Implement consumer group "llm-workers"
    - Implement message acknowledgment
    - _Requirements: 5.3_
  
  - [x] 10.3 Implement local SLM client (Qwen2.5-3B Instruct)
    - Install transformers and torch dependencies
    - Create SLM client that loads Qwen/Qwen2.5-3B-Instruct from Hugging Face
    - Implement model loading with caching (load once at startup)
    - Implement inference function with prompt template
    - Add optional quantization support (4-bit/8-bit) for performance
    - _Requirements: 5.3, 10.6_
  
  - [x] 10.4 Implement cloud LLM API client (optional)
    - Create LLM client for cloud providers (OpenAI, Anthropic, etc.)
    - Fetch LLM API key from config-service or database
    - Build prompt template for invoice extraction
    - Only use if API key is configured
    - _Requirements: 5.3, 10.3, 10.5, 10.6_
  
  - [x] 10.5 Implement model selection logic
    - Check if cloud LLM API key is configured in database
    - If configured: use cloud LLM client
    - If not configured: use local SLM client (default)
    - Cache configuration with 60-second TTL
    - _Requirements: 5.3, 10.5, 10.6_
  
  - [x] 10.6 Implement extraction processing
    - Call selected model (SLM or LLM) with OCR text
    - Parse JSON response from model output
    - Handle errors and retries (3 attempts with exponential backoff)
    - _Requirements: 5.3_
  
  - [x] 10.5 Implement result publishing
    - Push extracted data to invoice:llm_results stream
    - Update job status to "llm_complete"
    - Handle failures and update job status to "failed"
    - _Requirements: 5.3_
  
  - [x] 10.7 Create Dockerfile for llm-worker
    - Write multi-stage Dockerfile
    - Install transformers, torch, and model dependencies
    - Pre-download Qwen2.5-3B-Instruct model during build (optional)
    - Configure health checks
    - _Requirements: 11.1_

- [ ] 11. Implement Frontend Application (port 3000)
  - [x] 11.1 Set up Next.js project structure
    - Initialize Next.js 14+ with TypeScript
    - Configure Tailwind CSS
    - Set up folder structure (app, components, lib, types)
    - Configure API base URL to point to gateway (http://localhost/api)
  - [ ] 11.1 Set up Next.js project structure
    - Initialize Next.js 14+ with TypeScript
    - Configure Tailwind CSS
    - Set up folder structure (app, components, lib, types)
    - Configure API base URL to point to API server (http://localhost:8000/api)
    - _Requirements: 6.1, 6.5, 7.1_
  
  - [x] 11.2 Implement authentication context and API client
    - Create AuthContext for user state
    - Create API client with token management pointing to API server
    - Implement token refresh logic
    - Create ProtectedRoute and AdminRoute components
    - _Requirements: 1.2, 10.1, 10.2_
  
  - [x] 11.3 Implement authentication pages
    - Create login page (/login)
    - Create signup page (/signup)
    - Implement form validation
    - Handle authentication errors
    - _Requirements: 1.1, 1.2_
  
  - [x] 11.4 Implement dashboard page
    - Create dashboard layout (/)
    - Display metrics cards (invoices processed, success rate, processing time)
    - Display recent invoices table
    - _Requirements: 6.4_
  
  - [x] 11.5 Implement upload page
    - Create upload page (/upload)
    - Implement drag-and-drop file upload component
    - Support single and multiple file uploads
    - Display upload progress
    - _Requirements: 2.1, 4.1, 6.5_
  
  - [x] 11.6 Implement invoice viewer page
    - Create invoice viewer page (/invoices/{job_id})
    - Display original invoice image (from MinIO)
    - Display extracted fields in editable form
    - Implement save corrections functionality
    - _Requirements: 6.1, 6.2, 6.3_
  
  - [x] 11.7 Implement batch processing pages
    - Create batch list page (/batches)
    - Create batch details page (/batches/{batch_id})
    - Display processing progress
    - Support bulk download of results (JSON)
    - _Requirements: 4.4, 4.5_
  
  - [x] 11.8 Implement API token management page
    - Create token management page (/tokens)
    - Implement PAT creation form with expiration configuration
    - Display token list with metadata
    - Implement token revocation
    - Show token value once on creation
    - _Requirements: 7.1, 7.2, 7.3, 7.4_
  
  - [x] 11.9 Implement admin configuration pages
    - Create admin config page (/admin/config)
    - Implement model selection UI:
      - Display current model status (Local SLM or Cloud LLM)
      - Show "Using Qwen2.5-3B Instruct (Local)" when no cloud LLM configured
      - Show "Using [Model Name] (Cloud)" when cloud LLM is configured
      - Toggle/switch between local SLM and cloud LLM modes
      - **[Future]** Support selecting different local SLM models (e.g., Llama-3-8B, Mistral-7B, Phi-3, etc.)
    - Implement cloud LLM API key management UI:
      - Add new cloud LLM API key with provider selection (OpenAI, Anthropic, etc.)
      - Select cloud LLM model (GPT-4, GPT-3.5-turbo, Claude-3, etc.)
      - Edit existing cloud LLM configuration
      - Delete/disable cloud LLM API key (reverts to local SLM)
      - Display masked API key for security
    - Implement system parameter configuration UI:
      - Configure temperature settings (for both SLM and LLM)
      - Configure max tokens
      - Configure OCR confidence threshold
      - Configure validation timeout
    - Display worker status showing which model workers are currently using
    - Restrict access to admin role only
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7_
  
  - [x] 11.10 Create Dockerfile for frontend
    - Write multi-stage Dockerfile for Next.js
    - Configure for development mode with hot-reload
    - _Requirements: 11.1_

- [ ] 12. Integration and testing
  - [x] 12.1 Create docker-compose.yml
    - Define API server service (FastAPI) with public port 8000
    - Define all backend services with EXPOSE (not PORTS)
    - Configure proper service dependencies
    - Configure networks and volumes
    - Set up environment variables (including INTERNAL_SERVICE_TOKEN)
    - _Requirements: 11.2_
  
  - [x] 12.2 Write setup documentation
    - Create README.md with setup instructions
    - Document environment variables in .env.example
    - Add troubleshooting guide
    - Document API server architecture and internal token pattern
    - _Requirements: 11.2_
  
  - [ ] 12.3 End-to-end testing
    - Test user signup and login flow via API server
    - Test single invoice upload and extraction via API server
    - Test bulk invoice upload via API server
    - Test PAT token creation and usage via API server
    - Test admin configuration via API server
    - Verify all services communicate correctly through API server with internal tokens
    - Verify CORS works correctly from frontend
    - Verify internal services reject requests without valid X-Internal-Token
    - _Requirements: 1.1, 2.1, 4.1, 7.1, 10.3_

- [ ] 13. Documentation and deployment preparation
  - [x] 13.1 Create API documentation
    - Ensure FastAPI auto-generated docs are accessible (internal only)
    - Document API server routing rules and internal headers
    - Document all endpoints with examples (via API server URLs)
    - Document internal token verification pattern
    - _Requirements: 8.2_
  
  - [x] 13.2 Add logging and monitoring
    - Implement structured JSON logging in all services
    - Add request_id propagation through API server and all services
    - Ensure health and readiness endpoints work
    - Log user context (user_id, role) from internal headers
    - _Requirements: 8.1, 8.2_
  
  - [x] 13.3 Create deployment guide
    - Document Docker Compose deployment steps
    - Add production considerations (add Nginx in front of API server for TLS)
    - Document Phase 2 migration path (mTLS instead of internal token)
    - _Requirements: 11.2_
