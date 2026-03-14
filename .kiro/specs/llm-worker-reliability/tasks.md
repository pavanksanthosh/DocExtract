# Implementation Plan

- [x] 1. Add configuration settings for timeout, retry, and cleanup
  - Add JOB_TIMEOUT_SECONDS (default 300), MAX_RETRIES (default 3), DLQ_STREAM_NAME settings to config.py
  - Add ORPHAN_CONSUMER_IDLE_MS (default 300000), ORPHAN_CLEANUP_INTERVAL_SECONDS (default 60) settings
  - Update existing PENDING_IDLE_TIME_MS and PENDING_CHECK_INTERVAL to use settings instead of hardcoded values
  - _Requirements: 2.2, 3.1, 4.2_

- [x] 2. Implement delivery count tracking helper
  - [x] 2.1 Create `_get_delivery_count` method to query XPENDING for a specific message's delivery count
    - Use XPENDING with message ID range to get delivery attempts
    - Return delivery count as integer, default to 1 if not found
    - _Requirements: 3.1, 3.2_

- [x] 3. Implement dead-letter queue handling
  - [x] 3.1 Create `_move_to_dlq` method
    - Build DLQ entry with original_message_id, job_id, original_data, retry_count, error_message, failed_at, consumer
    - XADD entry to DLQ stream (invoice:llm_dlq)
    - Update job status to "failed" with descriptive error message
    - XACK original message to remove from pending
    - Log warning with all relevant details
    - _Requirements: 3.3, 3.4, 3.5, 3.6_

- [x] 4. Implement timeout handling
  - [x] 4.1 Create `_handle_timeout` method
    - Calculate elapsed time from start_time
    - Log timeout error with job_id, message_id, elapsed_seconds, timeout_seconds
    - Update job status to "timeout" with descriptive error message
    - XACK message to prevent reprocessing
    - _Requirements: 2.3, 2.4, 6.1, 6.2_

  - [x] 4.2 Create `_check_timeout` helper function
    - Accept stage name and start_time parameters
    - Calculate elapsed time and compare against JOB_TIMEOUT_SECONDS
    - Raise TimeoutError with stage name and elapsed time if exceeded
    - _Requirements: 2.2_

- [x] 5. Refactor process_message with timeout and retry logic
  - [x] 5.1 Update `process_message` signature to accept delivery_count parameter
    - Add delivery_count parameter with default value of 1
    - Log message_received event with job_id, message_id, retry_count at entry
    - Check if delivery_count exceeds MAX_RETRIES and move to DLQ if so
    - _Requirements: 3.1, 3.2, 5.1_

  - [x] 5.2 Add timeout checks throughout processing stages
    - Record start_time at beginning of processing
    - Add timeout check before parsing message data
    - Add timeout check before building prompt
    - Add timeout check before LLM inference
    - Add timeout check after inference before post-processing
    - Wrap processing in try/except for TimeoutError
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 5.3 Add comprehensive logging at each stage
    - Log llm_inference_starting with job_id, prompt_length, llm_provider
    - Log llm_inference_completed with job_id, response_length, inference_time_seconds
    - Log message_acknowledged with job_id, message_id, total_processing_time_seconds
    - Log errors with job_id, stage_name, error_message
    - _Requirements: 5.2, 5.3, 5.4, 5.5_

  - [x] 5.4 Update error handling to use delivery count for retry decisions
    - On processing failure, check delivery_count against MAX_RETRIES
    - If under limit, log error and leave message pending for reclaim
    - If at/over limit, call _move_to_dlq
    - _Requirements: 3.2, 3.3_

- [x] 6. Implement orphan consumer cleanup
  - [x] 6.1 Create `_cleanup_orphan_consumers` method
    - Call XINFO CONSUMERS to get all consumers in the group
    - Filter consumers with idle time > ORPHAN_CONSUMER_IDLE_MS
    - Skip self (current consumer_name)
    - Delete orphan consumers using XGROUP DELCONSUMER
    - Log orphan_consumer_deleted with consumer name and idle_time_ms
    - _Requirements: 4.1, 4.2, 4.3, 4.5_

- [x] 7. Enhance XAUTOCLAIM recovery with delivery count
  - [x] 7.1 Update `_recover_pending_messages` to track delivery count
    - After claiming messages, get delivery count for each using _get_delivery_count
    - Pass delivery_count to process_message
    - Log pending_messages_claimed with count and consumer name
    - _Requirements: 1.1, 1.2, 1.3, 3.1_

  - [x] 7.2 Update `_recover_pending_messages_legacy` to track delivery count
    - Get delivery count from XPENDING response
    - Pass delivery_count to process_message
    - _Requirements: 1.4, 3.1_

- [x] 8. Update main run loop with periodic maintenance
  - [x] 8.1 Add orphan cleanup to startup sequence
    - Call _cleanup_orphan_consumers before _recover_pending_messages on startup
    - _Requirements: 4.1_

  - [x] 8.2 Add periodic orphan cleanup in main loop
    - Track last_cleanup_time
    - Call _cleanup_orphan_consumers when ORPHAN_CLEANUP_INTERVAL_SECONDS elapsed
    - _Requirements: 4.4_

  - [x] 8.3 Update startup logging with new configuration values
    - Log timeout_seconds, max_retries, dlq_stream in worker_started event
    - _Requirements: 5.1_

- [x] 9. Update database status handling for timeout
  - [x] 9.1 Update `update_job_status` to handle "timeout" status
    - Ensure method accepts "timeout" as valid status value
    - Verify error_message is properly stored for timeout cases
    - _Requirements: 6.1, 6.2, 6.3_

- [x] 10. Write unit tests for new functionality
  - [x] 10.1 Test timeout detection and handling
    - Test _check_timeout raises TimeoutError when exceeded
    - Test _handle_timeout updates job status correctly
    - Test message is acknowledged after timeout
  - [x] 10.2 Test DLQ functionality
    - Test _move_to_dlq creates correct DLQ entry
    - Test job status updated to failed
    - Test original message acknowledged
  - [x] 10.3 Test orphan consumer cleanup
    - Test identification of idle consumers
    - Test self-consumer not deleted
    - Test XGROUP DELCONSUMER called for orphans
  - _Requirements: All_
