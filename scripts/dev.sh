#!/bin/bash
set -e

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Detect docker compose command (plugin vs standalone)
if docker compose version &> /dev/null; then
    COMPOSE="docker compose"
elif command -v docker-compose &> /dev/null; then
    COMPOSE="docker-compose"
else
    echo -e "${RED}Error: Docker Compose is not installed${NC}"
    exit 1
fi

case "$1" in
    start)
        echo -e "${GREEN}Starting all services...${NC}"
        $COMPOSE up -d
        echo -e "${GREEN}Services started. View logs with: ./scripts/dev.sh logs${NC}"
        ;;
    stop)
        echo -e "${YELLOW}Stopping all services...${NC}"
        $COMPOSE down
        ;;
    restart)
        echo -e "${YELLOW}Restarting all services...${NC}"
        $COMPOSE restart
        ;;
    logs)
        service="${2:-}"
        if [ -n "$service" ]; then
            $COMPOSE logs -f "$service"
        else
            $COMPOSE logs -f
        fi
        ;;
    build)
        echo -e "${GREEN}Rebuilding services...${NC}"
        $COMPOSE build --parallel
        ;;
    rebuild)
        echo -e "${GREEN}Rebuilding and restarting services...${NC}"
        $COMPOSE down
        $COMPOSE build --parallel
        $COMPOSE up -d
        ;;
    status)
        $COMPOSE ps
        ;;
    shell)
        service="${2:-api}"
        echo -e "${GREEN}Opening shell in ${service}...${NC}"
        $COMPOSE exec "$service" /bin/sh
        ;;
    db)
        echo -e "${GREEN}Connecting to PostgreSQL...${NC}"
        $COMPOSE exec postgres psql -U docextract -d docextract
        ;;
    redis)
        echo -e "${GREEN}Connecting to Redis CLI...${NC}"
        $COMPOSE exec redis redis-cli
        ;;
    clean)
        echo -e "${YELLOW}Stopping and removing all containers, volumes, and images...${NC}"
        $COMPOSE down -v --rmi local
        ;;
    *)
        echo "DocExtract Development Helper"
        echo ""
        echo "Usage: ./scripts/dev.sh <command> [options]"
        echo ""
        echo "Commands:"
        echo "  start           Start all services"
        echo "  stop            Stop all services"
        echo "  restart         Restart all services"
        echo "  logs [service]  View logs (optionally for specific service)"
        echo "  build           Build all Docker images"
        echo "  rebuild         Rebuild and restart all services"
        echo "  status          Show service status"
        echo "  shell [service] Open shell in service (default: api)"
        echo "  db              Connect to PostgreSQL"
        echo "  redis           Connect to Redis CLI"
        echo "  clean           Remove all containers, volumes, and images"
        ;;
esac
