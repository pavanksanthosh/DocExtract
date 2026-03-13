# Requirements Document

## Introduction

The Invoice Extraction Platform is an enterprise-grade system that provides API and UI capabilities for extracting structured data from invoice documents (images and PDFs). The platform leverages OCR technology (PaddleOCR) and LLM-based extraction to convert unstructured invoice documents into structured JSON format. It supports single and bulk processing, user authentication with PAT tokens, a review/correction UI, and scalable worker-based processing architecture.

**Phase 1 Scope**: This document covers the complete system requirements. Phase 1 (local implementation) includes all core functionality with simplified infrastructure (Docker Compose, single instances, basic monitoring). Advanced production features (API Gateway, distributed tracing, auto-scaling, comprehensive monitoring) are deferred to Phase 2. See `phase1-plan.md` for detailed scope.

## Glossary

- **Platform**: The Invoice Extraction Platform system
- **API Server**: The FastAPI service (port 8000) that acts as single entry point for frontend requests, validates JWT/PAT tokens, and forwards trusted user context to internal services
- **Auth Service** (port 8001): The authentication and authorization service managing users, JWT/PAT tokens, and RBAC permissions (internal only)
- **Upload Service** (port 8002): The service responsible for handling invoice file uploads and storing them to Object Store (internal only)
- **Job Management Service** (port 8003): The service that manages processing jobs, their lifecycle, and status tracking (internal only)
- **Validation Service** (port 8004): The service that validates extracted invoice data against quality thresholds (internal only)
- **Config Service** (port 8005): The service that manages system configuration, LLM API keys, and extraction parameters (internal only)
- **OCR Worker**: A worker process that performs optical character recognition using PaddleOCR
- **LLM Worker**: A worker process that extracts structured data using language models (SLM by default, LLM if configured)
- **SLM**: Small Language Model - Qwen2.5-3B Instruct running locally as the default extraction model
- **LLM**: Large Language Model - Optional cloud-based models (OpenAI, Anthropic, etc.) configured via admin UI
- **Review UI**: The web-based user interface for reviewing and correcting extracted data
- **PAT**: Personal Access Token used for API authentication
- **Job Queue**: The message queue system (Redis Streams) for distributing processing tasks
- **Object Store**: The storage system (MinIO for Phase 1 local, S3 for Phase 2 production) where ALL uploaded invoice files are stored - both single and bulk uploads
- **Batch**: A collection of multiple invoices processed together
- **User DB**: PostgreSQL database storing users, tokens, jobs, results, and audit logs
- **Internal Token**: Shared secret (X-Internal-Token header) used to verify requests from API server to internal services

## Requirements

### Requirement 1

**User Story:** As a platform user, I want to create an account and authenticate, so that I can securely access the invoice extraction services

#### Acceptance Criteria

1. THE Platform SHALL provide a user registration endpoint that accepts email and password
2. WHEN a user submits valid credentials, THE Auth Service SHALL generate and return a JWT access token
3. THE Platform SHALL support PAT creation for API access with configurable expiration and scope
4. THE Auth Service SHALL validate JWT tokens and PAT tokens for all protected endpoints
5. THE Platform SHALL store user credentials securely using encryption in the User DB

### Requirement 2

**User Story:** As an API user, I want to upload a single invoice document, so that I can extract structured data from it

#### Acceptance Criteria

1. THE Platform SHALL accept invoice uploads in PDF and image formats via POST endpoint
2. WHEN an invoice is uploaded, THE Upload Service SHALL store the file in the Object Store and return a unique job identifier
3. THE Platform SHALL validate the Authorization header contains a valid Bearer token before processing uploads
4. THE Job Management Service SHALL create a job record with status "processing" upon successful upload
5. THE Platform SHALL respond within 200 milliseconds to upload requests

### Requirement 3

**User Story:** As an API user, I want to retrieve the extraction results for my invoice, so that I can integrate the structured data into my systems

#### Acceptance Criteria

1. THE Platform SHALL provide a GET endpoint that accepts a job identifier and returns extraction results
2. WHEN a job is complete, THE Platform SHALL return structured JSON containing invoice_number, date, total, and line items
3. WHILE a job is processing, THE Platform SHALL return status "processing" without results
4. IF a job fails, THEN THE Platform SHALL return status "failed" with error details
5. THE Platform SHALL maintain extraction accuracy of at least 95 percent

### Requirement 4

**User Story:** As an API user, I want to upload multiple invoices in bulk, so that I can process large volumes efficiently

#### Acceptance Criteria

1. THE Platform SHALL accept bulk uploads via multipart form data or ZIP files
2. WHEN a bulk upload is received, THE Upload Service SHALL create a batch record and return a unique batch identifier
3. THE Job Management Service SHALL create individual jobs for each invoice in the batch
4. THE Platform SHALL provide a batch status endpoint that returns total count and completed count
5. THE Platform SHALL provide a batch results endpoint that returns an array of all extracted invoice data

### Requirement 5

**User Story:** As a system administrator, I want the platform to process invoices through a scalable worker architecture, so that the system can handle varying loads

#### Acceptance Criteria

1. WHEN a job is created, THE Job Management Service SHALL push the job to the Job Queue
2. THE OCR Worker SHALL pull jobs from the queue and perform text extraction using PaddleOCR
3. WHEN OCR is complete, THE LLM Worker SHALL extract structured fields from the OCR text using Qwen2.5-3B Instruct by default
4. WHERE an LLM API key is configured via admin UI, THE LLM Worker SHALL use the configured cloud LLM instead of the local SLM
5. THE Validation Service SHALL verify extracted data meets quality thresholds before marking jobs complete
6. THE Platform SHALL support horizontal scaling of workers based on queue depth **(Phase 2: auto-scaling; Phase 1: fixed 2 OCR + 2 LLM workers)**

**Phase 1 Note**: Fixed number of workers (2 OCR, 2 LLM). Auto-scaling based on queue depth deferred to Phase 2. Default extraction uses local Qwen2.5-3B Instruct SLM; cloud LLM is optional.

### Requirement 6

**User Story:** As a platform user, I want to view and correct extracted invoice data through a web UI, so that I can ensure accuracy

#### Acceptance Criteria

1. THE Review UI SHALL display the original invoice image alongside extracted fields
2. THE Review UI SHALL allow users to edit detected values for invoice_number, date, total, and line items
3. WHEN a user saves corrections, THE Platform SHALL update the stored extraction results
4. THE Review UI SHALL provide a dashboard showing invoices processed, processing time, and success rate
5. THE Review UI SHALL support drag-and-drop invoice uploads with progress tracking

### Requirement 7

**User Story:** As a platform user, I want to manage my API tokens through the web UI, so that I can control API access to my account

#### Acceptance Criteria

1. THE Review UI SHALL provide a dedicated page for creating new PAT tokens with configurable expiration
2. WHEN a user creates a PAT through the UI, THE Platform SHALL display the token value once and store it securely hashed
3. THE Review UI SHALL allow users to revoke existing tokens with immediate effect
4. THE Review UI SHALL display token metadata including creation date, expiration date, last used date, and usage statistics
5. THE Auth Service SHALL reject API requests using revoked tokens

### Requirement 8

**User Story:** As a system operator, I want comprehensive observability, so that I can monitor system health and performance

#### Acceptance Criteria

1. THE Platform SHALL expose metrics for processing latency, OCR confidence, queue depth, and error rate
2. THE Platform SHALL log all API requests with timestamps, user identifiers, and response codes
3. THE Platform SHALL integrate with Prometheus for metrics collection **(Phase 2)**
4. THE Platform SHALL maintain audit logs for all user actions in the audit_logs table
5. THE Platform SHALL achieve 99.9 percent system uptime **(Phase 2 target; Phase 1: best effort)**

**Phase 1 Note**: Basic console logging and health endpoints only. Prometheus/Grafana integration deferred to Phase 2.

### Requirement 9

**User Story:** As a security officer, I want the platform to implement comprehensive security measures, so that sensitive invoice data is protected

#### Acceptance Criteria

1. THE Platform SHALL enforce HTTPS for all API endpoints **(Phase 1: self-signed cert for local)**
2. THE Platform SHALL encrypt sensitive data at rest in the Object Store and databases
3. THE Platform SHALL implement role-based access control for user permissions
4. THE Platform SHALL validate and sanitize all user inputs to prevent injection attacks
5. THE Platform SHALL implement rate limiting at the service level to prevent abuse **(Phase 1: simple in-memory counter; Phase 2: distributed with Redis)**

**Phase 1 Note**: Basic security with self-signed certificates for local development. Production-grade security (mTLS, advanced encryption, distributed rate limiting) deferred to Phase 2.

### Requirement 10

**User Story:** As a system administrator, I want an admin dashboard integrated into the main application, so that I can optionally configure cloud LLM API keys and system parameters

#### Acceptance Criteria

1. THE Platform SHALL provide admin dashboard routes accessible only to users with administrator role
2. THE Review UI SHALL display admin navigation options only to authenticated users with administrator role
3. THE Admin Dashboard SHALL allow administrators to optionally add, update, and delete cloud LLM API keys securely
4. THE Admin Dashboard SHALL provide configuration fields for tuning extraction parameters including confidence thresholds, timeout values, and model selection
5. WHEN an administrator configures a cloud LLM API key, THE Platform SHALL use the cloud LLM for extraction instead of the default local SLM
6. WHEN no cloud LLM is configured, THE Platform SHALL use Qwen2.5-3B Instruct SLM running locally by default
7. WHEN an administrator updates configuration, THE Platform SHALL apply changes to active workers within 60 seconds
8. THE Platform SHALL encrypt cloud LLM API keys at rest in the database using AES-256 encryption
9. THE Auth Service SHALL enforce role-based access control preventing non-admin users from accessing admin endpoints

### Requirement 11

**User Story:** As a developer, I want all services containerized, so that deployment is consistent across environments

#### Acceptance Criteria

1. THE Platform SHALL package each service as a Docker container
2. THE Platform SHALL provide Docker Compose configuration for local development **(Phase 1)**
3. WHERE Kubernetes is used, THE Platform SHALL provide deployment manifests for all services **(Phase 2)**
4. THE Platform SHALL support deployment to cloud-agnostic infrastructure **(Phase 2)**
5. THE Platform SHALL maintain container images in a registry with version tags **(Phase 2)**

**Phase 1 Note**: Docker Compose for local development only. Kubernetes manifests and container registry deferred to Phase 2.
