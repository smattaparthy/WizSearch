# WizSearch – Product Requirements Document

## 1. Summary

**WizSearch** is a locally hosted AI workspace that mimics (and extends) the “Projects” feature from ChatGPT/Claude. Users can:

* create projects,
* set global and project-specific instructions,
* upload text and long audio,
* tag and color-code documents,
* chat with project-scoped RAG,
* and export/import projects.

All **LLM-related capabilities** (chat, reasoning, audio-to-text, optional TTS) are sourced from **Azure AI Foundry** using a single org-level key and fixed deployments:

* Endpoint: `https://spaarna-ai.openai.azure.com/`
* Region: East US
* Deployments (admin-only, backend-only):

  * `gpt-5-mini` → default chat
  * `gpt-5` → reasoning / heavy
  * `gpt-4o-transcribe-diarize` → audio → text

All **documents, embeddings, vector data, and chat history** are stored locally in containers (Postgres + Qdrant + disk). Embeddings are generated locally (not sent to Azure).

Application name: **WizSearch**.

---

## 2. Goals

1. Give users a Claude/ChatGPT-style “project space” but fully under their control.
2. Separate **global instructions** (per user) from **project instructions** (per project) and always inject both into prompts.
3. Provide tag-aware RAG, so a user can say “use docs tagged `architecture`” and retrieval will actually filter.
4. Support long audio (15 seconds → 60 minutes) and ingest transcripts as documents.
5. Keep LLM calls in Azure, keep data local.
6. Make projects portable via export/import.
7. Provide admin visibility (deployments, jobs, usage).
8. Make the whole thing runnable with `docker compose up`.

---

## 3. Scope (MVP + now)

### In scope

* Temp users (MVP auth)
* Projects CRUD
* Project templates (Research / Engineering / Ops)
* Global and project instructions
* Multiple chat sessions per project
* File upload (PDF, DOCX, MD, TXT)
* Audio upload (15s–60m) → Azure transcription → ingest
* Local text extraction, chunking, local embeddings
* Qdrant vector store with project + tag filters
* Chat with Azure LLM (default + reasoning)
* Tag- and color-coded files
* Project export (ZIP)
* Project import (ZIP)
* Admin endpoints (config, ingestion jobs, usage)
* Health endpoints
* Rate limiting on chat
* UI in React with Claude-like 3-panel layout

### Out of scope (for now)

* SSO/OAuth
* Tool calling / agent actions
* Full RBAC with roles per resource
* Billing/metering UI
* Non-Azure LLMs (we pinned to Azure)

---

## 4. Architecture

### 4.1 Components

**Local containers:**

* `wizsearch-api` – FastAPI backend
* `wizsearch-worker` – background jobs (ingestion, long audio)
* `postgres` – relational DB (users, projects, sessions, messages, files, jobs, usage)
* `qdrant` – vector store
* `embeddings` – local embedding service (sentence-transformers)
* `wizsearch-frontend` – React UI
* (optional) `nginx` – reverse proxy

**Cloud:**

* Azure AI Foundry / Azure OpenAI – text (chat, reasoning), audio-to-text, (optional) TTS

### 4.2 Data flow (chat)

1. User sends message to `/chat`
2. Backend loads:

   * user.global_instructions
   * project.project_instructions
   * project defaults (tags, reasoning, rag_top_k)
   * session history
3. Backend runs local RAG:

   * Qdrant search filtered by `project_id` and (optional) tags
4. Backend builds prompt with:

   * system “You are WizSearch…”
   * global instructions
   * project instructions
   * retrieved docs (trimmed)
   * chat history
   * user message
5. Backend calls Azure:

   * `gpt-5-mini` (default)
   * or `gpt-5` if `use_reasoning=true` or project default
6. Response is saved as assistant message
7. A run-log is saved with which chunks/files were used

### 4.3 Data flow (ingestion)

1. User uploads file → backend saves to `/data/uploads`
2. DB row in `files` with `status=processing`
3. Job gets created `ingest_file`
4. Worker picks job:

   * extract text
   * chunk
   * call local embedding service
   * upsert to Qdrant with payload `{project_id, file_id, tags, text, source_name}`
5. DB file status → `ingested`

### 4.4 Data flow (audio)

1. User uploads audio → save → create `transcribe_audio` job
2. Worker:

   * splits audio (ffmpeg) into ~5–10 min chunks
   * sends each chunk to Azure `gpt-4o-transcribe-diarize`
   * concatenates text
   * creates synthetic file row (`source=audio_transcript`)
   * ingests transcript as normal text

---

## 5. Functional Requirements

### 5.1 Authentication & Users

* **FR-01**: System must support creating a temporary user (`POST /auth/temp {username}`) returning `{token, user_id, username}`.
* **FR-02**: All API calls must accept `Authorization: Bearer <token>`.
* **FR-03**: User model must store `global_instructions`.
* **FR-04**: User may have `is_admin` flag.

### 5.2 Projects

* **FR-05**: Users can create, list, update, delete projects.
* **FR-06**: Project stores:

  * `name`
  * `project_instructions`
  * `default_tags` (JSON array)
  * `default_use_reasoning` (bool)
  * `rag_top_k` (int)
  * `user_id` (owner)
* **FR-07**: Users can pick from predefined project templates via `/project-templates`.

### 5.3 Project Sharing

* **FR-08**: A project owner can add another existing user as member (`POST /projects/{id}/members`).
* **FR-09**: Non-owners can only read/chat if they’re members.
* **FR-10**: Ownership checks must be enforced for updates/exports.

### 5.4 Sessions & Messages

* **FR-11**: A project can have multiple chat sessions:

  * `POST /sessions {project_id}`
  * `GET /projects/{id}/sessions`
* **FR-12**: Messages belong to a session; order preserved.
* **FR-13**: Chat must persist both user and assistant messages.

### 5.5 Files & Tags

* **FR-14**: `POST /projects/{id}/files` must accept uploads.
* **FR-15**: Each file must store:

  * `filename`
  * `storage_path`
  * `mime_type`
  * `tags` (array)
  * `color` (hex)
  * `status` (`processing|ingested|failed`)
  * `source` (`upload|audio_transcript`)
* **FR-16**: `PATCH /files/{id}` must let users update tags and color.
* **FR-17**: Users must be able to download original with `GET /files/{id}/download`.

### 5.6 Audio

* **FR-18**: `POST /projects/{id}/audio` must accept long audio (up to 60 minutes).
* **FR-19**: Audio is processed asynchronously (job queue).
* **FR-20**: Transcription must use Azure deployment `gpt-4o-transcribe-diarize`.
* **FR-21**: Resulting transcript must be ingested like a normal document.

### 5.7 RAG

* **FR-22**: Retrieval must filter by `project_id`.
* **FR-23**: Retrieval must support tag filtering when user passes tags or project has `default_tags`.
* **FR-24**: Retrieval must respect `rag_top_k`.
* **FR-25**: Retrieved text must be truncated to a safe max before being sent to Azure.

### 5.8 Chat (Azure)

* **FR-26**: All chat must call Azure AI Foundry at `https://spaarna-ai.openai.azure.com/…`.
* **FR-27**: Default model is `gpt-5-mini`.
* **FR-28**: If request has `use_reasoning=true` (or project default), use `gpt-5`.
* **FR-29**: Deployment names and API key must not be sent to frontend.
* **FR-30**: On Azure failure, system may attempt a fallback to default chat model.

### 5.9 Export / Import

* **FR-31**: `GET /projects/{id}/export` must produce ZIP including:

  * `project.json`
  * `sessions/*.json`
  * `files.json`
  * optionally original files
* **FR-32**: `POST /projects/import` must accept ZIP and recreate project, sessions, messages, and re-ingest any included files.

### 5.10 Admin & Health

* **FR-33**: `/admin/config` must return current Azure endpoint + deployment names (no keys).
* **FR-34**: `/admin/ingestions` must show job queue.
* **FR-35**: `/admin/usage` (or similar) must show Azure call logs per user/project.
* **FR-36**: `/health` and `/health/deps` must show if DB, Qdrant, embeddings are reachable.

### 5.11 Rate Limiting

* **FR-37**: `/chat` must enforce a per-token rate limit to protect the org-level Azure key.
* **FR-38**: On limit exceeded, return 429.

---

## 6. Non-Functional Requirements

* **NFR-01 Security**: Azure key in env only; never exposed to client.
* **NFR-02 Privacy**: Only prompt + retrieved context + audio go to Azure; documents stay local.
* **NFR-03 Performance**: Typical chat roundtrip < 7s (LLM-bound).
* **NFR-04 Availability**: If RAG is down (Qdrant/embeddings), chat should still work but warn user.
* **NFR-05 Observability**: Log per request, store chat runs with used chunks, store Azure duration.
* **NFR-06 Portability**: App must run via `docker compose up` on a single machine.
* **NFR-07 Extensibility**: Adding a new Azure deployment should be admin-only and not require frontend changes.

---

## 7. UI / UX Requirements

**Overall layout:**

* Left rail: projects list
* Middle (resource panel): files, tags, upload, statuses
* Right (chat): session tabs, messages, input, tag selector, reasoning toggle

**Key behaviors:**

* Show file status (`processing`, `ingested`, `failed`)
* Show tags as chips
* Show color dots next to files
* Chat input has:

  * tag selector (from project files)
  * toggle “Use reasoning”
* Project header has:

  * edit project instructions
  * export
  * (admin) share
  * (admin) import

**Admin view:**

* show current deployments
* show ingestion jobs
* show Azure usage (calls per user/project)

**Health banner:**

* if `/health/deps` is degraded → show warning in UI

---

## 8. Data Model (Postgres)

**users**

* id (uuid, pk)
* username (text)
* token (text, unique) – for MVP auth
* global_instructions (text)
* is_admin (bool, default false)
* created_at

**projects**

* id
* user_id (owner)
* name
* project_instructions
* default_tags (jsonb)
* default_use_reasoning (bool)
* rag_top_k (int)
* created_at

**project_members**

* project_id
* user_id
* role (`viewer|editor`)
* pk (project_id, user_id)

**sessions**

* id
* project_id
* title
* created_at

**messages**

* id
* session_id
* role
* content
* created_at

**files**

* id
* project_id
* filename
* storage_path
* mime_type
* tags (jsonb)
* color
* status
* source (`upload|audio_transcript`)
* created_at

**jobs**

* id
* type (`ingest_file|transcribe_audio`)
* payload (jsonb)
* status (`pending|running|done|failed`)
* attempts (int)
* last_error (text)
* created_at

**chat_runs**

* id
* session_id
* user_message
* assistant_message
* used_chunks (jsonb: text + file_id)
* azure_duration_ms
* created_at

**azure_calls**

* id
* user_id
* project_id
* model
* duration_ms
* input_chars
* output_chars
* created_at

Vector data lives in Qdrant with payloads: `project_id`, `file_id`, `tags`, `text`, `source_name`, `created_at`.

---

## 9. APIs (summary)

* `POST /auth/temp`
* `GET /project-templates`

**Projects**

* `POST /projects`
* `GET /projects`
* `GET /projects/{id}`
* `PATCH /projects/{id}`
* `POST /projects/{id}/members`
* `GET /projects/{id}/stats`
* `GET /projects/{id}/export`
* `POST /projects/import`

**Sessions**

* `POST /sessions`
* `GET /projects/{id}/sessions`
* `GET /sessions/{id}`

**Chat**

* `POST /chat`

**Files**

* `POST /projects/{id}/files`
* `GET /projects/{id}/files`
* `PATCH /files/{id}`
* `GET /files/{id}/download`
* (optional) `GET /files/{id}/meta`

**Audio**

* `POST /projects/{id}/audio`

**Admin**

* `GET /admin/config`
* `GET /admin/ingestions`
* `GET /admin/usage` (shape to be finalized)
* `POST /admin/reindex-project/{id}`

**Health**

* `GET /health`
* `GET /health/deps`

---

## 10. Implementation Plan

### Phase 1 – Core backend

1. Scaffold FastAPI app with routers: auth, projects, sessions, chat, files.
2. Add SQLAlchemy models and migrations (Alembic).
3. Implement temp user auth using DB.
4. Implement project CRUD with instructions.
5. Implement sessions + messages.

### Phase 2 – RAG + ingestion

1. Add file upload endpoint; store on disk.
2. Implement ingestion pipeline (extract → chunk → local embed → Qdrant).
3. Add Qdrant integration with project/tag filters.
4. Update `/chat` to call RAG and then Azure.

### Phase 3 – Audio

1. Add audio upload endpoint.
2. Add worker + jobs table.
3. Add audio splitting + Azure transcription.
4. Ingest transcript.

### Phase 4 – UI

1. React 3-pane layout (projects, resources, chat).
2. Chat panel: tag selector + reasoning toggle.
3. Resource panel: upload, file list, tags, colors.
4. Project settings drawer for instructions.
5. Export button.

### Phase 5 – Admin & health

1. Add `/admin/config`, `/admin/ingestions`, `/admin/usage`.
2. Add `/health`, `/health/deps`.
3. Add usage logging and chat_runs.

### Phase 6 – Import & sharing

1. Add `project_members` and auth checks.
2. Add `POST /projects/import`.
3. Add UI for import/share.

### Phase 7 – Polish & ops

1. Add rate limiting.
2. Add project templates.
3. Add doc preview.
4. Add docker-compose with all services.
5. Add CI (pytest + build).

---

## 11. Deployment

* Run via `docker compose up` (backend, worker, frontend, db, qdrant, embeddings)
* Configure `.env` with:

  * `AZURE_OPENAI_ENDPOINT=https://spaarna-ai.openai.azure.com/`
  * `AZURE_OPENAI_API_KEY=...`
  * `AZURE_OPENAI_API_VERSION=2025-02-01-preview`
  * `AZURE_DEPLOYMENT_CHAT=gpt-5-mini`
  * `AZURE_DEPLOYMENT_REASONING=gpt-5`
  * `AZURE_DEPLOYMENT_AUDIO=gpt-4o-transcribe-diarize`
  * `DATABASE_URL=postgresql+psycopg2://wiz:wiz@db:5432/wizsearch`
  * `QDRANT_URL=http://qdrant:6333`
  * `EMBEDDING_URL=http://embeddings:8001/embed`

---

That’s the whole thing, stitched together from everything we designed: local-first data, Azure-only brain, tag-aware RAG, long-audio, import/export, admin, and a React UI that feels like Claude’s Projects but more obedient.
