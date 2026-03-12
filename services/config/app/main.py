"""Main FastAPI application for config service."""
import structlog
from fastapi import FastAPI, Request, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Dict, Any
import json

from app.config import settings
from app.middleware.internal_auth import verify_admin_role
from app.repositories import ConfigRepository
from app.schemas import ConfigUpdateRequest, LLMKeyRequest
from app.utils.encryption import encryption_service
from shared.database.connection import get_db
from shared.database.models import SystemConfig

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

# Create FastAPI app (NO CORS - API server handles it)
app = FastAPI(
    title="DocExtract Config Service",
    description="System configuration and LLM API key management service",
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


@app.get("/v1/config")
async def get_config(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Get system configuration.
    Requires admin authentication via internal token.
    """
    # Verify admin role
    await verify_admin_role(request)
    
    # Get all config
    configs = ConfigRepository.get_all_config(db)
    
    # Decrypt and build response
    config_dict = {}
    for config in configs:
        try:
            decrypted_value = encryption_service.decrypt(config.value_encrypted)
            # Try to parse as JSON, otherwise use as string
            try:
                config_dict[config.key] = json.loads(decrypted_value)
            except json.JSONDecodeError:
                config_dict[config.key] = decrypted_value
        except Exception as e:
            logger.error("config_decryption_failed", key=config.key, error=str(e))
            config_dict[config.key] = None
    
    return {"data": config_dict}


@app.put("/v1/config")
async def update_config(
    request: Request,
    config_request: ConfigUpdateRequest,
    db: Session = Depends(get_db)
):
    """
    Update system configuration.
    Requires admin authentication via internal token.
    """
    # Verify admin role
    await verify_admin_role(request)
    user_id = int(request.state.user_id)
    
    # Update each config key
    for key, value in config_request.config.items():
        # Convert value to JSON string if it's not a string
        if isinstance(value, (dict, list)):
            value_str = json.dumps(value)
        else:
            value_str = str(value)
        
        # Encrypt value
        encrypted_value = encryption_service.encrypt(value_str)
        
        # Upsert config
        ConfigRepository.upsert_config(db, key, encrypted_value, user_id)
    
    logger.info("config_updated", user_id=user_id, keys=list(config_request.config.keys()))
    
    return {"data": {"message": "Configuration updated successfully"}}


@app.post("/v1/config/llm-keys")
async def add_llm_key(
    request: Request,
    llm_key_request: LLMKeyRequest,
    db: Session = Depends(get_db)
):
    """
    Add LLM API key.
    Requires admin authentication via internal token.
    """
    # Verify admin role
    await verify_admin_role(request)
    user_id = int(request.state.user_id)
    
    # Create key with provider prefix
    key_name = f"llm_api_key_{llm_key_request.provider}"
    
    # Encrypt key
    encrypted_key = encryption_service.encrypt(llm_key_request.key)
    
    # Store in database
    config = ConfigRepository.upsert_config(db, key_name, encrypted_key, user_id)
    
    logger.info("llm_key_added", provider=llm_key_request.provider, user_id=user_id)
    
    return {
        "data": {
            "id": config.id,
            "provider": llm_key_request.provider,
            "created_at": config.updated_at
        }
    }


@app.get("/v1/config/llm-keys")
async def list_llm_keys(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    List LLM API keys (without revealing actual keys).
    Requires admin authentication via internal token.
    """
    # Verify admin role
    await verify_admin_role(request)
    
    # Get all configs
    configs = ConfigRepository.get_all_config(db)
    
    # Filter LLM keys
    llm_keys = []
    for config in configs:
        if config.key.startswith("llm_api_key_"):
            provider = config.key.replace("llm_api_key_", "")
            llm_keys.append({
                "id": config.id,
                "provider": provider,
                "updated_at": config.updated_at
            })
    
    return {"data": llm_keys}


@app.delete("/v1/config/llm-keys/{key_id}")
async def delete_llm_key(
    request: Request,
    key_id: int,
    db: Session = Depends(get_db)
):
    """
    Delete LLM API key.
    Requires admin authentication via internal token.
    """
    # Verify admin role
    await verify_admin_role(request)
    
    # Get config by ID
    config = db.query(SystemConfig).filter(SystemConfig.id == key_id).first()
    
    if not config or not config.key.startswith("llm_api_key_"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "KEY_NOT_FOUND", "message": "LLM API key not found"}}
        )
    
    # Delete config
    ConfigRepository.delete_config(db, config.key)
    
    logger.info("llm_key_deleted", key_id=key_id)
    
    return {"data": {"message": "LLM API key deleted successfully"}}


@app.on_event("startup")
async def startup_event():
    """Run on application startup."""
    logger.info(
        "service_starting",
        service=settings.SERVICE_NAME,
        version=settings.SERVICE_VERSION,
    )


@app.on_event("shutdown")
async def shutdown_event():
    """Run on application shutdown."""
    logger.info(
        "service_stopping",
        service=settings.SERVICE_NAME,
    )
