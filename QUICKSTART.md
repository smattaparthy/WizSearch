# WizSearch - Quick Start Guide

Get WizSearch up and running in under 5 minutes!

## Prerequisites

- **Docker Desktop** or **Docker Engine** with Docker Compose
- **Azure AI Foundry** account with:
  - OpenAI endpoint URL
  - API key
  - Three deployed models: `gpt-5-mini`, `gpt-5`, `gpt-4o-transcribe-diarize`

## Step-by-Step Setup

### 1. Configure Environment

```bash
# Copy the example environment file
cp .env.example .env

# Edit with your favorite editor
nano .env  # or vim, code, etc.
```

Update these critical values:

```env
AZURE_OPENAI_ENDPOINT=https://your-instance.openai.azure.com/
AZURE_OPENAI_API_KEY=your-actual-api-key-here
```

The other Azure settings can stay as-is if your deployment names match:
- `gpt-5-mini` (chat)
- `gpt-5` (reasoning)
- `gpt-4o-transcribe-diarize` (audio)

### 2. Start Services

```bash
docker compose up -d
```

This command will:
- Pull required Docker images (PostgreSQL, Qdrant)
- Build custom images (backend, frontend, embeddings)
- Start all 6 services
- Create necessary networks and volumes

**First run takes 5-10 minutes** due to:
- Downloading sentence-transformers model (~120MB)
- Building Docker images

### 3. Verify Services

```bash
# Check all services are running
docker compose ps

# Watch backend logs until ready
docker compose logs -f api

# Look for: "Application startup complete" message
# Press Ctrl+C to exit logs
```

### 4. Access WizSearch

Open your browser to: **http://localhost:3000**

You'll be automatically logged in as a demo user!

## First Steps

### Create Your First Project

1. Click **"+ New"** in the left sidebar
2. Name it (e.g., "Documentation Project")
3. Press Enter

### Upload a Document

1. Click the **file input** in the Resources panel
2. Select a PDF, DOCX, or Markdown file
3. Wait for the spinner to turn to ✓ (usually < 30 seconds)

### Chat with Your Document

1. Type a question in the chat box
2. (Optional) Enable **"Use reasoning"** for complex queries
3. Press **Enter** or click **Send**

The AI will answer using context from your uploaded document!

## Optional: Seed Demo Data

```bash
python3 scripts/seed.py
```

This creates a sample project with a session to help you explore features.

## Troubleshooting

### Services Won't Start

```bash
# Check what failed
docker compose logs

# Common fix: restart everything
docker compose down
docker compose up -d
```

### Embeddings Taking Forever

The first startup downloads the `all-MiniLM-L6-v2` model (~120MB). Subsequent starts are instant.

```bash
# Watch embeddings service
docker compose logs -f embeddings
```

### Chat Not Working

1. **Check Azure credentials** in `.env`
2. **Verify deployment names** match your Azure setup
3. **Test API**: `curl http://localhost:8000/health`

### File Upload Stuck

```bash
# Restart the worker
docker compose restart worker

# Check worker logs
docker compose logs worker
```

## What's Running?

| Service | Port | Purpose |
|---------|------|---------|
| Frontend | 3000 | React UI |
| API | 8000 | FastAPI backend |
| PostgreSQL | 5432 | Database |
| Qdrant | 6333 | Vector DB |
| Embeddings | 8001 | Local embeddings |
| Worker | - | Background jobs |

## Next Steps

- **Explore Projects**: Create different projects for different contexts
- **Try Tags**: Tag files and filter by tags in chat
- **Use Reasoning**: Enable for complex analysis
- **Upload Audio**: Try audio transcription
- **Export Projects**: Backup or share your work

## Need Help?

- Check the full **README.md** for detailed documentation
- View **API docs**: http://localhost:8000/docs
- Check **logs**: `docker compose logs [service-name]`

## Stopping WizSearch

```bash
# Stop all services
docker compose down

# Stop and remove all data (⚠️ destructive)
docker compose down -v
```

---

**Happy searching! 🔍**
