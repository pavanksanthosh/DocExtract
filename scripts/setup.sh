#!/bin/bash
set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  DocExtract Platform Setup Script${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

# Check prerequisites
echo -e "${YELLOW}Checking prerequisites...${NC}"

if ! command -v docker &> /dev/null; then
    echo -e "${RED}Error: Docker is not installed${NC}"
    exit 1
fi

# Detect docker compose command (plugin vs standalone)
if docker compose version &> /dev/null; then
    COMPOSE="docker compose"
elif command -v docker-compose &> /dev/null; then
    COMPOSE="docker-compose"
else
    echo -e "${RED}Error: Docker Compose is not installed${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Docker and Docker Compose found (using: $COMPOSE)${NC}"

# Create .env file if it doesn't exist
if [ ! -f .env ]; then
    echo -e "${YELLOW}Creating .env file from template...${NC}"
    cat > .env << 'EOF'
# Database
POSTGRES_USER=docextract
POSTGRES_PASSWORD=docextract_secret_123
POSTGRES_DB=docextract
DATABASE_URL=postgresql://docextract:docextract_secret_123@postgres:5432/docextract

# Auth
JWT_SECRET=your-super-secret-jwt-key-change-in-production
INTERNAL_SERVICE_TOKEN=internal-service-token-change-in-production

# MinIO (S3-compatible storage)
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=minioadmin123
S3_ENDPOINT=http://minio:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin123
S3_BUCKET=docextract-invoices

# Redis
REDIS_URL=redis://redis:6379

# OpenAI (for LLM worker)
OPENAI_API_KEY=your-openai-api-key

# Service URLs (internal)
AUTH_SERVICE_URL=http://auth-service:8001
UPLOAD_SERVICE_URL=http://upload-service:8002
JOB_SERVICE_URL=http://job-service:8003
CONFIG_SERVICE_URL=http://config-service:8004
VALIDATION_SERVICE_URL=http://validation-service:8005

# Config service encryption
ENCRYPTION_KEY=your-32-byte-encryption-key-here
EOF
    echo -e "${GREEN}✓ Created .env file - please update with your values${NC}"
else
    echo -e "${GREEN}✓ .env file exists${NC}"
fi

# Build and start services
echo ""
echo -e "${YELLOW}Building Docker images...${NC}"
$COMPOSE build --parallel

echo ""
echo -e "${YELLOW}Starting services...${NC}"
$COMPOSE up -d

# Wait for databases to be ready
echo ""
echo -e "${YELLOW}Waiting for PostgreSQL to be ready...${NC}"
sleep 5

max_attempts=30
attempt=0
until $COMPOSE exec -T postgres pg_isready -U docextract > /dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ $attempt -ge $max_attempts ]; then
        echo -e "${RED}Error: PostgreSQL failed to start${NC}"
        exit 1
    fi
    echo "Waiting for PostgreSQL... (attempt $attempt/$max_attempts)"
    sleep 2
done
echo -e "${GREEN}✓ PostgreSQL is ready${NC}"

# Wait for Redis
echo -e "${YELLOW}Waiting for Redis to be ready...${NC}"
attempt=0
until $COMPOSE exec -T redis redis-cli ping > /dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ $attempt -ge $max_attempts ]; then
        echo -e "${RED}Error: Redis failed to start${NC}"
        exit 1
    fi
    echo "Waiting for Redis... (attempt $attempt/$max_attempts)"
    sleep 2
done
echo -e "${GREEN}✓ Redis is ready${NC}"

# Run database migrations
echo ""
echo -e "${YELLOW}Running database migrations...${NC}"

# Run shared database migrations (includes ocr_debug_data table)
$COMPOSE exec -T postgres psql -U docextract -d docextract -c "
-- Create ocr_debug_data table if not exists
CREATE TABLE IF NOT EXISTS ocr_debug_data (
    id SERIAL PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    raw_ocr_result JSON,
    text_blocks JSON,
    layout_result JSON,
    anchor_results JSON,
    table_results JSON,
    preprocessing_metadata JSON,
    image_quality_metrics JSON,
    structure_quality_score JSON,
    validation_results JSON,
    structured_text TEXT,
    llm_prompt TEXT,
    llm_raw_response TEXT,
    llm_parsed_result JSON,
    llm_merged_result JSON,
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ocr_debug_data_id ON ocr_debug_data(id);
CREATE INDEX IF NOT EXISTS ix_ocr_debug_data_job_id ON ocr_debug_data(job_id);
CREATE INDEX IF NOT EXISTS ix_ocr_debug_data_created_at ON ocr_debug_data(created_at);
" 2>/dev/null && echo -e "${GREEN}✓ Shared database migrations complete${NC}" || echo -e "${YELLOW}⚠ Shared migrations skipped${NC}"

$COMPOSE exec -T auth-service alembic upgrade head 2>/dev/null || echo "Auth migrations skipped (may need setup)"
$COMPOSE exec -T job-service alembic upgrade head 2>/dev/null || echo "Job migrations skipped (may need setup)"
$COMPOSE exec -T config-service alembic upgrade head 2>/dev/null || echo "Config migrations skipped (may need setup)"
echo -e "${GREEN}✓ Migrations complete${NC}"

# Create MinIO bucket using minio/mc container
echo ""
echo -e "${YELLOW}Setting up MinIO bucket...${NC}"
sleep 3
$COMPOSE run --rm --entrypoint "" minio sh -c "
    wget -q https://dl.min.io/client/mc/release/linux-amd64/mc -O /tmp/mc && \
    chmod +x /tmp/mc && \
    /tmp/mc alias set local http://minio:9000 minioadmin minioadmin123 && \
    /tmp/mc mb local/docextract-invoices --ignore-existing
" 2>/dev/null && echo -e "${GREEN}✓ MinIO bucket ready${NC}" || echo -e "${YELLOW}⚠ MinIO bucket setup skipped (may already exist)${NC}"

# Health checks
echo ""
echo -e "${YELLOW}Running health checks...${NC}"
sleep 5

all_healthy=true

# Check API (exposed on localhost)
if curl -s "http://localhost:8000/health" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ API server is healthy${NC}"
else
    echo -e "${RED}✗ API server is not responding${NC}"
    all_healthy=false
fi

# Service name to port mapping
declare -A service_ports=(
    ["auth-service"]=8001
    ["upload-service"]=8002
    ["job-service"]=8003
    ["config-service"]=8004
    ["validation-service"]=8005
)

# Check internal services via docker compose ps
for service in "${!service_ports[@]}"; do
    port=${service_ports[$service]}
    status=$($COMPOSE ps "$service" --format "{{.Status}}" 2>/dev/null || echo "")
    if echo "$status" | grep -qi "healthy\|up"; then
        echo -e "${GREEN}✓ ${service} (port ${port}) is running${NC}"
    else
        echo -e "${YELLOW}⚠ ${service} status: ${status:-unknown}${NC}"
        all_healthy=false
    fi
done

# Check frontend
if curl -s "http://localhost:3000" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Frontend is healthy${NC}"
else
    echo -e "${YELLOW}⚠ Frontend may still be building...${NC}"
fi

echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Setup Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo "Services:"
echo "  - Frontend:    http://localhost:3000"
echo "  - API:         http://localhost:8000"
echo "  - API Docs:    http://localhost:8000/docs"
echo "  - MinIO:       http://localhost:9001 (minioadmin/minioadmin123)"
echo ""
echo "Commands:"
echo "  - View logs:   $COMPOSE logs -f"
echo "  - Stop:        $COMPOSE down"
echo "  - Restart:     $COMPOSE restart"
echo ""

if [ "$all_healthy" = false ]; then
    echo -e "${YELLOW}Note: Some services may still be starting. Check logs with: $COMPOSE logs -f${NC}"
fi
