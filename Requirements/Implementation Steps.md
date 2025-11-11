Implementation track:

1. Backend/service architecture (FastAPI modules + background worker)
2. Data/schema definition
3. RAG/ingestion pipeline details
4. React component tree + API integration plan
5. Docker Compose skeleton
6. What to unit/integration test first

---

## 1. Backend / service architecture

**Goal:** One FastAPI app that handles auth, projects, sessions, files, chat; plus one worker process for long audio and ingestion. Both share the same Postgres and vector DB.

**Modules:**

* `app/main.py` – FastAPI entry
* `app/auth.py` – temp user endpoint + token guard
* `app/projects.py` – CRUD
* `app/sessions.py` – create/list sessions
* `app/chat.py` – chat endpoint, orchestrates Azure + RAG
* `app/files.py` – file upload, tag update
* `app/audio.py` – audio upload → enqueue
* `app/export.py` – ZIP builder
* `app/azure_client.py` – all calls to Azure
* `app/rag.py` – local vector DB search
* `worker/worker.py` – background tasks (audio, ingestion)

**Flow for chat:**

1. `POST /chat`
2. validate token → user
3. load session → project → user.global_instructions → project.instructions
4. run `rag.search(query, project_id, tags)`
5. build messages array
6. call `azure_client.azure_chat(...)`
7. store 2 messages (user, assistant)
8. return assistant text

---

## 2. Data / schema

Here’s a concrete SQL-ish definition (Postgres):

```sql
CREATE TABLE users (
  id UUID PRIMARY KEY,
  username TEXT NOT NULL,
  token TEXT UNIQUE NOT NULL,
  global_instructions TEXT DEFAULT '',
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE projects (
  id UUID PRIMARY KEY,
  user_id UUID REFERENCES users(id),
  name TEXT NOT NULL,
  project_instructions TEXT DEFAULT '',
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE sessions (
  id UUID PRIMARY KEY,
  project_id UUID REFERENCES projects(id),
  title TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE messages (
  id UUID PRIMARY KEY,
  session_id UUID REFERENCES sessions(id),
  role TEXT NOT NULL, -- 'user' | 'assistant' | 'system'
  content TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE files (
  id UUID PRIMARY KEY,
  project_id UUID REFERENCES projects(id),
  filename TEXT NOT NULL,
  storage_path TEXT NOT NULL,
  mime_type TEXT,
  tags JSONB DEFAULT '[]',
  color TEXT DEFAULT '#38BDF8',
  status TEXT DEFAULT 'processing', -- processing | ingested | failed
  source TEXT DEFAULT 'upload', -- upload | audio_transcript
  created_at TIMESTAMP DEFAULT now()
);
```

Vector data doesn’t have to be in SQL — store in **Qdrant** with payload:

```json
{
  "project_id": "uuid",
  "file_id": "uuid",
  "tags": ["architecture", "ops"],
  "created_at": "2025-11-11T13:00:00Z"
}
```

Chunk IDs can just be the Qdrant IDs.

---

## 3. Ingestion / RAG pipeline (detailed)

**Upload file → ingest:**

1. User hits `POST /projects/{id}/files` with multipart
2. Save file under `/data/uploads/{uuid}_{filename}`
3. Create `files` row with `status=processing`
4. Run ingestion (could be sync for PDFs < 10MB, async for bigger):

   * detect type
   * extract text (pdfplumber / pypdf / docx2txt / markdown)
   * chunk (e.g. 500–800 tokens with 100–200 overlap)
   * for each chunk → call **local embedding model** (in another container)
   * upsert into Qdrant with payload
5. Update file row to `ingested`

**Upload audio → ingest:**

1. `POST /projects/{id}/audio`
2. Save file
3. Enqueue job
4. Worker:

   * read bytes
   * (optional) split if > X minutes
   * call Azure audio deployment `gpt-4o-transcribe-diarize`
   * combine transcript → save as synthetic file:

     * filename: `<original>.transcript.txt`
     * source: `audio_transcript`
   * run same text ingestion as above

**RAG search (at chat-time):**

```python
def retrieve(query: str, project_id: str, tags: list[str] | None, top_k=5):
    # build filter
    filtr = {"must": [{"key": "project_id", "match": {"value": project_id}}]}
    if tags:
        filtr["must"].append({"key": "tags", "match": {"any": tags}})
    # run qdrant search
    ...
```

Then join the top chunks into one “Relevant docs:” system message.

---

## 4. React component tree + API integration

**App layout**

```text
<App>
  <LeftRail />
  <ProjectSidebar />
  <MainArea>
    <ProjectHeader />
    <div class="grid grid-cols-[320px,1fr] gap-4">
      <ResourcePanel />
      <ChatPanel />
    </div>
  </MainArea>
</App>
```

**Key components**

1. `<LeftRail />`

   * static
2. `<ProjectSidebar />`

   * calls `GET /projects`
   * on click → set active project id
3. `<ResourcePanel projectId={...} />`

   * calls `GET /projects/{id}/files`
   * renders upload buttons
   * `PATCH /files/{id}` to update tags/colors
4. `<ChatPanel sessionId={...} projectId={...} />`

   * on mount: if no session → `POST /projects/{id}/sessions`
   * list messages: `GET /sessions/{id}`
   * send message: `POST /chat`
   * has “Use reasoning” toggle → adds `use_reasoning=true`
   * has tag selector → sends `tags=[...]`
5. `<GlobalInstructions />`

   * `GET /me` / `PATCH /me`
6. `<ProjectInstructions />`

   * `GET /projects/{id}` / `PATCH /projects/{id}`

**Tag selector UI**

* get tags from the `files` response (collect unique tags)
* present as multi-select
* store in local state and pass to `/chat`

---

## 5. Docker Compose skeleton

Here’s what the root `docker-compose.yml` might look like (conceptually):

```yaml
version: "3.8"
services:
  api:
    build: ./backend
    env_file: .env
    ports:
      - "8000:8000"
    depends_on:
      - db
      - qdrant
    volumes:
      - ./data/uploads:/data/uploads

  worker:
    build: ./backend
    command: ["python", "-m", "worker.worker"]
    env_file: .env
    depends_on:
      - api
      - db
      - qdrant
    volumes:
      - ./data/uploads:/data/uploads

  frontend:
    build: ./frontend
    ports:
      - "3000:3000"

  db:
    image: postgres:15
    environment:
      POSTGRES_USER: wiz
      POSTGRES_PASSWORD: wiz
      POSTGRES_DB: wizsearch
    ports:
      - "5432:5432"

  qdrant:
    image: qdrant/qdrant
    ports:
      - "6333:6333"
    volumes:
      - ./data/qdrant:/qdrant/storage
```

Azure is external, so no service needed.

---

## 6. Testing plan (short)

**Unit**

* azure_client: chat call uses correct deployment
* rag: tag filters produce correct Qdrant search request
* ingestion: PDF → text → chunks

**Integration**

* create temp user
* create project
* upload file, then chat → verify assistant response includes context
* upload audio (short) → transcript → chat

**UI**

* switching projects updates resource panel
* reasoning toggle sends `use_reasoning=true`

