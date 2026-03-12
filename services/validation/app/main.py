"""Main FastAPI application for validation service."""
import structlog
from fastapi import FastAPI

from app.config import settings

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer() if settings.LOG_FORMAT == "json" else structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()

# Create FastAPI app (NO CORS - internal service only)
app = FastAPI(
    title="DocExtract Validation Service",
    description="Invoice data validation service",
    version=settings.SERVICE_VERSION,
    docs_url="/docs",
)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": settings.SERVICE_NAME}


@app.get("/ready")
async def readiness_check():
    """Readiness check endpoint."""
    return {"status": "ready", "service": settings.SERVICE_NAME}


@app.on_event("startup")
async def startup_event():
    """Run on application startup."""
    logger.info(
        "service_starting",
        service=settings.SERVICE_NAME,
        version=settings.SERVICE_VERSION,
    )
    # Start Redis consumer in background
    import asyncio
    from app.consumer import start_consumer
    asyncio.create_task(start_consumer())


@app.on_event("shutdown")
async def shutdown_event():
    """Run on application shutdown."""
    logger.info(
        "service_stopping",
        service=settings.SERVICE_NAME,
    )
