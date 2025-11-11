You’re building a whole small SaaS in a box now 😄 so the next steps are about making WizSearch:

1. safer (data & roles),
2. explainable (why did it answer like that),
3. maintainable (CI/CD, docs),
4. friendlier (previews, defaults),
5. economical (Azure usage tracking).

I’ll stack these in a sequence you can actually implement.

---

## 1. Per-project defaults (tags, reasoning, retrieval)

Right now the user has to pick tags and “Use reasoning” every time. Let’s let the project define the defaults.

### 1.1 DB changes

```sql
ALTER TABLE projects
  ADD COLUMN default_tags JSONB DEFAULT '[]',
  ADD COLUMN default_use_reasoning BOOLEAN DEFAULT FALSE,
  ADD COLUMN rag_top_k INT DEFAULT 5;
```

### 1.2 Use in `/chat`

When a request comes in:

```python
tags = req.tags or project.default_tags or []
use_reasoning = req.use_reasoning or project.default_use_reasoning
top_k = project.rag_top_k or 5
contexts = rag.retrieve(project.id, req.message, tags=tags, top_k=top_k)
```

### 1.3 UI

In “Project Settings” drawer:

* multi-tag input → saves to `default_tags`
* toggle → “Prefer reasoning model for this project”
* number input → “RAG depth (top_k)”

Now project owners can make “Architecture” spaces that always pull `architecture` docs and always run on `gpt-5`.

---

## 2. Content-type aware viewers

People will upload PDFs and then… want to read them.

### 2.1 Backend already has `/files/{id}/download`. Add `/files/{id}/meta`:

```python
@router.get("/files/{file_id}/meta")
def get_file_meta(...):
    return {
      "id": f.id,
      "filename": f.filename,
      "mime_type": f.mime_type,
      "tags": f.tags,
      "color": f.color,
      "status": f.status,
    }
```

### 2.2 Frontend

In `ResourcePanel`, when user clicks a file:

* if `mime_type` starts with `application/pdf`, render:

  ```jsx
  <iframe src={`http://localhost:8000/files/${fileId}/download`} className="w-full h-80" />
  ```
* if `.md` or `.txt`, fetch and render as text in a side panel
* if `source === "audio_transcript"`, show a transcript viewer (just `<pre>`)

This makes the “docs on the side” story real, like Claude’s project documents.

---

## 3. Queue / job monitoring UI

You added a `jobs` table and a worker. Let’s surface it.

### 3.1 Backend

We already did `/admin/ingestions`. Let’s add filters:

```python
@router.get("/admin/ingestions/recent")
def recent_ingestions(limit: int = 50, ...):
    ...
```

### 3.2 Frontend (admin-only)

Create an “Admin” page:

* table with columns: `id`, `type`, `status`, `created_at`
* refresh every 5–10 seconds
* show 🔄 when `status=running`, ✅ when `done`, ❌ when `failed`

That way, when someone uploads a 45-minute audio and says “nothing’s happening,” you can see it in the queue.

---

## 4. Azure usage / cost logging

Since you’re using **one org-level key**, you absolutely want to know who is burning tokens.

Simplest form: log every Azure call with `user_id`, `project_id`, `model`, `duration_ms`, **estimated tokens**.

We can’t get tokens perfectly without parsing Azure’s response, but we can store “input length” and “output length” in chars — good enough for MVP.

### 4.1 Table

```sql
CREATE TABLE azure_calls (
  id UUID PRIMARY KEY,
  user_id UUID,
  project_id UUID,
  model TEXT,
  duration_ms INT,
  input_chars INT,
  output_chars INT,
  created_at TIMESTAMP DEFAULT now()
);
```

### 4.2 In `/chat`

```python
start = time.time()
assistant = await azure_chat(...)
dur = int((time.time() - start) * 1000)

db.add(models.AzureCall(
  user_id=user.id,
  project_id=project.id,
  model = "gpt-5" if req.use_reasoning else "gpt-5-mini",
  duration_ms = dur,
  input_chars = sum(len(m["content"]) for m in messages if "content" in m),
  output_chars = len(assistant),
))
db.commit()
```

### 4.3 Admin view

`GET /admin/usage?since=2025-11-01` → group by user/project → total calls, total ms.
Frontend: show top 10 callers.
That’s enough to catch runaway loops.

---

## 5. Security + multi-user correctness

You’ve got sharing and owner checks, but there are a couple of “oh no” edges to close.

1. **File path traversal** – we return file from local disk → always use the stored `storage_path`, never accept a user-provided path.
2. **Per-request project check** – every route that touches `sessions`, `files`, or `runs` must join back to `projects.user_id = current_user.id OR project_members`.
3. **CORS tightening** – once you put Nginx in front, change `allow_origins=["https://wizsearch.yourdomain"]`.

This is mostly housekeeping, but it stops obvious mistakes when you demo it.

---

## 6. CI/CD basics

You can ship this with two GitHub Actions:

### 6.1 Backend test workflow

* run `flake8` / `ruff`
* run `pytest`
* build backend docker image

```yaml
name: backend
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:15
        env:
          POSTGRES_USER: wiz
          POSTGRES_PASSWORD: wiz
          POSTGRES_DB: wizsearch
        ports: ["5432:5432"]
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python
        uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install -r backend/requirements.txt
      - run: pytest backend/tests
```

### 6.2 Frontend build workflow

* `npm ci`
* `npm run build`
  That catches breaking API shape changes fast.

---

## 7. Developer docs (README structure)

Since this is getting chunky, add a repo-level README like:

```markdown
# WizSearch

## Stack
- FastAPI backend
- Postgres
- Qdrant
- Azure AI Foundry for LLM + audio
- React frontend

## Run locally
1. cp .env.example .env
2. docker compose up -d db qdrant embeddings
3. uvicorn app.main:app --reload
4. cd frontend && npm run dev

## Azure config
- AZURE_OPENAI_ENDPOINT=...
- AZURE_OPENAI_API_KEY=...
- Deployments:
  - gpt-5-mini (chat)
  - gpt-5 (reasoning)
  - gpt-4o-transcribe-diarize (audio)

## Notes
- Embeddings are local
- Exports are in /data/exports
```

This makes it handoff-able to another engineer.

---

## 8. Optional: TTS round-trip

You mentioned audio *input*. Sometimes users want audio *output* too. Azure has text-to-speech; using your single key is fine.

Add:

```python
@router.post("/tts")
async def tts(req: TTSRequest, user=Depends(get_current_user)):
    # call Azure speech, return audio bytes
    ...
```

Frontend: “Listen” button under assistant message → fetch → play in `<audio>`.

Not required, but it makes it a fuller “multimodal project space.”

---

## 9. Optional: Model fallback

Azure will sometimes be grumpy. Add a fallback so users don’t see blank pages.

```python
try:
    assistant = await azure_chat(...)
except HTTPException:
    # fallback to mini (cheaper, often more available)
    assistant = await azure_chat(..., reasoning=False)
```

Return a flag to UI: `{"answer": "...", "fallback": true}` — show a subtle “answered with fallback model” note.

---

### Where you are now

* MVP backend, real DB, real vector, Azure-only LLM ✅
* Frontend with projects, files, chat, tags ✅
* Admin surface + jobs + usage 👈 (we just added)
* Next logical milestone: **packaging this in a single docker-compose that a teammate can run and get the UI immediately**.

If you want to keep going after this, we can do “per-project export/import” as a real migration path (import a ZIP from someone else’s WizSearch) — that’s the last big stone.
