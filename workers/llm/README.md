# LLM Worker

The LLM Worker extracts structured invoice data from OCR text using language models.

## Model Selection

The worker supports two modes:

### 1. Local SLM (Default)
- **Model**: Qwen2.5-3B Instruct
- **Source**: Hugging Face (Qwen/Qwen2.5-3B-Instruct)
- **Runs**: Locally on CPU/GPU
- **No API key required**
- **Used when**: No cloud LLM API key is configured in the database

### 2. Cloud LLM (Optional)
- **Models**: OpenAI (GPT-3.5, GPT-4), Anthropic, etc.
- **Runs**: Via cloud API
- **Requires**: API key configured via admin UI
- **Used when**: LLM API key is configured in system_config table

## Configuration

### Environment Variables

```bash
# Database (required)
DATABASE_URL=postgresql://user:pass@postgres:5432/invoicedb

# Redis (required)
REDIS_HOST=redis
REDIS_PORT=6379

# Local SLM Settings (default)
SLM_MODEL=Qwen/Qwen2.5-3B-Instruct
SLM_TEMPERATURE=0.1
SLM_MAX_TOKENS=2000
USE_QUANTIZATION=false  # Set to true for 4-bit quantization (GPU only)

# Cloud LLM Settings (optional - only used if API key configured in DB)
LLM_MODEL=gpt-3.5-turbo
LLM_TEMPERATURE=0.1
LLM_MAX_TOKENS=2000
```

### Database Configuration

Cloud LLM API keys are stored in the `system_config` table:

```sql
-- Check if cloud LLM is configured
SELECT * FROM system_config WHERE key = 'llm_api_key';

-- If no row exists or value is NULL, local SLM is used
```

## How It Works

1. Worker starts and loads Qwen2.5-3B model into memory
2. For each invoice:
   - Check database for cloud LLM API key (cached for 60 seconds)
   - If API key exists: use cloud LLM
   - If no API key: use local SLM (default)
3. Extract structured data and push to validation service

## Performance

### Local SLM
- **CPU**: ~5-10 seconds per invoice
- **GPU**: ~1-2 seconds per invoice
- **Memory**: ~6GB RAM (4GB with quantization)

### Cloud LLM
- **Latency**: ~2-5 seconds per invoice (network dependent)
- **Memory**: Minimal (~500MB)

## Switching Between Models

### To use Local SLM (default):
- No action needed
- Or delete cloud LLM API key from admin UI

### To use Cloud LLM:
1. Log in as admin
2. Navigate to `/admin/config`
3. Add LLM API key
4. Workers will switch within 60 seconds

## Model Loading

The local SLM model is loaded once at worker startup and cached in memory. First startup may take 1-2 minutes to download the model from Hugging Face (~6GB).

To pre-download the model during Docker build, uncomment the model download line in the Dockerfile.

## Quantization

For faster inference on GPU with lower memory usage, enable 4-bit quantization:

```bash
USE_QUANTIZATION=true
```

This reduces memory usage from ~6GB to ~4GB with minimal accuracy loss.

## Troubleshooting

### Model download fails
- Check internet connection
- Verify Hugging Face is accessible
- Check disk space (need ~10GB free)

### Out of memory
- Enable quantization: `USE_QUANTIZATION=true`
- Reduce max tokens: `SLM_MAX_TOKENS=1000`
- Use cloud LLM instead

### Slow inference
- Use GPU if available
- Enable quantization
- Consider using cloud LLM for higher throughput
