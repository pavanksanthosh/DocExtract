"""Config service proxy endpoints."""
import structlog
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Dict, Any

from app.config import settings
from app.middleware.auth import get_current_admin_user, generate_request_id, User
from app.utils.http_client import http_client, ServiceError

logger = structlog.get_logger()

router = APIRouter(prefix="/api/config/v1", tags=["configuration"])


class ConfigUpdate(BaseModel):
    config: Dict[str, Any]


class LLMKeyRequest(BaseModel):
    key: str
    provider: str


@router.get("/config")
async def get_config(current_user: User = Depends(get_current_admin_user)):
    """
    Proxy get system config to config service.
    Requires admin authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="GET",
            service_url=settings.CONFIG_SERVICE_URL,
            path="/v1/config",
            user=current_user,
            request_id=request_id
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("get_config_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.put("/config")
async def update_config(
    request: ConfigUpdate,
    current_user: User = Depends(get_current_admin_user)
):
    """
    Proxy update system config to config service.
    Requires admin authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="PUT",
            service_url=settings.CONFIG_SERVICE_URL,
            path="/v1/config",
            user=current_user,
            request_id=request_id,
            json=request.dict()
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("update_config_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.post("/config/llm-keys")
async def add_llm_key(
    request: LLMKeyRequest,
    current_user: User = Depends(get_current_admin_user)
):
    """
    Proxy add LLM API key to config service.
    Requires admin authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.CONFIG_SERVICE_URL,
            path="/v1/config/llm-keys",
            user=current_user,
            request_id=request_id,
            json=request.dict()
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("add_llm_key_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.get("/config/llm-keys")
async def list_llm_keys(current_user: User = Depends(get_current_admin_user)):
    """
    Proxy list LLM API keys to config service.
    Requires admin authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="GET",
            service_url=settings.CONFIG_SERVICE_URL,
            path="/v1/config/llm-keys",
            user=current_user,
            request_id=request_id
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("list_llm_keys_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.delete("/config/llm-keys/{key_id}")
async def delete_llm_key(
    key_id: int,
    current_user: User = Depends(get_current_admin_user)
):
    """
    Proxy delete LLM API key to config service.
    Requires admin authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="DELETE",
            service_url=settings.CONFIG_SERVICE_URL,
            path=f"/v1/config/llm-keys/{key_id}",
            user=current_user,
            request_id=request_id
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("delete_llm_key_failed", error=str(e), request_id=request_id, user_id=current_user.id, key_id=key_id)
        return JSONResponse(status_code=e.status_code, content=e.detail)
