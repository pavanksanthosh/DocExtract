# Design Document: LLM Worker Reliability Improvements

## Overview

This design enhances the LLM worker's Redis stream processing with robust reliability features including XAUTOCLAIM-based message recovery, job-level timeouts, dead-letter queue handling, orphan consumer cleanup, and comprehensive logging. The implementation maintains backward compatibility while adding configurable timeout and retry parameters.

## Architecture

```mermaid
flowchart TD
    subgraph Redis
        STREAM[invoice:ocr_results]
        DLQ[invoice:llm_dlq]
        CG[Consumer Group: llm-workers]
    end
    
    subgraph LLM Worker
        MAIN[Main Loop]
        RECOVER[Recovery Manager]
        PROCESS[Message Processor]
        TIMEOUT[Timeout Monitor]
        CLEANUP[Consumer Cleanup]
    end
    
    subgraph Database
        JOBS[(jobs table)]
    end
    
    STREAM --> CG
    CG --> MAIN
    MAIN --> RECOVER
    MAIN --> PROCESS
    PROCESS --> TIMEOUT
    RECOVER -->|XAUTOCLAIM| CG
    CLEANUP -->|XGROUP DELCONSUMER| CG
    PROCESS -->|failed after retries| DLQ
    PROCESS -->|update status| JOBS
    TIMEOUT -->|timeout status| JOBS
```

## Components and Interfaces

### 1. Configuration Extensions (config.py)

New settings added to the Settings class:

```python
class Settings:
    # Existing settings...
    
    # Job Processing Timeout
    JOB_TIMEOUT_SECONDS: int = int(os.getenv("JOB_TIMEOUT_SECONDS", "300"))  # 5 minutes
    
    # Retry and DLQ Configuration
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))
    DLQ_STREAM_NAME: str = os.getenv("DLQ_STREAM_NAME", "invoice:llm_dlq")
    
    # Pending Message Recovery
    PENDING_IDLE_TIME_MS: int = int(os.getenv("PENDING_IDLE_TIME_MS", "60000"))  # 60 seconds
    PENDING_CHECK_INTERVAL: int = int(os.getenv("PENDING_CHECK_INTERVAL", "10"))
    
    # Orphan Consumer Cleanup
    ORPHAN_CONSUMER_IDLE_MS: int = int(os.getenv("ORPHAN_CONSUMER_IDLE_MS", "300000"))  # 5 minutes
    ORPHAN_CLEANUP_INTERVAL_SECONDS: int = int(os.getenv("ORPHAN_CLEANUP_INTERVAL_SECONDS", "60"))
```

### 2. Message Processing with Timeout (LLMWorker class)

The `process_message` method is enhanced with timeout handling:

```python
def process_message(self, message_id: str, message_data: dict, delivery_count: int = 1):
    """Process a single message with timeout monitoring."""
    job_id = message_data.get("job_id")
    start_time = time.time()
    
    # Log message received
    logger.info(
        "message_received",
        job_id=job_id,
        message_id=message_id,
        retry_count=delivery_count
    )
    
    try:
        # Check if already exceeded retries
        if delivery_count > settings.MAX_RETRIES:
            self._move_to_dlq(message_id, message_data, delivery_count, "Max retries exceeded")
            return
        
        # Process with timeout check
        self._process_with_timeout(job_id, message_id, message_data, start_time)
        
    except TimeoutError as e:
        self._handle_timeout(job_id, message_id, start_time)
    except Exception as e:
        self._handle_processing_error(job_id, message_id, message_data, delivery_count, e)
```

### 3. Timeout Monitoring

Timeout checking integrated into LLM inference:

```python
def _process_with_timeout(self, job_id: str, message_id: str, message_data: dict, start_time: float):
    """Process job with timeout monitoring."""
    
    def check_timeout(stage: str):
        elapsed = time.time() - start_time
        if elapsed > settings.JOB_TIMEOUT_SECONDS:
            raise TimeoutError(f"Job timed out at stage '{stage}' after {elapsed:.1f}s")
    
    # Stage 1: Parse message data
    check_timeout("parse_message")
    ocr_text = message_data.get("structured_text") or message_data.get("text")
    
    # Stage 2: Build prompt
    check_timeout("build_prompt")
    logger.info("llm_inference_starting", job_id=job_id, prompt_length=len(prompt))
    
    # Stage 3: LLM inference (main processing)
    inference_start = time.time()
    check_timeout("pre_inference")
    extracted_data, raw_response = self._extract_with_prompt_debug(prompt)
    inference_time = time.time() - inference_start
    
    logger.info(
        "llm_inference_completed",
        job_id=job_id,
        response_length=len(raw_response),
        inference_time_seconds=inference_time
    )
    
    # Stage 4: Post-processing
    check_timeout("post_processing")
    # ... merge anchors, store debug data, push to next stream
    
    # Stage 5: Acknowledge
    total_time = time.time() - start_time
    self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
    
    logger.info(
        "message_acknowledged",
        job_id=job_id,
        message_id=message_id,
        total_processing_time_seconds=total_time
    )
```

### 4. Dead-Letter Queue Handler

```python
def _move_to_dlq(self, message_id: str, message_data: dict, retry_count: int, error_message: str):
    """Move failed message to dead-letter queue."""
    job_id = message_data.get("job_id")
    
    dlq_entry = {
        "original_message_id": message_id,
        "job_id": job_id,
        "original_data": json.dumps(message_data),
        "retry_count": str(retry_count),
        "error_message": error_message,
        "failed_at": datetime.utcnow().isoformat(),
        "consumer": self.consumer_name
    }
    
    # Add to DLQ
    self.redis_client.xadd(settings.DLQ_STREAM_NAME, dlq_entry)
    
    # Update job status
    self.update_job_status(
        job_id,
        "failed",
        f"Moved to dead-letter queue after {retry_count} retries: {error_message}"
    )
    
    # Acknowledge original message
    self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
    
    logger.warning(
        "message_moved_to_dlq",
        job_id=job_id,
        message_id=message_id,
        retry_count=retry_count,
        error=error_message
    )
```

### 5. Timeout Handler

```python
def _handle_timeout(self, job_id: str, message_id: str, start_time: float):
    """Handle job timeout."""
    elapsed = time.time() - start_time
    
    logger.error(
        "job_timeout",
        job_id=job_id,
        message_id=message_id,
        elapsed_seconds=elapsed,
        timeout_seconds=settings.JOB_TIMEOUT_SECONDS
    )
    
    # Update database
    self.update_job_status(
        job_id,
        "timeout",
        f"Job timed out after {elapsed:.1f} seconds (limit: {settings.JOB_TIMEOUT_SECONDS}s)"
    )
    
    # Acknowledge to prevent reprocessing
    self.redis_client.xack(self.stream_name, self.consumer_group, message_id)
```

### 6. Enhanced XAUTOCLAIM Recovery

```python
def _recover_pending_messages(self):
    """Recover stale pending messages using XAUTOCLAIM with delivery count tracking."""
    try:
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
                    # Get delivery count from XPENDING
                    delivery_count = self._get_delivery_count(message_id)
                    self.process_message(message_id, message_data, delivery_count)
                    
    except redis.ResponseError as e:
        if "unknown command" in str(e).lower():
            self._recover_pending_messages_legacy()
        else:
            logger.error("pending_recovery_failed", error=str(e))
```

### 7. Orphan Consumer Cleanup

```python
def _cleanup_orphan_consumers(self):
    """Remove inactive consumers from the consumer group."""
    try:
        consumers = self.redis_client.xinfo_consumers(
            self.stream_name,
            self.consumer_group
        )
        
        for consumer in consumers:
            consumer_name = consumer.get("name")
            idle_time = consumer.get("idle", 0)
            
            # Skip self
            if consumer_name == self.consumer_name:
                continue
            
            # Check if orphan (idle too long)
            if idle_time > settings.ORPHAN_CONSUMER_IDLE_MS:
                # Delete orphan consumer
                self.redis_client.xgroup_delconsumer(
                    self.stream_name,
                    self.consumer_group,
                    consumer_name
                )
                
                logger.info(
                    "orphan_consumer_deleted",
                    consumer=consumer_name,
                    idle_time_ms=idle_time
                )
                
    except Exception as e:
        logger.error("orphan_cleanup_failed", error=str(e))
```

### 8. Enhanced Main Loop

```python
def run(self):
    """Start consuming messages with periodic maintenance tasks."""
    logger.info(
        "worker_started",
        worker=settings.WORKER_NAME,
        consumer=self.consumer_name,
        timeout_seconds=settings.JOB_TIMEOUT_SECONDS,
        max_retries=settings.MAX_RETRIES
    )
    
    # Initial cleanup and recovery
    self._cleanup_orphan_consumers()
    self._recover_pending_messages()
    
    last_cleanup_time = time.time()
    
    while True:
        try:
            current_time = time.time()
            
            # Periodic orphan cleanup
            if current_time - last_cleanup_time > settings.ORPHAN_CLEANUP_INTERVAL_SECONDS:
                self._cleanup_orphan_consumers()
                last_cleanup_time = current_time
            
            # Periodic pending message recovery
            self.pending_check_counter += 1
            if self.pending_check_counter >= settings.PENDING_CHECK_INTERVAL:
                self.pending_check_counter = 0
                self._recover_pending_messages()
            
            # Read new messages
            messages = self.redis_client.xreadgroup(
                self.consumer_group,
                self.consumer_name,
                {self.stream_name: ">"},
                count=1,
                block=1000
            )
            
            if messages:
                for stream_name, stream_messages in messages:
                    for message_id, message_data in stream_messages:
                        self.process_message(message_id, message_data, delivery_count=1)
            
            time.sleep(0.1)
            
        except Exception as e:
            logger.error("worker_loop_error", error=str(e))
            time.sleep(5)
```

## Data Models

### Dead-Letter Queue Entry Structure

```python
{
    "original_message_id": str,      # Original Redis message ID
    "job_id": str,                   # Job UUID
    "original_data": str,            # JSON-encoded original message
    "retry_count": str,              # Number of delivery attempts
    "error_message": str,            # Final error that caused DLQ placement
    "failed_at": str,                # ISO timestamp
    "consumer": str                  # Consumer that moved it to DLQ
}
```

### Job Status Values

Extended status enum:
- `pending` - Initial state
- `processing` - Being processed
- `ocr_complete` - OCR finished, awaiting LLM
- `llm_complete` - LLM finished, awaiting validation
- `completed` - Successfully processed
- `failed` - Processing failed (includes DLQ)
- `timeout` - Processing exceeded time limit (new)

## Error Handling

### Timeout Handling Flow

```mermaid
sequenceDiagram
    participant W as Worker
    participant R as Redis
    participant DB as Database
    
    W->>W: Start processing (record start_time)
    W->>W: Check timeout at each stage
    alt Timeout exceeded
        W->>DB: Update job status = "timeout"
        W->>R: XACK message
        W->>W: Log timeout event
    else Processing completes
        W->>R: XADD to next stream
        W->>DB: Update job status
        W->>R: XACK message
    end
```

### Retry and DLQ Flow

```mermaid
sequenceDiagram
    participant W as Worker
    participant R as Redis
    participant DLQ as DLQ Stream
    participant DB as Database
    
    W->>R: XREADGROUP / XAUTOCLAIM
    R-->>W: Message (delivery_count)
    
    alt delivery_count > MAX_RETRIES
        W->>DLQ: XADD (message + metadata)
        W->>DB: Update status = "failed"
        W->>R: XACK original message
    else Processing fails
        W->>W: Log error, leave pending
        Note over W,R: Message will be reclaimed later
    else Processing succeeds
        W->>R: XADD to next stream
        W->>DB: Update status
        W->>R: XACK message
    end
```

## Testing Strategy

### Unit Tests

1. **Timeout Detection Tests**
   - Test timeout triggers at correct threshold
   - Test timeout handling updates database correctly
   - Test message acknowledgment after timeout

2. **DLQ Tests**
   - Test message moves to DLQ after max retries
   - Test DLQ entry contains all required fields
   - Test original message is acknowledged

3. **Orphan Cleanup Tests**
   - Test identification of idle consumers
   - Test deletion of orphan consumers
   - Test self-consumer is not deleted

### Integration Tests

1. **End-to-End Timeout Test**
   - Submit job that will timeout
   - Verify job status becomes "timeout"
   - Verify message is acknowledged

2. **DLQ Integration Test**
   - Submit job that will fail repeatedly
   - Verify message appears in DLQ
   - Verify job status is "failed"

3. **Recovery Test**
   - Start worker, submit job, kill worker mid-processing
   - Start new worker
   - Verify job is recovered and processed
