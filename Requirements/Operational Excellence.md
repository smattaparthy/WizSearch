Alright, WizSearch is walking; let’s teach it to tie its own shoes.

You’ve got the core: projects → files → local RAG → Azure LLM → export. The next sensible layer is “operational maturity” and “admin control,” so this doesn’t fall over the second more than one person uses it.

Here’s what we’ll do now:

1. Add a tiny admin surface (API + UI) to manage Azure deployments and see ingestion status
2. Add health/diagnostics endpoints (so you know Qdrant/DB/Azure are reachable)
3. Improve RAG quality (better metadata, per-project retrieval policy)
4. Add doc preview/download in UI
5. Add migrations + schema evolution (because we now added chat_runs, jobs, etc.)
6. Add simple rate-limiting/guardrails on chat

Let’s roll.

---

## 1. Admin surface (backend)

You said deployment names and model names should be admin-only. Right now they’re just in `.env`. Let’s expose them read-only via an admin-only endpoint so you can see what WizSearch thinks it’s using.

### 1.1 Admin flag on user

Add a column to `users`:

```sql
ALTER TABLE users ADD COLUMN is_admin BOOLEAN DEFAULT FALSE;
```

When you create the very first temp user in your environment, you can flip `is_admin=true` manually in DB — that’s enough for MVP.

### 1.2 Admin router

```python
# app/admin.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.deps import get_current_user
from app.settings import settings
from app.db import get_db
from app import models

router = APIRouter()

def require_admin(user: models.User):
    if not user.is_admin:
        raise HTTPException(403, "admin only")

@router.get("/admin/config")
def get_config(user=Depends(get_current_user)):
    require_admin(user)
    # don’t return api key!
    return {
        "azure_endpoint": settings.azure_endpoint,
        "deployments": {
            "chat": settings.azure_deploy_chat,
            "reasoning": settings.azure_deploy_reasoning,
            "audio": settings.azure_deploy_audio,
        }
    }

@router.get("/admin/ingestions")
def list_ingestions(user=Depends(get_current_user), db: Session = Depends(get_db)):
    require_admin(user)
    jobs = db.execute("SELECT id, type, status, created_at FROM jobs ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(row) for row in jobs]
```

Then in `main.py`:

```python
from app import admin
app.include_router(admin.router, tags=["admin"])
```

Now you can build an **Admin** tab in React that just hits `/admin/config` to confirm the backend is actually pointing to `gpt-5-mini`, `gpt-5`, and `gpt-4o-transcribe-diarize`.

---

## 2. Health / diagnostics

You’re running 4+ containers (API, DB, Qdrant, embeddings, worker). Let’s give yourself quick probes.

```python
# app/health.py
from fastapi import APIRouter
from app.settings import settings
from qdrant_client import QdrantClient

router = APIRouter()

@router.get("/health")
def health():
    return {"status": "ok"}

@router.get("/health/deps")
def deps():
    problems = []
    # qdrant
    try:
        qc = QdrantClient(url=settings.qdrant_url)
        qc.get_collections()
    except Exception:
        problems.append("qdrant")
    # embeddings
    import httpx
    try:
        with httpx.Client(timeout=3) as c:
            r = c.post(settings.embedding_url, json={"text": "ping"})
            r.raise_for_status()
    except Exception:
        problems.append("embeddings")
    return {
        "status": "ok" if not problems else "degraded",
        "problems": problems
    }
```

Add to `main.py` too. This helps your frontend show a banner when RAG is down but chat still works.

---

## 3. RAG quality upgrades

Right now we do: query → embed → Qdrant → filter by project/tags → take top_k → dump into system message. Let’s make it smarter without making it overengineered.

### 3.1 Store titles + source info

Update ingestion payload in `vector.upsert_chunks`:

```python
payload={
  "project_id": project_id,
  "file_id": file_id,
  "tags": tags,
  "text": chunk,
  "source_name": original_filename,
}
```

That way, in your chat-run logs, you can show actual filenames.

### 3.2 Per-project retrieval policy

Add 2 columns to `projects`:

```sql
ALTER TABLE projects ADD COLUMN rag_top_k INT DEFAULT 5;
ALTER TABLE projects ADD COLUMN rag_prefer_latest BOOLEAN DEFAULT FALSE;
```

Then in `rag.retrieve(...)`:

```python
def retrieve(project_id, query, tags=None, top_k=5, prefer_latest=False):
    # if prefer_latest: add sort by created_at in qdrant (you can do it by payload)
```

In practice: if `prefer_latest=True`, you can first fetch more (say 15) from Qdrant, then sort in Python by a `created_at` payload and keep the newest 5. That’s enough for MVP.

### 3.3 Don’t overflow the prompt

Before we stuff contexts into the system message, trim them:

```python
def build_context_message(contexts, max_chars=2000):
    out = []
    total = 0
    for c in contexts:
        t = c["text"]
        if total + len(t) > max_chars:
            t = t[: max_chars - total]
        out.append(t)
        total += len(t)
        if total >= max_chars:
            break
    return "\n\n".join(out)
```

This stops Azure from getting a 200KB prompt because someone uploaded an entire handbook.

---

## 4. Doc preview/download in UI

Right now ResourcePanel shows file name + color. Let’s add:

* click → show right-side preview pane
* button → download original

### Backend download

```python
# app/files.py
from fastapi.responses import FileResponse
from pathlib import Path

@router.get("/files/{file_id}/download")
def download_file(file_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    f = db.query(models.File).filter_by(id=file_id).first()
    if not f:
        raise HTTPException(404)
    # ownership check
    proj = db.query(models.Project).filter_by(id=f.project_id, user_id=user.id).first()
    if not proj:
        raise HTTPException(403)
    return FileResponse(Path(f.storage_path), filename=f.filename)
```

### Frontend preview panel (simple)

In `ResourcePanel`, add onClick to set `selectedFile`, then render a small panel or call `/files/{id}/download` in a new tab. For PDF you can just embed in an `<iframe>` if you want a richer view.

This makes it feel much closer to Claude “project_docs_sidepanel”.

---

## 5. Migrations / schema evolution

We’ve been adding tables (jobs, chat_runs) and columns (is_admin, rag_top_k). You don’t want to do `ALTER TABLE` by hand every time. Drop in Alembic.

### alembic init (conceptually)

* `alembic init alembic`
* configure `sqlalchemy.url = postgresql+psycopg2://wiz:wiz@db:5432/wizsearch`
* autogenerate the current models → revision

Then add a `make migrate` step to your container entrypoint:

```bash
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

This way if you add a new feature (e.g. per-project “use_reasoning_by_default” flag) you don’t have to manually touch DB.

---

## 6. Rate-limiting / guardrails on chat

Since you’re calling Azure on every `/chat`, protect your org-level key from a runaway frontend.

Simplest: per-token in-memory counter + time window.

```python
# app/rate_limit.py
import time
from fastapi import HTTPException

WINDOW = 60  # seconds
MAX_CALLS = 30
_calls = {}

def check_rate(token: str):
    now = time.time()
    rec = _calls.get(token)
    if not rec:
        _calls[token] = {"ts": now, "count": 1}
        return
    # if window passed, reset
    if now - rec["ts"] > WINDOW:
        _calls[token] = {"ts": now, "count": 1}
        return
    if rec["count"] >= MAX_CALLS:
        raise HTTPException(429, "rate limit exceeded")
    rec["count"] += 1
```

Call it in `/chat` before calling Azure:

```python
from app.rate_limit import check_rate

@router.post("/chat")
async def chat(...):
    token = authorization.replace("Bearer ", "")
    check_rate(token)
    ...
```

You can later move this to Redis if you scale horizontally.

---

## 7. Small UX polish in React

Now that backend supports more:

* **Show ingestion status**: call `GET /projects/{id}/files` every 5–10s and if status !== ingested show spinner
* **Show run sources**: under each assistant message show a tiny link “Sources (3)” → panel lists filenames from `used_chunks`
* **Show health banner**: call `/health/deps`; if status = degraded, show yellow bar “Vector/embeddings down – RAG may be incomplete” but still allow chat (Azure will still answer)

That’s enough to make WizSearch actually *operational*: admins can see what models are used, you can see if ingestion is stuck, users can preview docs, and your Azure bill won’t blow up from one overactive tab.

If you keep going from here, the *next* logical layer would be:

* per-project templates (Research, Eng, Ops) that prefill instructions + default tags
* file-level permissions (share a project with another user)
* and eventually: “re-run this chat with updated docs” button

But structurally, you’ve now got the full spine of the product.
