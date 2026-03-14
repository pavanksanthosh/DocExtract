"""Database models for all tables."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Numeric, Date, ARRAY, Boolean, JSON
from sqlalchemy.orm import relationship

from shared.database.connection import Base


class User(Base):
    """User model."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default="user")  # 'user' or 'admin'
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    api_tokens = relationship("APIToken", back_populates="user", cascade="all, delete-orphan")
    jobs = relationship("Job", back_populates="user", cascade="all, delete-orphan")
    batches = relationship("Batch", back_populates="user", cascade="all, delete-orphan")


class APIToken(Base):
    """API token (PAT) model."""
    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(255), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    scopes = Column(ARRAY(Text), default=[])
    expires_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="api_tokens")


class Batch(Base):
    """Batch model for bulk uploads."""
    __tablename__ = "batches"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(String(255), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    total_files = Column(Integer, nullable=False)
    completed = Column(Integer, nullable=False, default=0)
    failed = Column(Integer, nullable=False, default=0)
    status = Column(String(50), nullable=False, default="processing")  # processing, completed, partial
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="batches")
    jobs = relationship("Job", back_populates="batch")


class Job(Base):
    """Job model for invoice processing."""
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String(255), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("batches.id", ondelete="SET NULL"), nullable=True, index=True)
    filename = Column(String(255), nullable=False)
    status = Column(String(50), nullable=False, default="pending", index=True)
    # Status: pending, processing, quality_failed, ocr_complete, llm_complete, completed, failed
    s3_key = Column(String(500), nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    # Quality assessment fields
    quality_metrics = Column(JSON, nullable=True)  # Dict of metric name -> value
    quality_issues = Column(JSON, nullable=True)  # List of quality issue dicts
    quality_passed = Column(Boolean, nullable=True)  # True if quality checks passed
    short_circuited = Column(Boolean, nullable=True, default=False)  # True if pipeline short-circuited

    # Relationships
    user = relationship("User", back_populates="jobs")
    batch = relationship("Batch", back_populates="jobs")
    result = relationship("InvoiceResult", back_populates="job", uselist=False, cascade="all, delete-orphan")
    debug_data = relationship("OCRDebugData", back_populates="job", uselist=False, cascade="all, delete-orphan")


class InvoiceResult(Base):
    """Invoice extraction result model."""
    __tablename__ = "invoice_results"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_number = Column(String(255), nullable=True)
    date = Column(Date, nullable=True)
    vendor = Column(String(255), nullable=True)
    total = Column(Numeric(10, 2), nullable=True)
    currency = Column(String(10), nullable=True)
    confidence = Column(Numeric(3, 2), nullable=True)  # 0.00 to 1.00
    raw_json = Column(JSON, nullable=True)  # Full LLM response
    validation_errors = Column(JSON, nullable=True)  # List of validation errors if failed
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Relationships
    job = relationship("Job", back_populates="result")
    line_items = relationship("InvoiceLineItem", back_populates="invoice_result", cascade="all, delete-orphan")


class InvoiceLineItem(Base):
    """Invoice line item model."""
    __tablename__ = "invoice_line_items"

    id = Column(Integer, primary_key=True, index=True)
    invoice_result_id = Column(Integer, ForeignKey("invoice_results.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(Text, nullable=True)
    quantity = Column(Numeric(10, 2), nullable=True)
    unit_price = Column(Numeric(10, 2), nullable=True)
    total = Column(Numeric(10, 2), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Relationships
    invoice_result = relationship("InvoiceResult", back_populates="line_items")


class SystemConfig(Base):
    """System configuration model."""
    __tablename__ = "system_config"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(255), unique=True, nullable=False, index=True)
    value_encrypted = Column(Text, nullable=False)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class AuditLog(Base):
    """Audit log model."""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(255), nullable=False, index=True)  # e.g., 'login', 'upload_invoice', 'update_config'
    resource_type = Column(String(100), nullable=True)  # e.g., 'invoice', 'config', 'user'
    resource_id = Column(String(255), nullable=True)
    details = Column(JSON, nullable=True)
    ip_address = Column(String(45), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class OCRDebugData(Base):
    """OCR pipeline debug data for each job."""
    __tablename__ = "ocr_debug_data"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)

    # OCR stage outputs
    raw_ocr_result = Column(JSON, nullable=True)  # Direct PaddleOCR output
    text_blocks = Column(JSON, nullable=True)  # Converted TextBlock list
    layout_result = Column(JSON, nullable=True)  # PPStructure layout analysis
    anchor_results = Column(JSON, nullable=True)  # Anchor extraction results
    table_results = Column(JSON, nullable=True)  # Parsed table structures
    preprocessing_metadata = Column(JSON, nullable=True)  # Applied preprocessing ops
    image_quality_metrics = Column(JSON, nullable=True)  # Quality assessment results
    structure_quality_score = Column(JSON, nullable=True)  # Structure scoring results
    validation_results = Column(JSON, nullable=True)  # Validation check results
    structured_text = Column(Text, nullable=True)  # Final structured text for LLM

    # LLM stage outputs
    llm_prompt = Column(Text, nullable=True)  # Full prompt sent to LLM
    llm_raw_response = Column(Text, nullable=True)  # Raw LLM response text
    llm_parsed_result = Column(JSON, nullable=True)  # Parsed JSON extraction
    llm_merged_result = Column(JSON, nullable=True)  # After merging with anchors

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)

    # Relationship
    job = relationship("Job", back_populates="debug_data")
