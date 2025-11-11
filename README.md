# WizSearch

A locally hosted, multi-project AI workspace that mimics Enterprise Projects but runs its own storage, RAG, tagging, and export pipeline locally, while sourcing all LLM capabilities (chat, reasoning, audio-to-text) from **Azure AI Foundry**.

## Features

- **Multi-Project Workspace**: Create and manage multiple projects with isolated contexts
- **Local RAG**: Tag-aware retrieval-augmented generation with Qdrant vector database
- **Azure AI Integration**: Leverage Azure OpenAI for chat, reasoning, and audio transcription
- **File Upload & Ingestion**: Support for PDF, DOCX, Markdown, and text files
- **Audio Transcription**: Long-form audio processing (15s - 60 minutes)
- **Tag-Based Filtering**: Organize and filter documents by tags
- **Project Export/Import**: Portable project archives for sharing and backup
- **Admin Dashboard**: Monitor usage, jobs, and system health

## Architecture

### Components

- **FastAPI Backend**: REST API with SQLAlchemy ORM
- **PostgreSQL**: Relational database for metadata
- **Qdrant**: Vector database for embeddings
- **Local Embeddings**: sentence-transformers (all-MiniLM-L6-v2, 384 dimensions)
- **Background Worker**: Async job processing for file ingestion and audio transcription
- **React Frontend**: Modern UI with TailwindCSS
- **Azure AI Foundry**: LLM services (gpt-5-mini, gpt-5, gpt-4o-transcribe-diarize)

### Data Flow

1. User uploads document → stored locally
2. Worker extracts text → chunks → embeds locally
3. Embeddings stored in Qdrant with project/tag metadata
4. User sends chat message → RAG retrieves relevant chunks
5. Context + history + instructions sent to Azure OpenAI
6. Response stored and displayed

## Prerequisites

- Docker & Docker Compose
- Azure AI Foundry account with:
  - OpenAI endpoint
  - API key
  - Deployments: `gpt-5-mini`, `gpt-5`, `gpt-4o-transcribe-diarize`

## Quick Start

### 1. Clone and Configure

```bash
git clone <repository-url>
cd WizSearch

# Copy environment template
cp .env.example .env

# Edit .env with your Azure credentials
nano .env
```

### 2. Configure Azure Credentials

Edit `.env` and set:

```env
AZURE_OPENAI_ENDPOINT=https://your-instance.openai.azure.com/
AZURE_OPENAI_API_KEY=your-api-key-here
AZURE_OPENAI_API_VERSION=2025-02-01-preview
AZURE_DEPLOYMENT_CHAT=gpt-5-mini
AZURE_DEPLOYMENT_REASONING=gpt-5
AZURE_DEPLOYMENT_AUDIO=gpt-4o-transcribe-diarize
```

### 3. Start All Services

```bash
docker compose up -d
```

This will start:
- PostgreSQL (port 5432)
- Qdrant (port 6333)
- Embeddings service (port 8001)
- FastAPI backend (port 8000)
- Background worker
- React frontend (port 3000)

### 4. Wait for Services to Initialize

```bash
# Check service health
docker compose logs -f api

# Wait for "Application startup complete"
```

### 5. Seed Demo Data (Optional)

```bash
python3 scripts/seed.py
```

### 6. Access WizSearch

Open your browser to **http://localhost:3000**

## Usage

### Creating a Project

1. Click **"+ New"** in the Projects sidebar
2. Enter a project name
3. (Optional) Set project instructions and default tags

### Uploading Files

1. Select a project
2. Use the **"Upload"** button in the Resources panel
3. Wait for ingestion to complete (status updates automatically)

### Tagging Files

1. Click **"tags"** next to any file
2. Enter comma-separated tags
3. Tags become available for filtering in chat

### Chatting with Documents

1. Select a project with uploaded files
2. (Optional) Select tags to filter context
3. (Optional) Enable "Use reasoning" for complex queries
4. Type your message and press Enter

### Using Audio

Upload audio files (.mp3, .wav, etc.):
- Audio will be transcribed via Azure
- Transcript ingested as a document
- Can be searched and used in RAG

### Exporting Projects

1. Select a project
2. Click "Export" (when implemented in UI)
3. Download ZIP archive with all data

### Importing Projects

1. Click "Import" (when implemented in UI)
2. Upload a project ZIP
3. Project recreated with all sessions and metadata

## Development

### Running Locally (without Docker)

#### Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Set up environment
cp ../.env.example .env
# Edit .env with your configuration

# Run migrations
alembic upgrade head

# Start API
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# In another terminal, start worker
python -m worker.worker
```

#### Frontend

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

### Database Migrations

```bash
cd backend

# Create a new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

## API Endpoints

### Authentication
- `POST /auth/temp` - Create temporary user

### Projects
- `POST /projects` - Create project
- `GET /projects` - List projects
- `GET /projects/{id}` - Get project
- `PATCH /projects/{id}` - Update project
- `DELETE /projects/{id}` - Delete project
- `GET /projects/{id}/stats` - Get project statistics
- `POST /projects/{id}/members` - Add member
- `GET /projects/{id}/export` - Export project
- `POST /projects/import` - Import project

### Sessions
- `POST /sessions` - Create session
- `GET /sessions/{id}` - Get session with messages
- `GET /projects/{id}/sessions` - List project sessions

### Chat
- `POST /chat` - Send message and get response

### Files
- `POST /projects/{id}/files` - Upload file
- `GET /projects/{id}/files` - List files
- `PATCH /files/{id}` - Update file metadata
- `GET /files/{id}/download` - Download file
- `GET /files/{id}/meta` - Get file metadata

### Audio
- `POST /projects/{id}/audio` - Upload audio for transcription

### Admin
- `GET /admin/config` - Get system configuration
- `GET /admin/ingestions` - List ingestion jobs
- `GET /admin/usage` - Get Azure usage statistics
- `POST /admin/reindex-project/{id}` - Reindex project files

### Health
- `GET /health` - Basic health check
- `GET /health/deps` - Check dependencies

## Configuration

### Environment Variables

See `.env.example` for all available configuration options.

### Project Templates

Available templates (via `GET /project-templates`):
- **Research space**: Optimized for research and summarization
- **Engineering / Architecture**: For software documentation
- **Operations / SOPs**: For internal procedures

## Troubleshooting

### Services won't start

```bash
# Check logs
docker compose logs

# Restart services
docker compose down
docker compose up -d
```

### Database connection errors

```bash
# Verify PostgreSQL is running
docker compose ps db

# Check database logs
docker compose logs db
```

### Embeddings service issues

```bash
# Check if model downloaded successfully
docker compose logs embeddings

# May take a few minutes on first run to download model
```

### Files stuck in "processing"

```bash
# Check worker logs
docker compose logs worker

# Restart worker
docker compose restart worker
```

### Azure API errors

- Verify credentials in `.env`
- Check deployment names match your Azure setup
- Ensure API key has proper permissions

## Security Notes

- **MVP Authentication**: Uses simple token-based auth (not for production)
- **Azure API Key**: Never expose to frontend; kept in backend only
- **CORS**: Configure properly for production deployment
- **Rate Limiting**: Basic rate limiting implemented (30 requests/minute)

## Production Deployment

1. **Use real authentication**: Replace temp user system with OAuth/JWT
2. **Secure secrets**: Use environment-specific secrets management
3. **CORS configuration**: Restrict allowed origins
4. **HTTPS**: Deploy behind reverse proxy with SSL
5. **Database backups**: Set up automated pg_dump schedule
6. **Monitoring**: Add logging aggregation and metrics
7. **Resource limits**: Configure Docker resource constraints

## License

Copyright © 2025. All rights reserved.

## Support

For issues and questions, please contact the development team.
