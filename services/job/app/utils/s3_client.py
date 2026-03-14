"""MinIO/S3 client for file storage."""
import structlog
import boto3
from botocore.exceptions import ClientError
from botocore.client import Config

from app.config import settings

logger = structlog.get_logger()


class S3Client:
    """S3 client for file operations."""

    def __init__(self):
        """Initialize S3 client."""
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            region_name=settings.S3_REGION,
            config=Config(signature_version="s3v4"),
        )
        self.bucket = settings.S3_BUCKET

    def upload_file(self, file_content: bytes, s3_key: str, content_type: str) -> str:
        """Upload file to S3."""
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=s3_key,
                Body=file_content,
                ContentType=content_type,
            )
            logger.info("file_uploaded_to_s3", s3_key=s3_key, size=len(file_content))
            return s3_key
        except ClientError as e:
            logger.error("s3_upload_failed", s3_key=s3_key, error=str(e))
            raise

    def delete_file(self, s3_key: str):
        """Delete file from S3."""
        try:
            self.client.delete_object(Bucket=self.bucket, Key=s3_key)
            logger.info("file_deleted_from_s3", s3_key=s3_key)
        except ClientError as e:
            logger.error("s3_delete_failed", s3_key=s3_key, error=str(e))
            raise


s3_client = S3Client()
