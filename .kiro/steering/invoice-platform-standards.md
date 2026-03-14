# Architecture and Coding Standards

**IMPORTANT**: Do NOT create unnecessary files like summary documents, architecture overviews, or documentation files unless explicitly requested.

## 1. API server Architecture & Service Communication

**API server Pattern**: FastAPI API server (port 8000) is single entry point. Internal services NOT exposed (use `expose`, not `ports`).

**Auth Flow**:
- Frontend → API server: `Authorization: Bearer <jwt/pat>`
- API server validates token, extracts user_id/role
- API server → Services: Adds headers: `X-User-ID`, `X-User-Role`, `X-Request-ID`, `X-Internal-Token`
- Services verify `X-Internal-Token` before trusting user context

**Internal Service Verification** (required middleware):
```python
async def verify_internal_token(request: Request):
    if request.headers.get("X-Internal-Token") != settings.INTERNAL_SERVICE_TOKEN:
        raise HTTPException(401, "Unauthorized")
    request.state.user_id = request.headers.get("X-User-ID")
    request.state.user_role = request.headers.get("X-User-Role")
```

**Service Communication**: REST/JSON, 30s timeout, 3 retries with exponential backoff

**Async Processing**: Redis Streams, consumer groups, 3 retries (1s, 2s, 4s), DLQ for failures

## 2. Tech Stack

FastAPI (Python 3.11+) | Next.js 14+ (TypeScript) | PostgreSQL + SQLAlchemy | Redis Streams | MinIO (S3) | Docker

## 3. Code Organization

```
service/app/
├── main.py (NO CORS)
├── config.py
├── middleware/internal_auth.py (verify X-Internal-Token)
├── models/ (SQLAlchemy)
├── schemas/ (Pydantic)
├── api/v1/endpoints/
├── services/ (business logic)
└── repositories/ (DB queries)
```

**Separation**: Routes → Services → Repositories → Models

## 4. Coding Standards

**Python**: PEP 8, Black (100 chars), Ruff, type hints required, async/await for I/O  
**TypeScript**: Airbnb guide, Prettier, ESLint strict, camelCase/PascalCase  
**Database**: snake_case, plural tables, always include id/created_at/updated_at, Alembic migrations

## 5. API Standards

**Routing**: `http://bff:8000/api/{service}/v1/{endpoint}` → `http://{service}:800X/v1/{endpoint}`  
**Methods**: GET, POST, PUT, DELETE  
**Response**: `{"data": {...}}` or `{"error": {"code": "...", "message": "..."}}`  
**Status**: 200 OK, 201 Created, 400 Bad Request, 401 Unauthorized, 403 Forbidden, 404 Not Found, 422 Validation, 500 Error  
**Required**: `/health`, `/ready`, `/docs` (internal)

**Env Vars**: `INTERNAL_SERVICE_TOKEN` (all), `JWT_SECRET` (API server/auth), service URLs (API server only)

## 6. Authentication & Authorization

**JWT**: HS256, 15min expiration, includes user_id/role  
**Refresh**: 24hr, hashed in DB, rotation on use  
**PAT**: `sk_live_`/`sk_test_` prefix, bcrypt hashed, 90 days default  
**Passwords**: Min 8 chars, bcrypt cost 12  
**RBAC**: user/admin roles, least privilege

## 7. Security

**Encryption**: TLS 1.3 in transit, AES-256 at rest for sensitive data  
**Validation**: Pydantic schemas, MIME type check, 10MB file limit, ORM only (no raw SQL)  
**Rate Limiting**: API server level, 100 req/min per user, 10 bulk/hr  
**Audit**: Log auth attempts, admin actions, invoice access (90 days retention)

## 8. Observability

**Logging**: Structured JSON (structlog), include timestamp/service/request_id/user_id, never log secrets/PII  
**Errors**: Catch at route level, log with context, return user-friendly messages, use error codes  
**Tracing**: Propagate request_id across all services

## 9. Testing

**Backend**: pytest, 70% coverage, mock external deps  
**Frontend**: Jest + React Testing Library, MSW for API mocks

## 10. Deployment

**Containers**: Multi-stage builds, non-root user, health checks, `expose` for internal services  
**Config**: `.env` for local (never commit), validate on startup  
**Orchestration**: Docker Compose (local), resource limits (1 CPU, 2GB RAM)  
**Scaling**: Horizontal for stateless services, scale workers by queue depth (<100 target)

## 11. Docker Build Guidelines

**Cache Usage**: Do NOT use `--no-cache` flag with `docker build` or `docker-compose build` unless there's a specific reason (e.g., debugging a caching issue or forcing a fresh dependency install). Leverage Docker's layer caching for faster builds.

**Volume Mounts**: All services have their code mounted as volumes in docker-compose.yml. This means:
- For code changes (Python, TypeScript, etc.): Just `docker-compose restart <service>` - NO rebuild needed
- Only rebuild when: Dockerfile changes, requirements.txt/package.json changes, or new system dependencies needed
- Workers (llm-worker, ocr-worker) and services all have `./service:/app` volume mounts
- A restart picks up code changes immediately without the overhead of rebuilding images
