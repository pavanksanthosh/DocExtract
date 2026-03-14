-- Full database schema for DocExtract
-- This runs automatically on first postgres container startup.
-- Also re-applied by setup.sh for existing databases (all statements are idempotent).
-- IMPORTANT: Keep this in sync with shared/database/alembic/versions/001_full_schema.py

-- Create users table
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL DEFAULT 'user',
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_users_email ON users(email);

-- Create api_tokens table
CREATE TABLE IF NOT EXISTS api_tokens (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    scopes TEXT[],
    expires_at TIMESTAMP,
    last_used_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_api_tokens_user_id ON api_tokens(user_id);
CREATE INDEX IF NOT EXISTS ix_api_tokens_token_hash ON api_tokens(token_hash);

-- Create batches table
CREATE TABLE IF NOT EXISTS batches (
    id SERIAL PRIMARY KEY,
    batch_id VARCHAR(255) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    total_files INTEGER NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(50) NOT NULL DEFAULT 'processing',
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_batches_batch_id ON batches(batch_id);
CREATE INDEX IF NOT EXISTS ix_batches_user_id ON batches(user_id);

-- Create jobs table
CREATE TABLE IF NOT EXISTS jobs (
    id SERIAL PRIMARY KEY,
    job_id VARCHAR(255) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    batch_id INTEGER REFERENCES batches(id) ON DELETE SET NULL,
    filename VARCHAR(255) NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    s3_key VARCHAR(500) NOT NULL,
    error_message TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMP,
    quality_metrics JSONB,
    quality_issues JSONB,
    quality_passed BOOLEAN,
    short_circuited BOOLEAN DEFAULT false
);
CREATE INDEX IF NOT EXISTS ix_jobs_job_id ON jobs(job_id);
CREATE INDEX IF NOT EXISTS ix_jobs_user_id ON jobs(user_id);
CREATE INDEX IF NOT EXISTS ix_jobs_batch_id ON jobs(batch_id);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS ix_jobs_quality_passed ON jobs(quality_passed) WHERE quality_passed = false;

-- Create invoice_results table
CREATE TABLE IF NOT EXISTS invoice_results (
    id SERIAL PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    invoice_number VARCHAR(255),
    date DATE,
    vendor VARCHAR(255),
    total NUMERIC(10, 2),
    currency VARCHAR(10),
    confidence NUMERIC(3, 2),
    raw_json JSON,
    validation_errors JSON,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_invoice_results_job_id ON invoice_results(job_id);

-- Create invoice_line_items table
CREATE TABLE IF NOT EXISTS invoice_line_items (
    id SERIAL PRIMARY KEY,
    invoice_result_id INTEGER NOT NULL REFERENCES invoice_results(id) ON DELETE CASCADE,
    description TEXT,
    quantity NUMERIC(10, 2),
    unit_price NUMERIC(10, 2),
    total NUMERIC(10, 2),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_invoice_line_items_invoice_result_id ON invoice_line_items(invoice_result_id);

-- Create system_config table
CREATE TABLE IF NOT EXISTS system_config (
    id SERIAL PRIMARY KEY,
    key VARCHAR(255) NOT NULL UNIQUE,
    value_encrypted TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_system_config_key ON system_config(key);

-- Create audit_logs table
CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(255) NOT NULL,
    resource_type VARCHAR(100),
    resource_id VARCHAR(255),
    details JSON,
    ip_address VARCHAR(45),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs(user_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs(created_at);

-- Create ocr_debug_data table
CREATE TABLE IF NOT EXISTS ocr_debug_data (
    id SERIAL PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    raw_ocr_result JSON,
    text_blocks JSON,
    layout_result JSON,
    anchor_results JSON,
    table_results JSON,
    preprocessing_metadata JSON,
    image_quality_metrics JSON,
    structure_quality_score JSON,
    validation_results JSON,
    structured_text TEXT,
    llm_prompt TEXT,
    llm_raw_response TEXT,
    llm_parsed_result JSON,
    llm_merged_result JSON,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ocr_debug_data_job_id ON ocr_debug_data(job_id);
CREATE INDEX IF NOT EXISTS ix_ocr_debug_data_created_at ON ocr_debug_data(created_at);

-- Upgrade path: add columns that may be missing on existing databases.
-- CREATE TABLE IF NOT EXISTS won't add new columns to an already-existing table,
-- so these ALTER statements cover the case where setup.sh re-runs init.sql.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS quality_metrics JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS quality_issues JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS quality_passed BOOLEAN;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS short_circuited BOOLEAN DEFAULT false;
ALTER TABLE invoice_results ADD COLUMN IF NOT EXISTS validation_errors JSON;

-- Seed Alembic version to mark all migrations as applied
CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
INSERT INTO alembic_version (version_num) VALUES ('001') ON CONFLICT DO NOTHING;
