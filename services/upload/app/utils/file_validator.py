"""File validation utilities."""
import structlog
from fastapi import HTTPException, status, UploadFile

from app.config import settings

logger = structlog.get_logger()


def validate_file(file: UploadFile) -> None:
    """
    Validate uploaded file.
    
    Args:
        file: Uploaded file
        
    Raises:
        HTTPException: If file is invalid
    """
    # Check MIME type
    if file.content_type not in settings.ALLOWED_MIME_TYPES:
        logger.warning(
            "invalid_file_type",
            filename=file.filename,
            content_type=file.content_type,
            allowed_types=settings.ALLOWED_MIME_TYPES
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": {
                    "code": "INVALID_FILE_TYPE",
                    "message": f"File type {file.content_type} not supported. Allowed types: {', '.join(settings.ALLOWED_MIME_TYPES)}",
                    "details": {
                        "allowed_types": settings.ALLOWED_MIME_TYPES,
                        "received_type": file.content_type
                    }
                }
            }
        )


def validate_file_size(file_content: bytes, filename: str) -> None:
    """
    Validate file size.
    
    Args:
        file_content: File content as bytes
        filename: Name of the file
        
    Raises:
        HTTPException: If file is too large
    """
    max_size_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    file_size = len(file_content)
    
    if file_size > max_size_bytes:
        logger.warning(
            "file_too_large",
            filename=filename,
            size_mb=file_size / (1024 * 1024),
            max_size_mb=settings.MAX_FILE_SIZE_MB
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": {
                    "code": "FILE_TOO_LARGE",
                    "message": f"File size exceeds maximum allowed size of {settings.MAX_FILE_SIZE_MB}MB",
                    "details": {
                        "max_size_mb": settings.MAX_FILE_SIZE_MB,
                        "file_size_mb": round(file_size / (1024 * 1024), 2)
                    }
                }
            }
        )
