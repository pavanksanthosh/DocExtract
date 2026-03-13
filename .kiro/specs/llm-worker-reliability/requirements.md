# Requirements Document

## Introduction

This document specifies requirements for improving the reliability and observability of the LLM worker's Redis stream processing. The improvements focus on robust message recovery using XAUTOCLAIM, job-level timeouts to prevent stuck processing, dead-letter queue handling for persistent failures, orphan consumer cleanup, and comprehensive logging throughout the processing lifecycle.

## Glossary

- **LLM_Worker**: The Python worker service that consumes OCR results from Redis streams and extracts structured invoice data using LLM inference
- **Redis_Stream**: The Redis data structure (`invoice:ocr_results`) used for message queuing between OCR and LLM workers
- **Consumer_Group**: A Redis stream consumer group (`llm-workers`) that enables distributed message processing with acknowledgment tracking
- **XAUTOCLAIM**: A Redis command that automatically transfers ownership of idle pending messages to a new consumer
- **Dead_Letter_Queue (DLQ)**: A separate Redis stream (`invoice:llm_dlq`) for messages that have exceeded maximum retry attempts
- **Pending_Message**: A message that has been delivered to a consumer but not yet acknowledged (XACK)
- **Orphan_Consumer**: A consumer entry in the consumer group that is no longer active (worker crashed/restarted)
- **Job_Timeout**: The maximum duration (5 minutes) allowed for processing a single job before it is considered failed
- **Retry_Count**: The number of times a message has been attempted for processing, tracked via Redis message metadata

## Requirements

### Requirement 1: XAUTOCLAIM-Based Message Recovery

**User Story:** As a system operator, I want idle pending messages to be automatically reclaimed by active workers, so that jobs don't get stuck when workers crash or restart.

#### Acceptance Criteria

1. WHEN the LLM_Worker starts, THE LLM_Worker SHALL execute XAUTOCLAIM to recover messages idle for more than 60 seconds.
2. WHILE the LLM_Worker is running, THE LLM_Worker SHALL periodically execute XAUTOCLAIM every 10 processing iterations to reclaim idle messages.
3. WHEN XAUTOCLAIM returns claimed messages, THE LLM_Worker SHALL process each claimed message through the standard processing pipeline.
4. IF XAUTOCLAIM is not supported by the Redis version, THEN THE LLM_Worker SHALL fall back to using XPENDING and XCLAIM commands.

### Requirement 2: Job Processing Timeout

**User Story:** As a system operator, I want jobs that take too long to be automatically failed and skipped, so that one slow inference doesn't block the entire queue.

#### Acceptance Criteria

1. WHEN the LLM_Worker begins processing a job, THE LLM_Worker SHALL record the processing start time.
2. WHILE processing a job, THE LLM_Worker SHALL check elapsed time against the configured JOB_TIMEOUT_SECONDS (default 300 seconds).
3. IF the job processing time exceeds JOB_TIMEOUT_SECONDS, THEN THE LLM_Worker SHALL terminate processing, update the job status to "timeout" in the database, acknowledge the message, and log the timeout event.
4. WHEN a job times out, THE LLM_Worker SHALL include the elapsed time and job_id in the timeout error message stored in the database.

### Requirement 3: Retry Count Tracking and Dead-Letter Queue

**User Story:** As a system operator, I want messages that repeatedly fail to be moved to a dead-letter queue, so that they don't block processing and can be investigated later.

#### Acceptance Criteria

1. WHEN the LLM_Worker claims or receives a message, THE LLM_Worker SHALL read the retry count from the message's delivery count metadata.
2. IF a message processing fails and the retry count is less than MAX_RETRIES (default 3), THEN THE LLM_Worker SHALL increment the retry count and leave the message pending for reclaim.
3. IF a message processing fails and the retry count equals or exceeds MAX_RETRIES, THEN THE LLM_Worker SHALL move the message to the dead-letter queue stream (`invoice:llm_dlq`).
4. WHEN moving a message to the DLQ, THE LLM_Worker SHALL include the original message data, job_id, final error message, retry count, and timestamp.
5. WHEN a message is moved to the DLQ, THE LLM_Worker SHALL update the job status to "failed" with error message indicating DLQ placement.
6. WHEN a message is moved to the DLQ, THE LLM_Worker SHALL acknowledge (XACK) the original message to remove it from the pending list.

### Requirement 4: Orphan Consumer Cleanup

**User Story:** As a system operator, I want inactive consumer entries to be automatically cleaned up, so that the consumer group doesn't accumulate stale entries from restarted workers.

#### Acceptance Criteria

1. WHEN the LLM_Worker starts, THE LLM_Worker SHALL query the consumer group for all consumers using XINFO CONSUMERS.
2. WHEN listing consumers, THE LLM_Worker SHALL identify orphan consumers that have been idle for more than ORPHAN_CONSUMER_IDLE_MS (default 300000ms / 5 minutes).
3. IF orphan consumers are identified, THEN THE LLM_Worker SHALL delete them using XGROUP DELCONSUMER.
4. WHILE the LLM_Worker is running, THE LLM_Worker SHALL perform orphan consumer cleanup every 60 seconds.
5. WHEN deleting an orphan consumer, THE LLM_Worker SHALL log the consumer name and idle time.

### Requirement 5: Comprehensive Processing Lifecycle Logging

**User Story:** As a developer debugging issues, I want detailed logs at each processing stage, so that I can identify exactly where processing hangs or fails.

#### Acceptance Criteria

1. WHEN a message is received from the stream, THE LLM_Worker SHALL log the event with job_id, message_id, and retry count.
2. WHEN starting LLM inference, THE LLM_Worker SHALL log the event with job_id, prompt length, and LLM provider.
3. WHEN LLM inference completes, THE LLM_Worker SHALL log the event with job_id, response length, and elapsed inference time.
4. WHEN acknowledging a message (XACK), THE LLM_Worker SHALL log the event with job_id, message_id, and total processing time.
5. IF any processing stage fails, THEN THE LLM_Worker SHALL log the error with job_id, stage name, error message, and stack trace.
6. WHEN a job times out, THE LLM_Worker SHALL log the timeout with job_id, elapsed time, and the stage where timeout occurred.

### Requirement 6: Database and Redis State Synchronization on Timeout/Failure

**User Story:** As a system operator, I want the database and Redis to stay synchronized when jobs fail or timeout, so that the system state is always consistent.

#### Acceptance Criteria

1. WHEN a job fails or times out, THE LLM_Worker SHALL update the job status in the database before acknowledging the Redis message.
2. WHEN updating job status to "failed" or "timeout", THE LLM_Worker SHALL set the error_message field with a descriptive message including the failure reason.
3. WHEN a job is moved to DLQ, THE LLM_Worker SHALL update the job status to "failed" with error_message indicating "Moved to dead-letter queue after N retries".
4. IF database update fails during failure handling, THEN THE LLM_Worker SHALL log the database error and still acknowledge the Redis message to prevent infinite loops.
