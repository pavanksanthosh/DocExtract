"""OCR worker for processing invoice images."""
import structlog
import redis
import boto3
from botocore.client import Config
import time
from paddleocr import PaddleOCR
from sqlalchemy.orm import Session

from config import settings
from shared.database.connection import SessionLocal
from shared.database.models import Job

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


class OCRWorker:
    """Worker for OCR processing of invoices."""
    
    def __init__(self):
        """Initialize OCR worker."""
        # Initialize Redis
        self.redis_client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True
        )
        
        # Initialize S3 client
        self.s3_client = boto3.client(
            's3',
            endpoint_url=settings.S3_ENDPOINT,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            region_name=settings.S3_REGION,
            config=Config(signature_version='s3v4')
        )
        
        # Initialize PaddleOCR
        logger.info("initializing_paddleocr")
        self.ocr = PaddleOCR(
            use_angle_cls=True,
            lang=settings.OCR_LANGUAGE,
            use_gpu=False,
            show_log=False
        )
        logger.info("paddleocr_initialized")
        
        # Stream configuration
        self.stream_name = "invoice:jobs"
        self.consumer_group = "ocr-workers"
        self.consumer_name = f"ocr-worker-{int(time.time())}"
        
        self._ensure_consumer_group()
    
    def _ensure_consumer_group(self):
        """Create consumer group if it doesn't exist."""
        try:
            self.redis_client.xgroup_create(
                self.stream_name,
                self.consumer_group,
                id="0",
                mkstream=True
            )
            logger.info("consumer_group_created", group=self.consumer_group)
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                logger.error("consumer_group_creation_failed", error=str(e))
    
    def download_file(self, s3_key: str) -> bytes:
        """Download file from S3."""
        try:
            response = self.s3_client.get_object(
                Bucket=settings.S3_BUCKET,
                Key=s3_key
            )
            content = response['Body'].read()
            logger.info("file_downloaded", s3_key=s3_key, size=len(content))
            return content
        except Exception as e:
            logger.error("s3_download_failed", s3_key=s3_key, error=str(e))
            raise
    
    def perform_ocr(self, file_content: bytes) -> tuple[str, float]:
        """
        Perform OCR on file content.
        
        Returns:
            Tuple of (extracted_text, confidence)
        """
        try:
            # Save to temporary file (PaddleOCR needs file path)
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
                tmp_file.write(file_content)
                tmp_path = tmp_file.name
            
            try:
                # Run OCR
                result = self.ocr.ocr(tmp_path, cls=True)
                
                # Extract text and calculate confidence
                text_blocks = []
                confidences = []
                
                if result and result[0]:
                    for line in result[0]:
                        if line and len(line) >= 2:
                            text = line[1][0]
                            confidence = line[1][1]
                            text_blocks.append(text)
                            confidences.append(confidence)
                
                # Concatenate text
                extracted_text = "\n".join(text_blocks)
                
                # Calculate average confidence
                avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0
                
                logger.info(
                    "ocr_completed",
                    text_length=len(extracted_text),
                    confidence=avg_confidence,
                    blocks=len(text_blocks)
                )
                
                return extracted_text, avg_confidence
                
            finally:
                # Clean up temp file
                import os
                os.unlink(tmp_path)
                
        except Exception as e:
            logger.error("ocr_failed", error=str(e))
            raise
    
    def update_job_status(self, job_id: str, status: str, error_message: str = None):
        """Update job status in database."""
        db = SessionLocal()
        try:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.status = status
                if error_message:
                    job.error_message = error_message
                db.commit()
                logger.info("job_status_updated", job_id=job_id, status=status)
        finally:
            db.close()
    
    def process_message(self, message_id: str, message_data: dict):
        """Process a single message from the stream."""
        job_id = message_data.get("job_id")
        s3_key = message_data.get("s3_key")
        
        max_retries = 3
        retry_delays = [1, 2, 4]
        
        for attempt in range(max_retries):
            try:
                logger.info(
                    "processing_job",
                    job_id=job_id,
                    s3_key=s3_key,
                    attempt=attempt + 1
                )
                
                # Update job status
                self.update_job_status(job_id, "processing")
                
                # Download file
                file_content = self.download_file(s3_key)
                
                # Perform OCR
                extracted_text, confidence = self.perform_ocr(file_content)
                
                # Push result to next stream
                self.redis_client.xadd(
                    "invoice:ocr_results",
                    {
                        "job_id": job_id,
                        "text": extracted_text,
                        "confidence": str(confidence)
                    }
                )
                
                # Update job status
                self.update_job_status(job_id, "ocr_complete")
                
                # Acknowledge message
                self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
                
                logger.info("job_processed_successfully", job_id=job_id)
                return
                
            except Exception as e:
                logger.error(
                    "job_processing_failed",
                    job_id=job_id,
                    attempt=attempt + 1,
                    error=str(e)
                )
                
                if attempt < max_retries - 1:
                    time.sleep(retry_delays[attempt])
                else:
                    # All retries failed
                    self.update_job_status(
                        job_id,
                        "failed",
                        f"OCR processing failed after {max_retries} attempts: {str(e)}"
                    )
                    # Acknowledge to remove from queue
                    self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
    
    def run(self):
        """Start consuming messages from Redis Stream."""
        logger.info(
            "worker_started",
            worker=settings.WORKER_NAME,
            stream=self.stream_name
        )
        
        while True:
            try:
                # Read messages from stream
                messages = self.redis_client.xreadgroup(
                    self.consumer_group,
                    self.consumer_name,
                    {self.stream_name: ">"},
                    count=1,
                    block=1000  # Block for 1 second
                )
                
                if messages:
                    for stream_name, stream_messages in messages:
                        for message_id, message_data in stream_messages:
                            self.process_message(message_id, message_data)
                
                # Small delay
                time.sleep(0.1)
                
            except Exception as e:
                logger.error("worker_error", error=str(e))
                time.sleep(5)


if __name__ == "__main__":
    worker = OCRWorker()
    worker.run()
