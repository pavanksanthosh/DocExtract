"""LLM worker for extracting structured data from OCR text."""
import structlog
import logging
import sys
import redis
import time
import json
import os
import signal
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from sqlalchemy.orm import Session
from typing import Optional, Dict
from datetime import datetime
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

from config import settings
from shared.database.connection import SessionLocal
from shared.database.models import Job, SystemConfig, OCRDebugData

# Configure standard library logging (required for structlog filter_by_level)
logging.basicConfig(
    format="%(message)s",
    stream=sys.stdout,
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
)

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


class LocalSLMClient:
    """Client for local Qwen2.5-3B Instruct model."""
    
    def __init__(self):
        """Initialize local SLM client."""
        self.model_name = settings.SLM_MODEL
        self.model = None
        self.tokenizer = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info("slm_client_initialized", device=self.device, model=self.model_name)
    
    def load_model(self):
        """Load model and tokenizer (called once at startup)."""
        if self.model is not None:
            return
        
        try:
            logger.info("loading_slm_model", model=self.model_name)
            
            # Load tokenizer
            self.tokenizer = AutoTokenizer.from_pretrained(
                self.model_name,
                trust_remote_code=True
            )
            
            # Load model with optional quantization
            if settings.USE_QUANTIZATION and self.device == "cuda":
                from transformers import BitsAndBytesConfig
                quantization_config = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_compute_dtype=torch.float16
                )
                self.model = AutoModelForCausalLM.from_pretrained(
                    self.model_name,
                    quantization_config=quantization_config,
                    device_map="auto",
                    trust_remote_code=True
                )
            else:
                self.model = AutoModelForCausalLM.from_pretrained(
                    self.model_name,
                    torch_dtype=torch.float16 if self.device == "cuda" else torch.float32,
                    device_map="auto" if self.device == "cuda" else None,
                    trust_remote_code=True
                )
                if self.device == "cpu":
                    self.model = self.model.to(self.device)
            
            self.model.eval()
            logger.info("slm_model_loaded_successfully", model=self.model_name)
            
        except Exception as e:
            logger.error("slm_model_loading_failed", error=str(e))
            raise
    
    def generate(self, prompt: str) -> str:
        """Generate response from local SLM with timeout protection."""
        if self.model is None:
            self.load_model()
        
        try:
            # Format prompt for chat model
            messages = [
                {"role": "system", "content": "You are an invoice data extraction assistant. Extract structured data from invoice text and return only valid JSON. No markdown, no explanation."},
                {"role": "user", "content": prompt}
            ]
            
            # Apply chat template
            text = self.tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True
            )
            
            # Tokenize
            inputs = self.tokenizer(text, return_tensors="pt").to(self.device)
            
            # Generate with timeout wrapper
            def _generate_sync():
                with torch.no_grad():
                    return self.model.generate(
                        **inputs,
                        max_new_tokens=settings.SLM_MAX_TOKENS,
                        temperature=settings.SLM_TEMPERATURE,
                        do_sample=True,
                        top_p=0.95,
                        pad_token_id=self.tokenizer.eos_token_id
                    )
            
            # Run generation in a thread with timeout
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_generate_sync)
                try:
                    outputs = future.result(timeout=settings.INFERENCE_TIMEOUT_SECONDS)
                except FuturesTimeoutError:
                    logger.error(
                        "inference_timeout",
                        timeout_seconds=settings.INFERENCE_TIMEOUT_SECONDS
                    )
                    raise TimeoutError(f"LLM inference timed out after {settings.INFERENCE_TIMEOUT_SECONDS} seconds")
            
            # Decode
            response = self.tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
            
            return response.strip()
            
        except TimeoutError:
            raise  # Re-raise timeout errors
        except Exception as e:
            logger.error("slm_generation_failed", error=str(e))
            raise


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
        
        # Initialize local SLM client
        self.slm_client = LocalSLMClient()
        
        # Load local model at startup
        try:
            self.slm_client.load_model()
        except Exception as e:
            logger.warning("slm_model_load_failed_at_startup", error=str(e))
        
        # Configuration cache
        self.config_cache = {}
        self.config_cache_time = 0
        self.config_cache_ttl = 60  # 60 seconds
        
        # Stream configuration
        self.stream_name = "invoice:ocr_results"
        self.consumer_group = "llm-workers"
        self.consumer_name = f"llm-worker-{int(time.time())}"
        
        # Pending message recovery counter (interval from settings)
        self.pending_check_counter = 0
        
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

    def _get_delivery_count(self, message_id: str) -> int:
        """Get the delivery count for a specific message from XPENDING.
        
        Args:
            message_id: The Redis stream message ID
            
        Returns:
            Number of times the message has been delivered, defaults to 1 if not found
        """
        try:
            # Query XPENDING for the specific message ID range
            pending = self.redis_client.xpending_range(
                self.stream_name,
                self.consumer_group,
                min=message_id,
                max=message_id,
                count=1
            )
            
            if pending and len(pending) > 0:
                # pending entry format: {'message_id': ..., 'consumer': ..., 'time_since_delivered': ..., 'times_delivered': ...}
                entry = pending[0]
                return entry.get("times_delivered", 1)
            
            return 1
        except Exception as e:
            logger.warning("get_delivery_count_failed", message_id=message_id, error=str(e))
            return 1

    def _move_to_dlq(self, message_id: str, message_data: dict, retry_count: int, error_message: str):
        """Move a failed message to the dead-letter queue.
        
        Args:
            message_id: The Redis stream message ID
            message_data: The original message data
            retry_count: Number of delivery attempts
            error_message: The error that caused the final failure
        """
        job_id = message_data.get("job_id", "unknown")
        
        try:
            # Build DLQ entry with all relevant information
            dlq_entry = {
                "original_message_id": message_id,
                "job_id": job_id,
                "original_data": json.dumps(message_data),
                "retry_count": str(retry_count),
                "error_message": error_message,
                "failed_at": datetime.utcnow().isoformat(),
                "consumer": self.consumer_name
            }
            
            # Add to DLQ stream
            self.redis_client.xadd(settings.DLQ_STREAM_NAME, dlq_entry)
            
            # Update job status in database
            self.update_job_status(
                job_id,
                "failed",
                f"Moved to dead-letter queue after {retry_count} retries: {error_message}"
            )
            
            # Acknowledge original message to remove from pending
            self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
            
            logger.warning(
                "message_moved_to_dlq",
                job_id=job_id,
                message_id=message_id,
                retry_count=retry_count,
                error=error_message,
                dlq_stream=settings.DLQ_STREAM_NAME
            )
            
        except Exception as e:
            logger.error(
                "dlq_move_failed",
                job_id=job_id,
                message_id=message_id,
                error=str(e)
            )
            # Still try to acknowledge to prevent infinite loop
            try:
                self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
            except Exception:
                pass

    def _handle_timeout(self, job_id: str, message_id: str, start_time: float):
        """Handle job processing timeout.
        
        Args:
            job_id: The job UUID
            message_id: The Redis stream message ID
            start_time: The timestamp when processing started
        """
        elapsed = time.time() - start_time
        
        logger.error(
            "job_timeout",
            job_id=job_id,
            message_id=message_id,
            elapsed_seconds=round(elapsed, 2),
            timeout_seconds=settings.JOB_TIMEOUT_SECONDS
        )
        
        # Update database status to timeout
        self.update_job_status(
            job_id,
            "timeout",
            f"Job timed out after {elapsed:.1f} seconds (limit: {settings.JOB_TIMEOUT_SECONDS}s)"
        )
        
        # Acknowledge message to prevent reprocessing
        try:
            self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
        except Exception as e:
            logger.error("timeout_ack_failed", job_id=job_id, message_id=message_id, error=str(e))

    def _check_timeout(self, stage: str, start_time: float):
        """Check if job processing has exceeded the timeout threshold.
        
        Args:
            stage: The current processing stage name
            start_time: The timestamp when processing started
            
        Raises:
            TimeoutError: If elapsed time exceeds JOB_TIMEOUT_SECONDS
        """
        elapsed = time.time() - start_time
        if elapsed > settings.JOB_TIMEOUT_SECONDS:
            raise TimeoutError(f"Job timed out at stage '{stage}' after {elapsed:.1f}s")

    def _cleanup_orphan_consumers(self):
        """Remove inactive consumers from the consumer group.
        
        Identifies consumers that have been idle longer than ORPHAN_CONSUMER_IDLE_MS
        and removes them to prevent accumulation of stale consumer entries.
        """
        try:
            # Get all consumers in the group
            consumers = self.redis_client.xinfo_consumers(
                self.stream_name,
                self.consumer_group
            )
            
            orphans_deleted = 0
            for consumer in consumers:
                consumer_name = consumer.get("name")
                idle_time = consumer.get("idle", 0)
                
                # Skip self
                if consumer_name == self.consumer_name:
                    continue
                
                # Check if orphan (idle too long)
                if idle_time > settings.ORPHAN_CONSUMER_IDLE_MS:
                    try:
                        self.redis_client.xgroup_delconsumer(
                            self.stream_name,
                            self.consumer_group,
                            consumer_name
                        )
                        orphans_deleted += 1
                        
                        logger.info(
                            "orphan_consumer_deleted",
                            consumer=consumer_name,
                            idle_time_ms=idle_time,
                            threshold_ms=settings.ORPHAN_CONSUMER_IDLE_MS
                        )
                    except Exception as e:
                        logger.warning(
                            "orphan_consumer_delete_failed",
                            consumer=consumer_name,
                            error=str(e)
                        )
            
            if orphans_deleted > 0:
                logger.info("orphan_cleanup_completed", deleted_count=orphans_deleted)
                
        except Exception as e:
            logger.error("orphan_cleanup_failed", error=str(e))
    
    def get_llm_config(self) -> Dict[str, Optional[str]]:
        """Get LLM configuration from database with caching."""
        current_time = time.time()
        
        # Return cached config if still valid
        if current_time - self.config_cache_time < self.config_cache_ttl:
            return self.config_cache
        
        # Fetch from database
        db = SessionLocal()
        try:
            config = {}
            
            # Get selected LLM provider
            provider_config = db.query(SystemConfig).filter(
                SystemConfig.key == "llm_provider"
            ).first()
            llm_provider = self._decrypt_value(provider_config.value_encrypted) if provider_config else "local_slm"
            config["llm_provider"] = llm_provider
            
            # Get API key for the selected provider (if not local)
            if llm_provider != "local_slm":
                llm_key_config = db.query(SystemConfig).filter(
                    SystemConfig.key == f"llm_api_key_{llm_provider}"
                ).first()
                config["llm_api_key"] = self._decrypt_value(llm_key_config.value_encrypted) if llm_key_config else None
            else:
                config["llm_api_key"] = None
            
            # Get LLM model
            llm_model_config = db.query(SystemConfig).filter(
                SystemConfig.key == "llm_model"
            ).first()
            config["llm_model"] = self._decrypt_value(llm_model_config.value_encrypted) if llm_model_config else None
            
            # Get temperature and max tokens
            temp_config = db.query(SystemConfig).filter(SystemConfig.key == "llm_temperature").first()
            config["llm_temperature"] = float(self._decrypt_value(temp_config.value_encrypted)) if temp_config else settings.LLM_TEMPERATURE
            
            tokens_config = db.query(SystemConfig).filter(SystemConfig.key == "llm_max_tokens").first()
            config["llm_max_tokens"] = int(self._decrypt_value(tokens_config.value_encrypted)) if tokens_config else settings.LLM_MAX_TOKENS
            
            # Update cache
            self.config_cache = config
            self.config_cache_time = current_time
            
            logger.info("llm_config_fetched", provider=llm_provider, has_api_key=bool(config["llm_api_key"]))
            
            return config
            
        finally:
            db.close()
    
    def _decrypt_value(self, encrypted_value: str) -> Optional[str]:
        """Decrypt an encrypted config value."""
        if not encrypted_value:
            return None
        try:
            from cryptography.fernet import Fernet
            import base64
            import hashlib
            import os
            
            encryption_key = os.getenv("CONFIG_ENCRYPTION_KEY", "")
            if not encryption_key:
                logger.warning("CONFIG_ENCRYPTION_KEY not set, cannot decrypt")
                return None
            
            key = hashlib.sha256(encryption_key.encode()).digest()
            fernet = Fernet(base64.urlsafe_b64encode(key))
            return fernet.decrypt(encrypted_value.encode()).decode()
        except Exception as e:
            logger.error("decryption_failed", error=str(e))
            return None
    
    def build_prompt(self, ocr_text: str) -> str:
        """Build prompt for LLM."""
        prompt = f"""Extract invoice data from the OCR text and return exactly one valid JSON object.

CRITICAL: You MUST preserve ALL text from the OCR output. Every piece of information must appear in the JSON response - either in the required fields, line_items, or extra_fields. Do not discard any data.

You must always include these top-level fields:
- invoice_number
- date
- vendor
- total
- currency
- line_items
- extra_fields

Schema:
{{
  "invoice_number": string | null,
  "date": string | null,
  "vendor": string | null,
  "total": number | null,
  "currency": string | null,
  "line_items": [
    {{
      "description": string | null,
      "quantity": number | null,
      "unit_price": number | null,
      "total": number | null
    }}
  ],
  "extra_fields": {{}}
}}

Rules:
1. Return only valid JSON. No markdown. No explanation.
2. Do not rename the required top-level fields.
3. If a required field is missing, use null.
4. Map the invoice grand total payable amount to "total".
5. EVERY field from OCR that doesn't fit required fields MUST go into "extra_fields".
6. Do not discard ANY information - all OCR text must be captured somewhere in the output.
7. Do not invent values.
8. Keep dates exactly as seen unless normalization is obvious and safe.
9. Keep line items separate; do not merge rows.
10. If multiple totals exist, prefer grand total over subtotal / before-tax total.
11. For unrecognized fields, use the OCR text as the key name in extra_fields.

For "extra_fields", include ALL additional information such as:
- gstin, pan_no, cin, tan
- invoice_type, invoice_category
- seller_details (name, address, phone, email)
- buyer_details / receiver_details (name, address, phone, email)
- shipping_address, billing_address
- tax_details, tax_breakdown
- subtotal, total_before_tax, discount
- sgst, cgst, igst, vat, cess
- bank_details (account, ifsc, branch)
- payment_terms, due_date
- acknowledgement_no, acknowledgement_date
- irn, e_way_bill_no
- vehicle_no, transport_details
- place_of_supply, place_of_delivery
- hsn_codes, sac_codes
- terms_conditions
- contact_numbers
- signatures, authorized_signatory
- ANY other text visible in the OCR output

OCR text:
{ocr_text}"""
        
        return prompt

    def build_enhanced_prompt(
        self,
        structured_text: str,
        anchors: Optional[Dict] = None,
        tables: Optional[list] = None,
        validation_results: Optional[Dict] = None
    ) -> str:
        """
        Build enhanced prompt using structured OCR metadata.

        Args:
            structured_text: Structure-aware OCR text with section markers
            anchors: Pre-extracted anchor values
            tables: Table structure information
            validation_results: Validation check results

        Returns:
            Enhanced prompt with hints and context
        """
        prompt_parts = []
        
        prompt_parts.append("""Extract invoice data from the OCR text and return exactly one valid JSON object.

You must always include these top-level fields:
- invoice_number
- date
- vendor
- total
- currency
- line_items
- extra_fields

Schema:
{
  "invoice_number": string | null,
  "date": string | null,
  "vendor": string | null,
  "total": number | null,
  "currency": string | null,
  "line_items": [
    {
      "description": string | null,
      "quantity": number | null,
      "unit_price": number | null,
      "total": number | null
    }
  ],
  "extra_fields": {}
}

Rules:
1. Return only valid JSON. No markdown. No explanation.
2. Do not rename the required top-level fields.
3. If a required field is missing, use null.
4. Map the invoice grand total payable amount to "total".
5. Put every other useful OCR field into "extra_fields".
6. Preserve all identifiable information from OCR text inside either:
   - the required fields
   - line_items
   - extra_fields
7. Do not invent values.
8. Keep dates exactly as seen unless normalization is obvious and safe.
9. Keep line items separate; do not merge rows.
10. If multiple totals exist, prefer grand total over subtotal / before-tax total.

For "extra_fields", include any additional information such as:
- gstin
- pan_no
- invoice_type
- receiver_details
- tax_details
- subtotal / total_before_tax
- sgst / cgst / igst
- bank_details
- acknowledgement_no
- acknowledgement_date
- irn
- vehicle_no
- place_of_supply
- place_of_delivery
- terms_conditions
- contact_numbers
- any other clearly identifiable fields
""")

        # Add pre-extracted anchor values as hints
        if anchors:
            hints = []
            for field_name, anchor_data in anchors.items():
                if isinstance(anchor_data, dict):
                    value = anchor_data.get("value_text", "")
                    conf = anchor_data.get("confidence", 0)
                    if value and conf > 0.7:
                        hints.append(f"- {field_name}: {value} (confidence: {conf:.2f})")
            
            if hints:
                prompt_parts.append("\nPRE-EXTRACTED VALUES (use as reference):")
                prompt_parts.extend(hints)

        # Add table structure info
        if tables:
            table_info = []
            for i, table in enumerate(tables):
                if isinstance(table, dict):
                    num_rows = table.get("num_rows", 0)
                    num_cols = table.get("num_cols", 0)
                    headers = table.get("headers", [])
                    if num_rows > 0:
                        table_info.append(f"- Table {i+1}: {num_rows} rows, {num_cols} columns")
                        if headers:
                            table_info.append(f"  Headers: {', '.join(headers)}")
            
            if table_info:
                prompt_parts.append("\nTABLE STRUCTURE:")
                prompt_parts.extend(table_info)

        # Add validation status
        if validation_results:
            passed = validation_results.get("passed", True)
            checks = validation_results.get("checks", [])
            
            prompt_parts.append("\nVALIDATION STATUS:")
            if passed:
                prompt_parts.append("- All validation checks PASSED")
            else:
                for check in checks:
                    if isinstance(check, dict):
                        name = check.get("name", "unknown")
                        check_passed = check.get("passed", True)
                        status = "PASSED" if check_passed else "FAILED"
                        prompt_parts.append(f"- {name}: {status}")

        # Add the structured text
        prompt_parts.append(f"\nINVOICE TEXT:\n{structured_text}")
        
        prompt_parts.append("\nReturn only the JSON object, no markdown formatting or additional text.")
        
        return "\n".join(prompt_parts)

    def merge_anchor_extractions(
        self,
        llm_result: dict,
        anchors: Optional[Dict]
    ) -> dict:
        """
        Merge LLM extraction with high-confidence anchor extractions.

        Prefers anchor values for key fields when confidence > 0.9.

        Args:
            llm_result: Extraction result from LLM
            anchors: Anchor extraction results

        Returns:
            Merged extraction result
        """
        if not anchors:
            return llm_result

        result = llm_result.copy()
        
        # Field mapping from anchor names to result fields
        field_mapping = {
            "invoice_number": "invoice_number",
            "invoice_date": "date",
            "grand_total": "total",
            "vendor_name": "vendor"
        }

        for anchor_name, result_field in field_mapping.items():
            if anchor_name in anchors:
                anchor_data = anchors[anchor_name]
                if isinstance(anchor_data, dict):
                    confidence = anchor_data.get("confidence", 0)
                    value = anchor_data.get("value_text", "")
                    
                    # Use anchor value if high confidence
                    if confidence > 0.9 and value:
                        # For total, try to parse as number
                        if result_field == "total":
                            try:
                                # Remove currency symbols and parse
                                clean_value = value.replace("$", "").replace(",", "").strip()
                                result[result_field] = float(clean_value)
                            except (ValueError, TypeError):
                                pass  # Keep LLM value
                        else:
                            result[result_field] = value

        return result
    
    def extract_with_cloud_llm(self, ocr_text: str, api_key: str, model: str, provider: str, temperature: float, max_tokens: int) -> dict:
        """Extract structured data using cloud LLM (OpenAI or Anthropic)."""
        try:
            prompt = self.build_prompt(ocr_text)
            system_prompt = "You are an invoice data extraction assistant. Extract structured data from invoice text and return only valid JSON."
            
            if provider == "anthropic":
                content = self._call_anthropic(api_key, model, system_prompt, prompt, temperature, max_tokens)
            else:
                # Default to OpenAI
                content = self._call_openai(api_key, model, system_prompt, prompt, temperature, max_tokens)
            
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
            
            logger.info("cloud_llm_extraction_completed", provider=provider, model=model, has_line_items=bool(extracted_data.get("line_items")))
            
            return extracted_data
            
        except json.JSONDecodeError as e:
            logger.error("json_parse_failed", error=str(e), content=content[:200])
            raise
        except Exception as e:
            logger.error("cloud_llm_extraction_failed", provider=provider, error=str(e))
            raise
    
    def _call_openai(self, api_key: str, model: str, system_prompt: str, user_prompt: str, temperature: float, max_tokens: int) -> str:
        """Call OpenAI API."""
        import openai
        
        openai.api_key = api_key
        response = openai.ChatCompletion.create(
            model=model or "gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=temperature,
            max_tokens=max_tokens
        )
        return response.choices[0].message.content.strip()
    
    def _call_anthropic(self, api_key: str, model: str, system_prompt: str, user_prompt: str, temperature: float, max_tokens: int) -> str:
        """Call Anthropic API."""
        import anthropic
        
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model=model or "claude-3-5-sonnet-20241022",
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_prompt}
            ]
        )
        return message.content[0].text
    
    def extract_with_local_slm(self, ocr_text: str) -> dict:
        """Extract structured data using local SLM."""
        try:
            prompt = self.build_prompt(ocr_text)
            
            # Generate response
            content = self.slm_client.generate(prompt)
            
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
            
            logger.info("local_slm_extraction_completed", has_line_items=bool(extracted_data.get("line_items")))
            
            return extracted_data
            
        except json.JSONDecodeError as e:
            logger.error("json_parse_failed", error=str(e), content=content[:200])
            raise
        except Exception as e:
            logger.error("local_slm_extraction_failed", error=str(e))
            raise
    
    def extract_with_llm(self, ocr_text: str) -> dict:
        """
        Extract structured data using LLM (cloud or local based on configuration).
        
        Returns:
            Extracted invoice data as dictionary
        """
        # Get configuration
        config = self.get_llm_config()
        llm_provider = config.get("llm_provider", "local_slm")
        llm_api_key = config.get("llm_api_key")
        llm_model = config.get("llm_model")
        llm_temperature = config.get("llm_temperature", settings.LLM_TEMPERATURE)
        llm_max_tokens = config.get("llm_max_tokens", settings.LLM_MAX_TOKENS)
        
        # Decide which model to use based on provider setting
        if llm_provider == "local_slm":
            logger.info("using_local_slm", model=self.slm_client.model_name)
            return self.extract_with_local_slm(ocr_text)
        elif llm_api_key:
            # Use cloud LLM
            logger.info("using_cloud_llm", provider=llm_provider, model=llm_model)
            return self.extract_with_cloud_llm(ocr_text, llm_api_key, llm_model, llm_provider, llm_temperature, llm_max_tokens)
        else:
            # Fallback to local SLM if no API key configured
            logger.warning("no_api_key_for_provider_falling_back_to_slm", provider=llm_provider)
            return self.extract_with_local_slm(ocr_text)
    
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
    
    def process_message(self, message_id: str, message_data: dict, delivery_count: int = 1):
        """Process a single message from the stream using enhanced OCR metadata.
        
        Args:
            message_id: The Redis stream message ID
            message_data: The message payload from the stream
            delivery_count: Number of times this message has been delivered (for retry tracking)
        """
        job_id = message_data.get("job_id", "unknown")
        start_time = time.time()
        
        # Log message received
        logger.info(
            "message_received",
            job_id=job_id,
            message_id=message_id,
            retry_count=delivery_count
        )
        
        # Check if already exceeded max retries - move to DLQ
        if delivery_count > settings.MAX_RETRIES:
            self._move_to_dlq(message_id, message_data, delivery_count, "Max retries exceeded")
            return
        
        confidence = message_data.get("confidence", "1.0")
        
        try:
            # Stage: Parse message data
            self._check_timeout("parse_message", start_time)
            
            # Read enhanced metadata (new fields)
            structured_text = message_data.get("structured_text")
            legacy_text = message_data.get("text")
            anchors_json = message_data.get("anchors")
            tables_json = message_data.get("tables")
            validation_json = message_data.get("validation_results")
            needs_review = message_data.get("needs_review", "false").lower() == "true"
            review_reasons_json = message_data.get("review_reasons")
            structure_quality_score = message_data.get("structure_quality_score")
            
            # Parse JSON metadata
            anchors = json.loads(anchors_json) if anchors_json else None
            tables = json.loads(tables_json) if tables_json else None
            validation_results = json.loads(validation_json) if validation_json else None
            review_reasons = json.loads(review_reasons_json) if review_reasons_json else []
            
            # Use structured_text if available, fall back to legacy text
            ocr_text = structured_text if structured_text else legacy_text
            use_enhanced = structured_text is not None
            
            # Log warning if needs review
            if needs_review:
                logger.warning(
                    "job_needs_review",
                    job_id=job_id,
                    reasons=review_reasons,
                    structure_quality_score=structure_quality_score
                )
            
            # Stage: Build prompt
            self._check_timeout("build_prompt", start_time)
            
            if use_enhanced and (anchors or tables or validation_results):
                prompt = self.build_enhanced_prompt(
                    ocr_text, anchors, tables, validation_results
                )
            else:
                prompt = self.build_prompt(ocr_text)
            
            # Get LLM config for logging
            config = self.get_llm_config()
            llm_provider = config.get("llm_provider", "local_slm")
            
            # Log inference starting
            logger.info(
                "llm_inference_starting",
                job_id=job_id,
                prompt_length=len(prompt) if prompt else 0,
                llm_provider=llm_provider,
                use_enhanced=use_enhanced
            )
            
            # Stage: LLM inference
            self._check_timeout("pre_inference", start_time)
            inference_start = time.time()
            
            extracted_data, raw_response = self._extract_with_prompt_debug(prompt)
            
            inference_time = time.time() - inference_start
            
            # Log inference completed
            logger.info(
                "llm_inference_completed",
                job_id=job_id,
                response_length=len(raw_response) if raw_response else 0,
                inference_time_seconds=round(inference_time, 2)
            )
            
            # Stage: Post-processing
            self._check_timeout("post_processing", start_time)
            
            # Store pre-merge result for debug
            parsed_result = extracted_data.copy()
            
            # Merge with high-confidence anchor extractions
            if anchors:
                extracted_data = self.merge_anchor_extractions(extracted_data, anchors)
            
            # Store LLM debug data
            try:
                self._store_llm_debug_data(
                    job_id=job_id,
                    llm_prompt=prompt,
                    llm_raw_response=raw_response,
                    llm_parsed_result=parsed_result,
                    llm_merged_result=extracted_data
                )
            except Exception as debug_err:
                logger.error("llm_debug_storage_error", job_id=job_id, error=str(debug_err))
            
            # Build result payload
            result_payload = {
                "job_id": job_id,
                "extracted_data": json.dumps(extracted_data),
                "confidence": confidence
            }
            
            # Propagate quality flags
            if needs_review:
                result_payload["needs_review"] = "true"
                result_payload["review_reasons"] = json.dumps(review_reasons)
            
            if structure_quality_score:
                result_payload["structure_quality_score"] = structure_quality_score
            
            # Push result to next stream
            self.redis_client.xadd("invoice:llm_results", result_payload)
            
            # Update job status
            self.update_job_status(job_id, "llm_complete")
            
            # Acknowledge message
            total_time = time.time() - start_time
            self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
            
            logger.info(
                "message_acknowledged",
                job_id=job_id,
                message_id=message_id,
                total_processing_time_seconds=round(total_time, 2),
                used_enhanced_prompt=use_enhanced,
                merged_anchors=anchors is not None
            )
            
        except TimeoutError as e:
            # Handle timeout - update DB and acknowledge to prevent reprocessing
            self._handle_timeout(job_id, message_id, start_time)
            
        except Exception as e:
            elapsed = time.time() - start_time
            logger.error(
                "job_processing_failed",
                job_id=job_id,
                message_id=message_id,
                delivery_count=delivery_count,
                elapsed_seconds=round(elapsed, 2),
                error=str(e),
                stage="processing"
            )
            
            # Check if we should move to DLQ or leave for reclaim
            if delivery_count >= settings.MAX_RETRIES:
                self._move_to_dlq(message_id, message_data, delivery_count, str(e))
            else:
                # Leave message pending for reclaim by another worker
                logger.info(
                    "message_left_pending_for_reclaim",
                    job_id=job_id,
                    message_id=message_id,
                    delivery_count=delivery_count,
                    max_retries=settings.MAX_RETRIES
                )

    def _extract_with_prompt(self, prompt: str) -> dict:
        """Extract data using the given prompt with configured LLM."""
        config = self.get_llm_config()
        llm_provider = config.get("llm_provider", "local_slm")
        llm_api_key = config.get("llm_api_key")
        llm_model = config.get("llm_model")
        llm_temperature = config.get("llm_temperature", settings.LLM_TEMPERATURE)
        llm_max_tokens = config.get("llm_max_tokens", settings.LLM_MAX_TOKENS)
        
        system_prompt = "You are an invoice data extraction assistant. Extract structured data from invoice text and return only valid JSON."
        
        # Generate response based on provider
        if llm_provider == "local_slm" or not llm_api_key:
            content = self.slm_client.generate(prompt)
        elif llm_provider == "anthropic":
            content = self._call_anthropic(
                llm_api_key, llm_model, system_prompt, prompt,
                llm_temperature, llm_max_tokens
            )
        else:
            content = self._call_openai(
                llm_api_key, llm_model, system_prompt, prompt,
                llm_temperature, llm_max_tokens
            )
        
        # Clean response
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()
        
        return json.loads(content)

    def _extract_with_prompt_debug(self, prompt: str) -> tuple:
        """
        Extract data using the given prompt, returning both raw response and parsed result.
        
        Returns:
            Tuple of (parsed_dict, raw_response_string)
        """
        config = self.get_llm_config()
        llm_provider = config.get("llm_provider", "local_slm")
        llm_api_key = config.get("llm_api_key")
        llm_model = config.get("llm_model")
        llm_temperature = config.get("llm_temperature", settings.LLM_TEMPERATURE)
        llm_max_tokens = config.get("llm_max_tokens", settings.LLM_MAX_TOKENS)
        
        system_prompt = "You are an invoice data extraction assistant. Extract structured data from invoice text and return only valid JSON."
        
        # Generate response based on provider
        if llm_provider == "local_slm" or not llm_api_key:
            raw_content = self.slm_client.generate(prompt)
        elif llm_provider == "anthropic":
            raw_content = self._call_anthropic(
                llm_api_key, llm_model, system_prompt, prompt,
                llm_temperature, llm_max_tokens
            )
        else:
            raw_content = self._call_openai(
                llm_api_key, llm_model, system_prompt, prompt,
                llm_temperature, llm_max_tokens
            )
        
        # Store raw response before cleaning
        raw_response = raw_content
        
        # Clean response for parsing
        content = raw_content
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()
        
        return json.loads(content), raw_response

    def _store_llm_debug_data(
        self,
        job_id: str,
        llm_prompt: str,
        llm_raw_response: str,
        llm_parsed_result: dict,
        llm_merged_result: dict
    ):
        """Store LLM debug data for the job."""
        try:
            db = SessionLocal()
            try:
                # Find the job
                job = db.query(Job).filter(Job.job_id == job_id).first()
                if not job:
                    logger.warning("job_not_found_for_llm_debug", job_id=job_id)
                    return

                # Find or create debug data record
                debug_data = db.query(OCRDebugData).filter(
                    OCRDebugData.job_id == job.id
                ).first()

                if not debug_data:
                    from datetime import datetime
                    debug_data = OCRDebugData(
                        job_id=job.id,
                        created_at=datetime.utcnow()
                    )
                    db.add(debug_data)

                # Update LLM fields
                debug_data.llm_prompt = llm_prompt
                debug_data.llm_raw_response = llm_raw_response
                debug_data.llm_parsed_result = llm_parsed_result
                debug_data.llm_merged_result = llm_merged_result

                db.commit()
                logger.info("llm_debug_data_stored", job_id=job_id)

            finally:
                db.close()
        except Exception as e:
            logger.error("llm_debug_data_storage_failed", job_id=job_id, error=str(e))
    
    def _recover_pending_messages(self):
        """Recover stale pending messages from dead consumers using XAUTOCLAIM."""
        try:
            # XAUTOCLAIM automatically transfers ownership of idle pending messages
            # Returns: [next_start_id, [[message_id, {fields}], ...], [deleted_ids]]
            result = self.redis_client.xautoclaim(
                self.stream_name,
                self.consumer_group,
                self.consumer_name,
                min_idle_time=settings.PENDING_IDLE_TIME_MS,
                start_id="0-0",
                count=10
            )
            
            if result and len(result) >= 2:
                claimed_messages = result[1]
                if claimed_messages:
                    logger.info(
                        "pending_messages_claimed",
                        count=len(claimed_messages),
                        consumer=self.consumer_name
                    )
                    for message_id, message_data in claimed_messages:
                        # Get delivery count for retry tracking
                        delivery_count = self._get_delivery_count(message_id)
                        self.process_message(message_id, message_data, delivery_count)
                        
        except redis.ResponseError as e:
            # XAUTOCLAIM requires Redis 6.2+, fall back to XPENDING + XCLAIM
            if "unknown command" in str(e).lower():
                self._recover_pending_messages_legacy()
            else:
                logger.error("pending_recovery_failed", error=str(e))
        except Exception as e:
            logger.error("pending_recovery_failed", error=str(e))
    
    def _recover_pending_messages_legacy(self):
        """Fallback pending recovery for Redis < 6.2 using XPENDING + XCLAIM."""
        try:
            # Get pending entries
            pending = self.redis_client.xpending_range(
                self.stream_name,
                self.consumer_group,
                min="-",
                max="+",
                count=10
            )
            
            if not pending:
                return
            
            # Filter for stale messages (idle > threshold) and track delivery counts
            stale_entries = [
                entry
                for entry in pending
                if entry.get("time_since_delivered", 0) > settings.PENDING_IDLE_TIME_MS
            ]
            
            if not stale_entries:
                return
            
            stale_ids = [entry["message_id"] for entry in stale_entries]
            
            # Build delivery count map from pending entries
            delivery_counts = {
                entry["message_id"]: entry.get("times_delivered", 1)
                for entry in stale_entries
            }
            
            # Claim the stale messages
            claimed = self.redis_client.xclaim(
                self.stream_name,
                self.consumer_group,
                self.consumer_name,
                min_idle_time=settings.PENDING_IDLE_TIME_MS,
                message_ids=stale_ids
            )
            
            if claimed:
                logger.info(
                    "pending_messages_claimed_legacy",
                    count=len(claimed),
                    consumer=self.consumer_name
                )
                for message_id, message_data in claimed:
                    # Get delivery count from our map
                    delivery_count = delivery_counts.get(message_id, 1)
                    self.process_message(message_id, message_data, delivery_count)
                    
        except Exception as e:
            logger.error("pending_recovery_legacy_failed", error=str(e))
    
    def run(self):
        """Start consuming messages from Redis Stream with periodic maintenance."""
        logger.info(
            "worker_started",
            worker=settings.WORKER_NAME,
            consumer=self.consumer_name,
            stream=self.stream_name,
            timeout_seconds=settings.JOB_TIMEOUT_SECONDS,
            max_retries=settings.MAX_RETRIES,
            dlq_stream=settings.DLQ_STREAM_NAME
        )
        
        # Initial cleanup and recovery on startup
        logger.info("performing_startup_maintenance")
        self._cleanup_orphan_consumers()
        self._recover_pending_messages()
        
        last_cleanup_time = time.time()
        
        while True:
            try:
                current_time = time.time()
                
                # Periodic orphan consumer cleanup
                if current_time - last_cleanup_time > settings.ORPHAN_CLEANUP_INTERVAL_SECONDS:
                    self._cleanup_orphan_consumers()
                    last_cleanup_time = current_time
                
                # Periodically check for stale pending messages
                self.pending_check_counter += 1
                if self.pending_check_counter >= settings.PENDING_CHECK_INTERVAL:
                    self.pending_check_counter = 0
                    self._recover_pending_messages()
                
                # Read new messages from stream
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
                            # New messages have delivery_count of 1
                            self.process_message(message_id, message_data, delivery_count=1)
                
                # Small delay
                time.sleep(0.1)
                
            except Exception as e:
                logger.error("worker_loop_error", error=str(e))
                time.sleep(5)


if __name__ == "__main__":
    worker = LLMWorker()
    worker.run()
