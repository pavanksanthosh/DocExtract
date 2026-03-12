"""LLM worker for extracting structured data from OCR text."""
import structlog
import redis
import time
import json
import openai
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


class LLMWorker:
    """Worker for LLM-based invoice data extraction."""
    
    def __init__(self):
        """Initialize LLM worker."""
        # Initialize Redis
        self.redis_client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True
        )
        
        # Initialize OpenAI client
        if settings.LLM_API_KEY:
            openai.api_key = settings.LLM_API_KEY
            logger.info("openai_client_initialized")
        else:
            logger.warning("no_llm_api_key_configured")
        
        # Stream configuration
        self.stream_name = "invoice:ocr_results"
        self.consumer_group = "llm-workers"
        self.consumer_name = f"llm-worker-{int(time.time())}"
        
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
    
    def build_prompt(self, ocr_text: str) -> str:
        """Build prompt for LLM."""
        prompt = f"""Extract the following fields from this invoice text and return ONLY valid JSON with no additional text:

Required fields:
- invoice_number (string)
- date (YYYY-MM-DD format)
- vendor (string)
- total (number)
- currency (string, e.g., "USD")
- line_items (array of objects with: description, quantity, unit_price, total)

Invoice text:
{ocr_text}

Return only the JSON object, no markdown formatting or additional text."""
        
        return prompt
    
    def extract_with_llm(self, ocr_text: str) -> dict:
        """
        Extract structured data using LLM.
        
        Returns:
            Extracted invoice data as dictionary
        """
        try:
            prompt = self.build_prompt(ocr_text)
            
            # Call OpenAI API
            response = openai.ChatCompletion.create(
                model=settings.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "You are an invoice data extraction assistant. Extract structured data from invoice text and return only valid JSON."},
                    {"role": "user", "content": prompt}
                ],
                temperature=settings.LLM_TEMPERATURE,
                max_tokens=settings.LLM_MAX_TOKENS
            )
            
            # Extract response
            content = response.choices[0].message.content.strip()
            
            # Remove markdown code blocks if present
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
            
            # Parse JSON
            extracted_data = json.loads(content)
            
            logger.info("llm_extraction_completed", has_line_items=bool(extracted_data.get("line_items")))
            
            return extracted_data
            
        except json.JSONDecodeError as e:
            logger.error("json_parse_failed", error=str(e), content=content[:200])
            raise
        except Exception as e:
            logger.error("llm_extraction_failed", error=str(e))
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
        ocr_text = message_data.get("text")
        confidence = message_data.get("confidence", "1.0")
        
        max_retries = 3
        retry_delays = [1, 2, 4]
        
        for attempt in range(max_retries):
            try:
                logger.info(
                    "processing_job",
                    job_id=job_id,
                    text_length=len(ocr_text) if ocr_text else 0,
                    attempt=attempt + 1
                )
                
                # Extract structured data with LLM
                extracted_data = self.extract_with_llm(ocr_text)
                
                # Push result to next stream
                self.redis_client.xadd(
                    "invoice:llm_results",
                    {
                        "job_id": job_id,
                        "extracted_data": json.dumps(extracted_data),
                        "confidence": confidence
                    }
                )
                
                # Update job status
                self.update_job_status(job_id, "llm_complete")
                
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
                        f"LLM extraction failed after {max_retries} attempts: {str(e)}"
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
    worker = LLMWorker()
    worker.run()
