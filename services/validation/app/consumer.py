"""Redis Streams consumer for validation service."""
import structlog
import redis
import asyncio
import json
import time
from datetime import datetime
from sqlalchemy.orm import Session

from app.config import settings
from app.validator import InvoiceValidator
from shared.database.connection import SessionLocal
from shared.database.models import Job, InvoiceResult, InvoiceLineItem

logger = structlog.get_logger()


class ValidationConsumer:
    """Consumer for LLM results from Redis Streams."""
    
    def __init__(self):
        """Initialize Redis consumer."""
        self.redis_client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True
        )
        self.stream_name = "invoice:llm_results"
        self.consumer_group = "validation-workers"
        self.consumer_name = f"validation-worker-{int(time.time())}"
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
    
    async def process_message(self, message_id: str, message_data: dict):
        """
        Process a single message from the stream.
        
        Args:
            message_id: Redis message ID
            message_data: Message data
        """
        job_id = message_data.get("job_id")
        
        try:
            # Parse extracted data
            extracted_data_str = message_data.get("extracted_data")
            if not extracted_data_str:
                raise ValueError("Missing extracted_data in message")
            
            extracted_data = json.loads(extracted_data_str)
            
            # Get confidence (default to 1.0 if not provided)
            confidence = float(message_data.get("confidence", "1.0"))
            
            # Validate data
            is_valid, errors = InvoiceValidator.validate_invoice_data(
                extracted_data,
                confidence
            )
            
            # Store result in database
            db = SessionLocal()
            try:
                if is_valid:
                    self._store_valid_result(db, job_id, extracted_data, confidence)
                else:
                    self._store_failed_result(db, job_id, errors, extracted_data, confidence)
                
                db.commit()
                
                # Acknowledge message
                self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
                
                logger.info(
                    "message_processed",
                    job_id=job_id,
                    is_valid=is_valid,
                    message_id=message_id
                )
            finally:
                db.close()
                
        except Exception as e:
            logger.error(
                "message_processing_failed",
                job_id=job_id,
                error=str(e),
                message_id=message_id
            )
            # Don't acknowledge - message will be retried
    
    def _store_valid_result(
        self,
        db: Session,
        job_id: str,
        data: dict,
        confidence: float
    ):
        """Store valid extraction result."""
        # Get job
        job = db.query(Job).filter(Job.job_id == job_id).first()
        if not job:
            raise ValueError(f"Job {job_id} not found")
        
        # Parse date
        date_value = None
        if data.get("date"):
            try:
                date_value = datetime.strptime(data["date"], "%Y-%m-%d").date()
            except ValueError:
                pass
        
        # Create invoice result
        result = InvoiceResult(
            job_id=job.id,
            invoice_number=data.get("invoice_number"),
            date=date_value,
            vendor=data.get("vendor"),
            total=data.get("total"),
            currency=data.get("currency", "USD"),
            confidence=confidence,
            raw_json=data,
            validation_errors=None
        )
        db.add(result)
        db.flush()
        
        # Create line items
        if data.get("line_items"):
            for item_data in data["line_items"]:
                line_item = InvoiceLineItem(
                    invoice_result_id=result.id,
                    description=item_data.get("description"),
                    quantity=item_data.get("quantity"),
                    unit_price=item_data.get("unit_price"),
                    total=item_data.get("total")
                )
                db.add(line_item)
        
        # Update job status
        job.status = "completed"
        job.completed_at = datetime.utcnow()
        
        logger.info("valid_result_stored", job_id=job_id)
    
    def _store_failed_result(self, db: Session, job_id: str, errors: list, data: dict = None, confidence: float = None):
        """Store failed validation result with extracted data for review."""
        # Get job
        job = db.query(Job).filter(Job.job_id == job_id).first()
        if not job:
            raise ValueError(f"Job {job_id} not found")
        
        # Store the extracted data even though validation failed
        if data:
            # Parse date
            date_value = None
            if data.get("date"):
                try:
                    date_value = datetime.strptime(data["date"], "%Y-%m-%d").date()
                except ValueError:
                    pass
            
            # Create invoice result with validation errors
            result = InvoiceResult(
                job_id=job.id,
                invoice_number=data.get("invoice_number"),
                date=date_value,
                vendor=data.get("vendor"),
                total=data.get("total"),
                currency=data.get("currency", "USD"),
                confidence=confidence,
                raw_json=data,
                validation_errors=errors
            )
            db.add(result)
            db.flush()
            
            # Create line items even for failed validation
            if data.get("line_items"):
                for item_data in data["line_items"]:
                    line_item = InvoiceLineItem(
                        invoice_result_id=result.id,
                        description=item_data.get("description"),
                        quantity=item_data.get("quantity"),
                        unit_price=item_data.get("unit_price"),
                        total=item_data.get("total")
                    )
                    db.add(line_item)
        
        # Update job status
        job.status = "failed"
        job.error_message = "; ".join(errors)
        job.completed_at = datetime.utcnow()
        
        logger.info("failed_result_stored", job_id=job_id, errors=errors)
    
    async def consume(self):
        """Start consuming messages from Redis Stream."""
        logger.info("consumer_started", stream=self.stream_name)
        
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
                            await self.process_message(message_id, message_data)
                
                # Small delay to prevent tight loop
                await asyncio.sleep(0.1)
                
            except Exception as e:
                logger.error("consumer_error", error=str(e))
                await asyncio.sleep(5)  # Wait before retrying


async def start_consumer():
    """Start the validation consumer."""
    consumer = ValidationConsumer()
    await consumer.consume()
