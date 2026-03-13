"""LLM worker for extracting structured data from OCR text."""
import structlog
import logging
import sys
import redis
import time
import json
import os
from sqlalchemy.orm import Session
from typing import Optional, Dict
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
        """Generate response from local SLM."""
        if self.model is None:
            self.load_model()
        
        try:
            # Format prompt for chat model
            messages = [
                {"role": "system", "content": "You are an invoice data extraction assistant. Extract structured data from invoice text and return only valid JSON."},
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
            
            # Generate
            with torch.no_grad():
                outputs = self.model.generate(
                    **inputs,
                    max_new_tokens=settings.SLM_MAX_TOKENS,
                    temperature=settings.SLM_TEMPERATURE,
                    do_sample=True,
                    top_p=0.95,
                    pad_token_id=self.tokenizer.eos_token_id
                )
            
            # Decode
            response = self.tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
            
            return response.strip()
            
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
        
        # Pending message recovery config
        self.pending_idle_time_ms = 60000  # Reclaim messages idle for 60 seconds
        self.pending_check_interval = 10  # Check for pending messages every 10 iterations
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
        prompt = f"""Convert this invoice OCR text into structured JSON. 

IMPORTANT: Include ALL information from the text. Do not filter or omit any data.
- Extract every key-value pair you can identify
- Include all line items with all their columns
- Preserve all identifiers, codes, numbers, dates, names, addresses
- Include tax details (GSTIN, HSN, SAC, SGST, CGST, IGST, VAT, etc.)
- Include bank details, payment terms, references
- Detect currency from symbols (₹, $, €, £) or text (INR, USD, Rs., etc.)

OCR Text:
{ocr_text}

Return ONLY valid JSON with all extracted data, no markdown formatting."""
        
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
        
        prompt_parts.append("""Convert this invoice OCR text into structured JSON.

IMPORTANT: Include ALL information from the text. Do not filter or omit any data.
- Extract every key-value pair you can identify
- Include all line items with all their columns  
- Preserve all identifiers, codes, numbers, dates, names, addresses
- Include tax details (GSTIN, HSN, SAC, SGST, CGST, IGST, VAT, etc.)
- Include bank details, payment terms, references
- Detect currency from symbols (₹, $, €, £) or text (INR, USD, Rs., etc.)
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
    
    def process_message(self, message_id: str, message_data: dict):
        """Process a single message from the stream using enhanced OCR metadata."""
        job_id = message_data.get("job_id")
        confidence = message_data.get("confidence", "1.0")
        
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
        
        max_retries = 3
        retry_delays = [1, 2, 4]
        
        # Log warning if needs review
        if needs_review:
            logger.warning(
                "job_needs_review",
                job_id=job_id,
                reasons=review_reasons,
                structure_quality_score=structure_quality_score
            )
        
        for attempt in range(max_retries):
            try:
                logger.info(
                    "processing_job",
                    job_id=job_id,
                    text_length=len(ocr_text) if ocr_text else 0,
                    use_enhanced=use_enhanced,
                    has_anchors=anchors is not None,
                    has_tables=tables is not None,
                    attempt=attempt + 1
                )
                
                # Build prompt based on available metadata
                if use_enhanced and (anchors or tables or validation_results):
                    prompt = self.build_enhanced_prompt(
                        ocr_text, anchors, tables, validation_results
                    )
                else:
                    prompt = self.build_prompt(ocr_text)
                
                # Extract with LLM using the appropriate prompt
                extracted_data, raw_response = self._extract_with_prompt_debug(prompt)
                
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
                self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
                
                logger.info(
                    "job_processed_successfully",
                    job_id=job_id,
                    used_enhanced_prompt=use_enhanced,
                    merged_anchors=anchors is not None
                )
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
                min_idle_time=self.pending_idle_time_ms,
                start_id="0-0",
                count=10
            )
            
            if result and len(result) >= 2:
                claimed_messages = result[1]
                if claimed_messages:
                    logger.info(
                        "pending_messages_recovered",
                        count=len(claimed_messages),
                        consumer=self.consumer_name
                    )
                    for message_id, message_data in claimed_messages:
                        self.process_message(message_id, message_data)
                        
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
            
            # Filter for stale messages (idle > threshold)
            stale_ids = [
                entry["message_id"]
                for entry in pending
                if entry.get("time_since_delivered", 0) > self.pending_idle_time_ms
            ]
            
            if not stale_ids:
                return
            
            # Claim the stale messages
            claimed = self.redis_client.xclaim(
                self.stream_name,
                self.consumer_group,
                self.consumer_name,
                min_idle_time=self.pending_idle_time_ms,
                message_ids=stale_ids
            )
            
            if claimed:
                logger.info(
                    "pending_messages_recovered_legacy",
                    count=len(claimed),
                    consumer=self.consumer_name
                )
                for message_id, message_data in claimed:
                    self.process_message(message_id, message_data)
                    
        except Exception as e:
            logger.error("pending_recovery_legacy_failed", error=str(e))
    
    def run(self):
        """Start consuming messages from Redis Stream."""
        logger.info(
            "worker_started",
            worker=settings.WORKER_NAME,
            stream=self.stream_name
        )
        
        # Recover any stale pending messages on startup
        logger.info("checking_pending_messages_on_startup")
        self._recover_pending_messages()
        
        while True:
            try:
                # Periodically check for stale pending messages
                self.pending_check_counter += 1
                if self.pending_check_counter >= self.pending_check_interval:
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
                            self.process_message(message_id, message_data)
                
                # Small delay
                time.sleep(0.1)
                
            except Exception as e:
                logger.error("worker_error", error=str(e))
                time.sleep(5)


if __name__ == "__main__":
    worker = LLMWorker()
    worker.run()
