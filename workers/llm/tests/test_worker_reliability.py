"""Tests for LLM worker reliability features: timeout, DLQ, and orphan cleanup."""
import pytest
import time
import json
from unittest.mock import Mock, MagicMock, patch
from datetime import datetime


class TestTimeoutHandling:
    """Tests for timeout detection and handling."""

    @patch('workers.llm.worker.settings')
    def test_check_timeout_raises_when_exceeded(self, mock_settings):
        """Test that _check_timeout raises TimeoutError when time limit exceeded."""
        mock_settings.JOB_TIMEOUT_SECONDS = 5
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        with patch('workers.llm.worker.redis.Redis'):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                
                # Start time 10 seconds ago (exceeds 5 second timeout)
                start_time = time.time() - 10
                
                with pytest.raises(TimeoutError) as exc_info:
                    worker._check_timeout("test_stage", start_time)
                
                assert "test_stage" in str(exc_info.value)
                assert "timed out" in str(exc_info.value)

    @patch('workers.llm.worker.settings')
    def test_check_timeout_does_not_raise_when_within_limit(self, mock_settings):
        """Test that _check_timeout does not raise when within time limit."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        with patch('workers.llm.worker.redis.Redis'):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                
                # Start time 1 second ago (within 300 second timeout)
                start_time = time.time() - 1
                
                # Should not raise
                worker._check_timeout("test_stage", start_time)

    @patch('workers.llm.worker.settings')
    def test_handle_timeout_updates_job_status(self, mock_settings):
        """Test that _handle_timeout updates job status to timeout."""
        mock_settings.JOB_TIMEOUT_SECONDS = 5
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.update_job_status = Mock()
                
                start_time = time.time() - 10
                worker._handle_timeout("test-job-123", "msg-456", start_time)
                
                # Verify job status updated to timeout
                worker.update_job_status.assert_called_once()
                call_args = worker.update_job_status.call_args
                assert call_args[0][0] == "test-job-123"
                assert call_args[0][1] == "timeout"
                assert "timed out" in call_args[0][2]

    @patch('workers.llm.worker.settings')
    def test_handle_timeout_acknowledges_message(self, mock_settings):
        """Test that _handle_timeout acknowledges the message."""
        mock_settings.JOB_TIMEOUT_SECONDS = 5
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.update_job_status = Mock()
                
                start_time = time.time() - 10
                worker._handle_timeout("test-job-123", "msg-456", start_time)
                
                # Verify message acknowledged
                mock_redis.xack.assert_called_once_with(
                    worker.stream_name,
                    worker.consumer_group,
                    "msg-456"
                )


class TestDeadLetterQueue:
    """Tests for dead-letter queue functionality."""

    @patch('workers.llm.worker.settings')
    def test_move_to_dlq_creates_correct_entry(self, mock_settings):
        """Test that _move_to_dlq creates DLQ entry with all required fields."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.update_job_status = Mock()
                
                message_data = {"job_id": "test-job-123", "text": "invoice text"}
                worker._move_to_dlq("msg-456", message_data, 3, "Test error")
                
                # Verify XADD called with DLQ stream
                mock_redis.xadd.assert_called_once()
                call_args = mock_redis.xadd.call_args
                assert call_args[0][0] == "invoice:llm_dlq"
                
                dlq_entry = call_args[0][1]
                assert dlq_entry["original_message_id"] == "msg-456"
                assert dlq_entry["job_id"] == "test-job-123"
                assert dlq_entry["retry_count"] == "3"
                assert dlq_entry["error_message"] == "Test error"
                assert "failed_at" in dlq_entry
                assert "consumer" in dlq_entry

    @patch('workers.llm.worker.settings')
    def test_move_to_dlq_updates_job_status_to_failed(self, mock_settings):
        """Test that _move_to_dlq updates job status to failed."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.update_job_status = Mock()
                
                message_data = {"job_id": "test-job-123"}
                worker._move_to_dlq("msg-456", message_data, 3, "Test error")
                
                # Verify job status updated to failed
                worker.update_job_status.assert_called_once()
                call_args = worker.update_job_status.call_args
                assert call_args[0][0] == "test-job-123"
                assert call_args[0][1] == "failed"
                assert "dead-letter queue" in call_args[0][2]
                assert "3 retries" in call_args[0][2]

    @patch('workers.llm.worker.settings')
    def test_move_to_dlq_acknowledges_original_message(self, mock_settings):
        """Test that _move_to_dlq acknowledges the original message."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.update_job_status = Mock()
                
                message_data = {"job_id": "test-job-123"}
                worker._move_to_dlq("msg-456", message_data, 3, "Test error")
                
                # Verify message acknowledged
                mock_redis.xack.assert_called_once_with(
                    worker.stream_name,
                    worker.consumer_group,
                    "msg-456"
                )


class TestOrphanConsumerCleanup:
    """Tests for orphan consumer cleanup functionality."""

    @patch('workers.llm.worker.settings')
    def test_cleanup_identifies_idle_consumers(self, mock_settings):
        """Test that _cleanup_orphan_consumers identifies consumers idle too long."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000  # 5 minutes
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        # Return consumers: one active, one orphan (idle > 5 min)
        mock_redis.xinfo_consumers.return_value = [
            {"name": "llm-worker-active", "idle": 1000},      # 1 second idle
            {"name": "llm-worker-orphan", "idle": 600000},    # 10 minutes idle
        ]
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.consumer_name = "llm-worker-current"
                
                worker._cleanup_orphan_consumers()
                
                # Verify orphan consumer deleted
                mock_redis.xgroup_delconsumer.assert_called_once_with(
                    worker.stream_name,
                    worker.consumer_group,
                    "llm-worker-orphan"
                )

    @patch('workers.llm.worker.settings')
    def test_cleanup_does_not_delete_self(self, mock_settings):
        """Test that _cleanup_orphan_consumers does not delete the current consumer."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                
                # Return only self as consumer (even if idle)
                mock_redis.xinfo_consumers.return_value = [
                    {"name": worker.consumer_name, "idle": 600000},  # Self, idle 10 min
                ]
                
                worker._cleanup_orphan_consumers()
                
                # Verify no consumer deleted (self should be skipped)
                mock_redis.xgroup_delconsumer.assert_not_called()

    @patch('workers.llm.worker.settings')
    def test_cleanup_does_not_delete_active_consumers(self, mock_settings):
        """Test that _cleanup_orphan_consumers does not delete active consumers."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000  # 5 minutes
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        # Return only active consumers (idle < threshold)
        mock_redis.xinfo_consumers.return_value = [
            {"name": "llm-worker-1", "idle": 1000},   # 1 second idle
            {"name": "llm-worker-2", "idle": 60000},  # 1 minute idle
        ]
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                worker.consumer_name = "llm-worker-current"
                
                worker._cleanup_orphan_consumers()
                
                # Verify no consumer deleted
                mock_redis.xgroup_delconsumer.assert_not_called()


class TestDeliveryCountTracking:
    """Tests for delivery count tracking."""

    @patch('workers.llm.worker.settings')
    def test_get_delivery_count_returns_count_from_xpending(self, mock_settings):
        """Test that _get_delivery_count returns correct count from XPENDING."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        mock_redis.xpending_range.return_value = [
            {"message_id": "msg-123", "times_delivered": 3}
        ]
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                
                count = worker._get_delivery_count("msg-123")
                
                assert count == 3

    @patch('workers.llm.worker.settings')
    def test_get_delivery_count_returns_default_when_not_found(self, mock_settings):
        """Test that _get_delivery_count returns 1 when message not in pending."""
        mock_settings.JOB_TIMEOUT_SECONDS = 300
        mock_settings.REDIS_HOST = "localhost"
        mock_settings.REDIS_PORT = 6379
        mock_settings.MAX_RETRIES = 3
        mock_settings.DLQ_STREAM_NAME = "invoice:llm_dlq"
        mock_settings.PENDING_IDLE_TIME_MS = 60000
        mock_settings.PENDING_CHECK_INTERVAL = 10
        mock_settings.ORPHAN_CONSUMER_IDLE_MS = 300000
        mock_settings.ORPHAN_CLEANUP_INTERVAL_SECONDS = 60
        
        mock_redis = Mock()
        mock_redis.xpending_range.return_value = []
        
        with patch('workers.llm.worker.redis.Redis', return_value=mock_redis):
            with patch('workers.llm.worker.LocalSLMClient'):
                from workers.llm.worker import LLMWorker
                worker = LLMWorker()
                
                count = worker._get_delivery_count("msg-123")
                
                assert count == 1
