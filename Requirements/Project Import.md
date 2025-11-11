Let’s make WizSearch properly portable, back-up-able, and a bit more “real product” than “nice internal tool.” We’ve built: create → upload → ingest → tag → chat → export → admin. The obvious next moves are:

1. **Project import** (we already export — let’s complete the round trip)
2. **One-click local packaging** (so anyone can run the whole stack at once)
3. **Backups & retention** (files + DB + vector consistency)
4. **Per-project analytics view** (so users see activity without going to admin)
5. **Hardening long-running jobs** (idempotency, retries)
6. **Optional: per-project import from ZIP into a different WizSearch instance**

I’ll walk through each.

---

## 1. Project Import (the missing half)

We already have `GET /projects/{id}/export` that gives you a ZIP with:

* `project.json`
* `sessions/*.json`
* `files.json`
* (optionally) original files

So let’s add the inverse: upload a ZIP → create a project → restore chats/files → re-ingest.

### 1.1 Endpoint

```python
# app/imports.py
from fastapi import APIRouter, UploadFile, File as FFile, Header, Depends, HTTPException
from sqlalchemy.orm import Session
from pathlib import Path
import tempfile, zipfile, json, uuid
from app.deps import get_current_user
from app.db import get_db
from app import models
from app.ingest import ingest_file

router = APIRouter()

@router.post("/projects/import")
async def import_project(
    archive: UploadFile = FFile(...),
    user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # save zip
    tmpdir = Path(tempfile.mkdtemp())
    zpath = tmpdir / archive.filename
    zpath.write_bytes(await archive.read())

    with zipfile.ZipFile(zpath, "r") as zf:
        zf.extractall(tmpdir)

    project_json = json.loads((tmpdir / "project.json").read_text())
    new_project = models.Project(
        id=uuid.uuid4(),
        user_id=user.id,
        name=project_json.get("name", "Imported project"),
        project_instructions=project_json.get("project_instructions", "")
    )
    db.add(new_project)
    db.commit()
    db.refresh(new_project)

    # sessions
    sessions_dir = tmpdir / "sessions"
    if sessions_dir.exists():
        for sfile in sessions_dir.glob("*.json"):
            sjson = json.loads(sfile.read_text())
            sess = models.Session(
                id=uuid.uuid4(),
                project_id=new_project.id,
                title=sjson.get("title", "Imported session")
            )
            db.add(sess)
            db.commit()
            # messages
            for m in sjson.get("messages", []):
                msg = models.Message(
                    id=uuid.uuid4(),
                    session_id=sess.id,
                    role=m["role"],
                    content=m["content"]
                )
                db.add(msg)
            db.commit()

    # files metadata
    files_json_path = tmpdir / "files.json"
    if files_json_path.exists():
        files_meta = json.loads(files_json_path.read_text())
        for fm in files_meta:
            f = models.File(
                id=uuid.uuid4(),
                project_id=new_project.id,
                filename=fm["filename"],
                storage_path="",  # we don't have the original yet
                mime_type=None,
                tags=fm.get("tags", []),
                color=fm.get("color", "#38BDF8"),
                status="missing",
                source=fm.get("source", "upload")
            )
            db.add(f)
        db.commit()

    # if original files were included, re-ingest them
    files_dir = tmpdir / "files"
    if files_dir.exists():
        for orig in files_dir.iterdir():
            # create file row
            file_row = models.File(
                id=uuid.uuid4(),
                project_id=new_project.id,
                filename=orig.name,
                storage_path=str(orig),
                mime_type=None,
                tags=[],
                status="processing"
            )
            db.add(file_row)
            db.commit()
            # run ingestion sync or enqueue
            ingest_file(file_row, db)

    return {"project_id": str(new_project.id)}
```

Now WizSearch instances can actually exchange projects. That makes demos, backups, and migrations way easier.

### 1.2 UI

In your project header: add “Import project” → file picker → `POST /projects/import` → navigate to new project.

---

## 2. One-click local packaging

Let’s assemble all the pieces we made into a single `docker-compose.yml` that does:

* backend (api)
* worker
* frontend
* postgres
* qdrant
* embeddings
* nginx (optional)

You already have most of it. Let’s add healthchecks and depends_on properly:

```yaml
version: "3.8"
services:
  api:
    build: ./backend
    env_file: .env
    ports: ["8000:8000"]
    depends_on:
      db:
        condition: service_healthy
      qdrant:
        condition: service_started
      embeddings:
        condition: service_started
    volumes:
      - ./data/uploads:/data/uploads
      - ./data/exports:/data/exports

  worker:
    build: ./backend
    command: ["python", "-m", "worker.worker"]
    env_file: .env
    depends_on:
      - api
      - db
      - qdrant
      - embeddings
    volumes:
      - ./data/uploads:/data/uploads

  frontend:
    build: ./frontend
    ports: ["3000:3000"]

  db:
    image: postgres:15
    environment:
      POSTGRES_USER: wiz
      POSTGRES_PASSWORD: wiz
      POSTGRES_DB: wizsearch
    ports: ["5432:5432"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U wiz -d wizsearch"]
      interval: 5s
      timeout: 5s
      retries: 5

  qdrant:
    image: qdrant/qdrant
    ports: ["6333:6333"]

  embeddings:
    build: ./embeddings
    ports: ["8001:8001"]
```

This is the “clone & run” experience.

---

## 3. Backups & retention

You’re storing:

* Postgres → canonical truth (users, projects, messages, files)
* Qdrant → derived (vectors)
* Disk → original files
* Exports → zip snapshots

Minimum viable backup story:

1. **Daily pg_dump** of `wizsearch` DB
2. **Tar** of `/data/uploads` and `/data/exports`
3. **Rebuild Qdrant** from DB+uploads if needed (since we can re-ingest docs)

You can even add a maintenance endpoint: `/admin/reindex-project/{id}` → re-read every file in that project, re-chunk, re-embed, re-upsert to Qdrant. That makes vector restore a non-issue.

```python
@router.post("/admin/reindex-project/{project_id}")
def reindex_project(project_id: str, ...):
    # for each file in project: ingest_file(file, db)
```

This is super handy when you later improve chunking or change embedding models.

---

## 4. Per-project analytics (user-facing, not admin)

Let’s give users a little “Activity” view per project so they can see:

* number of chats
* number of files
* last ingestion
* top tags

### 4.1 Backend

```python
@router.get("/projects/{project_id}/stats")
def project_stats(project=Depends(ensure_project_member), db: Session = Depends(get_db)):
    files_count = db.query(models.File).filter_by(project_id=project.id).count()
    sessions_count = db.query(models.Session).filter_by(project_id=project.id).count()
    messages_count = (
        db.query(models.Message)
        .join(models.Session, models.Message.session_id == models.Session.id)
        .filter(models.Session.project_id == project.id)
        .count()
    )
    # collect tags
    rows = db.query(models.File.tags).filter_by(project_id=project.id).all()
    tag_counts = {}
    for (tags,) in rows:
      if not tags: continue
      for t in tags:
        tag_counts[t] = tag_counts.get(t, 0) + 1

    return {
      "files": files_count,
      "sessions": sessions_count,
      "messages": messages_count,
      "tags": tag_counts
    }
```

### 4.2 Frontend

In the project header, add a tiny “info” button → panel shows:

* Files: 12
* Sessions: 4
* Messages: 87
* Tags: architecture (5), ops (3), finance (1)

Users like seeing that their uploads are actually “counted.”

---

## 5. Job hardening (idempotency & retries)

Right now a job runs once. If Azure hiccups on a 55-minute audio, that job just dies. Let’s give jobs a retry count.

### 5.1 DB changes

```sql
ALTER TABLE jobs ADD COLUMN attempts INT DEFAULT 0;
ALTER TABLE jobs ADD COLUMN last_error TEXT;
```

### 5.2 Worker logic

```python
if job_type == "transcribe_audio":
    try:
        ...
        mark_done(...)
    except Exception as e:
        attempts = job.attempts + 1
        if attempts < 3:
            set status='pending', attempts=attempts, last_error=str(e)
        else:
            set status='failed', attempts=attempts, last_error=str(e)
```

Now the admin view will show “failed (3 attempts) – last_error: Azure timeout”.

---

## 6. Optional: import from another WizSearch via API

If you have multiple WizSearch instances (say: dev, prod), it’s nice to import *directly* without manually downloading a ZIP.

Add:

```python
@router.post("/projects/import/url")
def import_project_from_url(payload: ImportFromURL, ...):
    # fetch the ZIP from remote (authenticated), then run same logic
```

This is optional, but it’s a nice story for “move this internal project to my laptop.”

---

### Where this leaves you

At this point, WizSearch has:

* Full project lifecycle: **create → upload → chat → export → import**
* Local-only data for docs/embeddings
* Azure-only for LLM/audio (hidden in backend)
* Tags, colors, RAG filters
* Long-audio chunking
* Admin surface (ingestions, config, usage)
* Project-level defaults
* Deployable with a single compose

That’s basically a “product-shaped” internal AI workspace.

If you want to push even further after this, the next evolution would be adding **“run this on schedule”** for projects (e.g. re-summarize latest docs every morning) — but that’s getting into lightweight agent territory.
