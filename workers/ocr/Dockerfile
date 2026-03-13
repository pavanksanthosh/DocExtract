# Multi-stage build for OCR worker
FROM python:3.11-slim AS builder

WORKDIR /app

# Install system dependencies for PaddleOCR and PyMuPDF build
RUN apt-get update && apt-get install -y \
    build-essential \
    make \
    swig \
    libgomp1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgl1 \
    libmupdf-dev \
    mupdf \
    mupdf-tools \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Final stage
FROM python:3.11-slim

WORKDIR /app

# Install runtime dependencies
RUN apt-get update && apt-get install -y \
    libgomp1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user first
RUN useradd -m -u 1000 appuser

# Copy dependencies from builder to appuser's home
COPY --from=builder /root/.local /home/appuser/.local

# Create PaddleOCR cache directory with proper permissions
RUN mkdir -p /home/appuser/.paddleocr && chown -R appuser:appuser /home/appuser/.paddleocr

# Copy application code
COPY --chown=appuser:appuser . .

# Make sure scripts in .local are usable
ENV PATH=/home/appuser/.local/bin:$PATH

# Switch to non-root user
USER appuser

# Run worker
CMD ["python", "worker.py"]
