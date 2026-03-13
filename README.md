# Invoice Extraction Platform

Enterprise-grade invoice data extraction platform using OCR and LLM technology. Extracts structured data from invoice documents (PDF/images) with high accuracy.

## Architecture

**Microservices Architecture** with FastAPI API Server pattern:
- **API Server** (port 8000): Single entry point, handles CORS, JWT validation, rate limiting
- **Auth Service** (port 8001): User authentication, JWT/PAT token management
- **Upload Service** (port 8002): File upload to S3, job queue management
- **Job Service** (port 8003): Job status tracking and result retrieval
- **Config Service** (port 8005): System configuration, LLM API key management
- **Validation Service** (port 8004): Data quality validation
- **OCR Worker**: PaddleOCR-based text extraction
- **LLM Worker**: OpenAI-based structured data extraction

**Security**: Internal services verify `X-Internal-Token` header from API server. Only API server is publicly exposed.

## Prerequisites

- Docker & Docker Compose
- Python 3.11+ (for local development)
- OpenAI API key (for LLM extraction)

## Quick Start

### 1. Run Setup Script

```bash
# Make scripts executable and run setup
chmod +x scripts/setup.sh scripts/dev.sh
./scripts/setup.sh
```

This will:
- Create `.env` file from template (edit with your values)
- Build all Docker images
- Start all services
- Wait for databases to be ready
- Run database migrations
- Create MinIO bucket
- Run health checks

### 2. Configure Environment

Edit `.env` file with your values:
```bash
# Required: Set your OpenAI API key for LLM extraction
OPENAI_API_KEY=your-openai-api-key

# Optional: Change default passwords for production
JWT_SECRET=your-super-secret-jwt-key-change-in-production
INTERNAL_SERVICE_TOKEN=internal-service-token-change-in-production
```

### 3. Access Services

- **Frontend**: http://localhost:3000
- **API Server**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs
- **MinIO Console**: http://localhost:9001 (minioadmin/minioadmin123)

### Development Commands

```bash
# Start all services
./scripts/dev.sh start

# Stop all services
./scripts/dev.sh stop

# View logs (all or specific service)
./scripts/dev.sh logs
./scripts/dev.sh logs api

# Rebuild and restart
./scripts/dev.sh rebuild

# Check status
./scripts/dev.sh status

# Open shell in a service
./scripts/dev.sh shell api

# Connect to database
./scripts/dev.sh db

# Connect to Redis
./scripts/dev.sh redis

# Clean up everything
./scripts/dev.sh clean
```

## Environment Variables

### Required Variables

```bash
# Database
DATABASE_URL=postgresql://docextract:docextract@postgres:5432/docextract_db

# Security (CHANGE THESE!)
JWT_SECRET=your-secret-key-change-in-production-min-32-chars
INTERNAL_SERVICE_TOKEN=your-internal-token-min-32-chars-cryptographically-random
ENCRYPTION_KEY=your-encryption-key-32-chars-for-aes256

# LLM Configuration
LLM_API_KEY=your-openai-api-key
LLM_MODEL=gpt-3.5-turbo
```

See `.env.example` for all available configuration options.

## API Usage

### 1. User Signup

```bash
curl -X POST http://localhost:8000/api/auth/v1/auth/signup \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "securepassword"
  }'
```

### 2. Login

```bash
curl -X POST http://localhost:8000/api/auth/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "securepassword"
  }'
```

Response includes `access_token` and `refresh_token`.

### 3. Upload Invoice

```bash
curl -X POST http://localhost:8000/api/upload/v1/invoices \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -F "file=@invoice.pdf"
```

Returns `job_id` for tracking.

### 4. Check Job Status

```bash
curl http://localhost:8000/api/job/v1/invoices/{job_id} \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```

### 5. Create PAT Token

```bash
curl -X POST http://localhost:8000/api/auth/v1/auth/pat \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My API Token",
    "expires_in_days": 90
  }'
```

## Development

### Project Structure

```
.
├── api/                    # API Server (FastAPI)
├── services/
│   ├── auth/              # Auth Service
│   ├── upload/            # Upload Service
│   ├── job/               # Job Service
│   ├── config/            # Config Service
│   └── validation/        # Validation Service
├── workers/
│   ├── ocr/               # OCR Worker (PaddleOCR)
│   └── llm/               # LLM Worker (OpenAI)
├── shared/
│   └── database/          # Shared database models
├── frontend/              # Frontend (Next.js) - TBD
└── docker-compose.yml
```

### Running Individual Services

```bash
# Run specific service
docker-compose up api

# View logs
docker-compose logs -f api

# Restart service
docker-compose restart api
```

### Database Migrations

```bash
# Create new migration
docker-compose exec api alembic revision --autogenerate -m "description"

# Apply migrations
docker-compose exec api alembic upgrade head

# Rollback
docker-compose exec api alembic downgrade -1
```

## Monitoring

### Health Checks

All services expose health endpoints:
- `/health` - Liveness probe
- `/ready` - Readiness probe

```bash
# Check API server health
curl http://localhost:8000/health

# Check all services
docker-compose ps
```

### Logs

```bash
# View all logs
docker-compose logs -f

# View specific service
docker-compose logs -f api

# View worker logs
docker-compose logs -f ocr-worker llm-worker
```

### Redis Streams

```bash
# Access Redis CLI
docker-compose exec redis redis-cli

# Check job queue
XLEN invoice:jobs

# Check OCR results
XLEN invoice:ocr_results

# Check LLM results
XLEN invoice:llm_results
```

## Troubleshooting

### Services Not Starting

```bash
# Check service status
docker-compose ps

# View service logs
docker-compose logs service-name

# Rebuild specific service
docker-compose up --build service-name
```

### Database Connection Issues

```bash
# Check postgres is running
docker-compose ps postgres

# Test connection
docker-compose exec postgres psql -U docextract -d docextract_db -c "SELECT 1;"
```

### Worker Not Processing Jobs

```bash
# Check worker logs
docker-compose logs -f ocr-worker llm-worker

# Check Redis streams
docker-compose exec redis redis-cli XLEN invoice:jobs

# Restart workers
docker-compose restart ocr-worker llm-worker
```

### MinIO Connection Issues

```bash
# Check MinIO is running
docker-compose ps minio

# Access MinIO console
open http://localhost:9001

# Check bucket exists
docker-compose exec minio mc ls local/docextract-invoices
```

## Testing

### Manual API Testing

Use the interactive API docs at http://localhost:8000/docs

### Integration Testing

```bash
# Run end-to-end test
./scripts/test-e2e.sh
```

## Production Deployment

### Security Checklist

- [ ] Change all default passwords and secrets
- [ ] Use strong JWT_SECRET (min 32 chars)
- [ ] Generate cryptographically random INTERNAL_SERVICE_TOKEN
- [ ] Use proper TLS certificates (not self-signed)
- [ ] Enable database encryption at rest
- [ ] Configure proper firewall rules
- [ ] Set up log aggregation
- [ ] Enable monitoring and alerting
- [ ] Regular security updates

### Scaling

```bash
# Scale workers
docker-compose up --scale ocr-worker=4 --scale llm-worker=4

# Scale services (requires load balancer)
docker-compose up --scale api=3
```

## License

Proprietary - All rights reserved

## Support

For issues and questions, please contact the development team.
