"""MinIO/S3 client for file storage."""
import structlog
from typing import BinaryIO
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
            's3',
            endpoint_url=settings.S3_ENDPOINT,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            region_name=settings.S3_REGION,
            config=Config(signature_version='s3v4')
        )
        self.bucket = settings.S3_BUCKET
        self._ensure_bucket_exists()
    
    def _ensure_bucket_exists(self):
        """Create bucket if it doesn't exist."""
        try:
            self.client.head_bucket(Bucket=self.bucket)
            logger.info("s3_bucket_exists", bucket=self.bucket)
        except ClientError:
            try:
                self.client.create_bucket(Bucket=self.bucket)
                logger.info("s3_bucket_created", bucket=self.bucket)
            except ClientError as e:
                logger.error("s3_bucket_creation_failed", bucket=self.bucket, error=str(e))
                raise
    
    def upload_file(
        self,
        file_content: bytes,
        s3_key: str,
        content_type: str
    ) -> str:
        """
        Upload file to S3.
        
        Args:
            file_content: File content as bytes
            s3_key: S3 object key
            content_type: MIME type of the file
            
        Returns:
            S3 key of uploaded file
            
        Raises:
            ClientError: If upload fails
        """
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=s3_key,
                Body=file_content,
                ContentType=content_type
            )
            logger.info("file_uploaded_to_s3", s3_key=s3_key, size=len(file_content))
            return s3_key
        except ClientError as e:
            logger.error("s3_upload_failed", s3_key=s3_key, error=str(e))
            raise
    
    def download_file(self, s3_key: str) -> bytes:
        """
        Download file from S3.
        
        Args:
            s3_key: S3 object key
            
        Returns:
            File content as bytes
            
        Raises:
            ClientError: If download fails
        """
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=s3_key)
            content = response['Body'].read()
            logger.info("file_downloaded_from_s3", s3_key=s3_key, size=len(content))
            return content
        except ClientError as e:
            logger.error("s3_download_failed", s3_key=s3_key, error=str(e))
            raise
    
    def delete_file(self, s3_key: str):
        """
        Delete file from S3.
        
        Args:
            s3_key: S3 object key
            
        Raises:
            ClientError: If deletion fails
        """
        try:
            self.client.delete_object(Bucket=self.bucket, Key=s3_key)
            logger.info("file_deleted_from_s3", s3_key=s3_key)
        except ClientError as e:
            logger.error("s3_delete_failed", s3_key=s3_key, error=str(e))
            raise


# Global S3 client instance
s3_client = S3Client()
