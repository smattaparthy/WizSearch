

1. Lock down access (no peeking at other people’s projects)
2. Make long-audio ingestion real (chunk → Azure → merge → ingest)
3. Centralize config (so Azure + DB + Qdrant don’t get hardcoded)
4. Add minimal logging/metrics
5. Add basic tests so you don’t break chat every time you touch files
6. Show how to seed sample data

No questions, just pushing it forward.

---

## 1. Endpoint hardening (authZ)

Right now we accept a token and kind of assume the user owns the project/session/file. Let’s enforce that in one place.

Create a helper:

```python
# app/deps.py
from fastapi import Header, Depends, HTTPException
from sqlalchemy.orm import Session
from .auth import get_user_from_token_db
from .db import get_db
from . import models

def get_current_user(authorization: str = Header(...), db: Session = Depends(get_db)) -> models.User:
    return get_user_from_token_db(authorization, db)

def ensure_project_owner(
    project_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.Project:
    project = db.query(models.Project).filter_by(id=project_id, user_id=user.id).first()
    if not project:
        raise HTTPException(404, "project not found or not yours")
    return project

def ensure_session_owner(
    session_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.Session:
    sess = (
        db.query(models.Session)
        .join(models.Project, models.Session.project_id == models.Project.id)
        .filter(models.Session.id == session_id, models.Project.user_id == user.id)
        .first()
    )
    if not sess:
        raise HTTPException(404, "session not found or not yours")
    return sess
```

Then in your routes, instead of re-checking every time:

```python
@router.get("/projects/{project_id}")
def get_project(project: models.Project = Depends(ensure_project_owner)):
    return project
```

Now a random token can’t just fetch `/projects/{someone_else}/files`.

---

## 2. Real long-audio ingestion

You said 15 seconds → 60 minutes. Azure may or may not love a 60-minute blob in one go. Let’s chunk locally and send smaller bites.

Add a small splitter:

```python
# app/audio_utils.py
import subprocess
from pathlib import Path

def split_audio(path: Path, chunk_seconds: int = 300) -> list[Path]:
    """
    Split audio into ~5 minute chunks using ffmpeg.
    Returns list of chunk paths.
    """
    out_files = []
    # ffmpeg -i input.mp3 -f segment -segment_time 300 -c copy out%03d.mp3
    out_pattern = path.parent / (path.stem + "_%03d" + path.suffix)
    cmd = [
        "ffmpeg",
        "-i",
        str(path),
        "-f",
        "segment",
        "-segment_time",
        str(chunk_seconds),
        "-c",
        "copy",
        str(out_pattern),
    ]
    subprocess.run(cmd, check=True)
    # collect generated files
    for p in path.parent.glob(path.stem + "_*"+path.suffix):
        out_files.append(p)
    return sorted(out_files)
```

Background worker now does:

```python
# worker/process_audio.py
from app.azure_client import azure_transcribe_audio
from app.audio_utils import split_audio

async def process_long_audio(path: Path) -> str:
    # split
    parts = split_audio(path)
    transcripts = []
    for part in parts:
        text = await azure_transcribe_audio(part.read_bytes(), part.name)
        transcripts.append(text)
    full = "\n\n".join(transcripts)
    return full
```

Then your ingestion pipeline treats `full` as a normal text doc → chunk → embed → Qdrant.

This gives you resilient long audio without changing your API surface.

---

## 3. Centralized config

Right now we sprinkled env reads. Let’s create a single `settings.py` so you don’t hunt for variable names.

```python
# app/settings.py
from pydantic import BaseSettings

class Settings(BaseSettings):
    azure_endpoint: str
    azure_api_key: str
    azure_api_version: str = "2025-02-01-preview"
    azure_deploy_chat: str = "gpt-5-mini"
    azure_deploy_reasoning: str = "gpt-5"
    azure_deploy_audio: str = "gpt-4o-transcribe-diarize"

    database_url: str = "postgresql+psycopg2://wiz:wiz@db:5432/wizsearch"
    qdrant_url: str = "http://qdrant:6333"
    embedding_url: str = "http://embeddings:8001/embed"

    class Config:
        env_file = ".env"

settings = Settings()
```

Then everywhere else:

```python
from app.settings import settings

AZURE_ENDPOINT = settings.azure_endpoint
```

Now changing a deployment name is truly admin-only and in one place.

---

## 4. Basic logging & run visibility

Let’s add a very small logging middleware and also log RAG sources.

### Logging middleware

```python
# app/logging_mw.py
import time
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import logging

logger = logging.getLogger("wizsearch")
logging.basicConfig(level=logging.INFO)

class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.time()
        response = await call_next(request)
        dur = (time.time() - start) * 1000
        logger.info(f"{request.method} {request.url.path} {response.status_code} {dur:.1f}ms")
        return response
```

Add to `main.py`:

```python
app.add_middleware(LoggingMiddleware)
```

### Log RAG sources in DB

We already added `chat_runs`. Enhance the chat endpoint to store file names too:

```python
used = []
for c in contexts:
    used.append({
        "text": c["text"][:200],  # store partial
        "file_id": c["file_id"],
    })
# save in chat_runs
```

Frontend can now show human-readable “This answer used N documents.”

---

## 5. Tests (the high-value ones)

You don’t need 100% coverage. Just make sure the core flow doesn’t regress:

* create temp user
* create project
* upload file → job enqueued
* chat → Azure called with system + project + user + context

Here’s a pytest-ish test (mocking Azure + Qdrant):

```python
# tests/test_chat_flow.py
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_basic_flow(monkeypatch):
    # mock azure_chat
    async def fake_azure_chat(messages, **kwargs):
        return "Hello from fake Azure"
    monkeypatch.setattr("app.azure_client.azure_chat", fake_azure_chat)

    # create user
    r = client.post("/auth/temp", json={"username": "tester"})
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # create project
    p = client.post("/projects", json={"name": "Demo"}, headers=headers).json()
    project_id = p["id"]

    # create session
    s = client.post("/sessions", json={"project_id": project_id}, headers=headers).json()
    session_id = s["id"]

    # chat
    c = client.post("/chat", json={"session_id": session_id, "message": "hi"}, headers=headers)
    assert c.status_code == 200
    assert c.json()["answer"] == "Hello from fake Azure"
```

This kind of test is cheap and catches broken routes fast.

---

## 6. Seed script (so testers see something)

Make a quick script to load a project + dummy files so you can show WizSearch without clicking 10 times.

```python
# scripts/seed.py
import requests

API = "http://localhost:8000"

def main():
    r = requests.post(f"{API}/auth/temp", json={"username": "demo"})
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    proj = requests.post(f"{API}/projects", json={"name": "Architecture 2026"}, headers=headers).json()
    proj_id = proj["id"]

    # set project instructions
    requests.patch(
        f"{API}/projects/{proj_id}",
        json={"project_instructions": "Prefer documents tagged 'architecture'"},
        headers=headers,
    )

    # optionally upload a local file
    # files = {'upload': open('sample.pdf', 'rb')}
    # requests.post(f"{API}/projects/{proj_id}/files", files=files, headers=headers)

    print("Seeded", proj_id, "token", token)

if __name__ == "__main__":
    main()
```

Now anyone can run `python scripts/seed.py` and open the UI with an existing project.

---

## 7. What this buys you

At this stage WizSearch:

* has real authZ (no cross-project peeking)
* can take long audio and not die
* has one source of truth for Azure deployments
* can show which docs were used
* can be demoed with a seed script
* can be tested with pytest

That’s basically the “MVP but sane” milestone.

Next layer after this, if you keep going, is:

* add pagination/search to `/projects/{id}/files`
* add doc preview (render PDF/MD directly)
* add a small “admin” page to show current Azure deployments + override model per project (still backend-only, but viewable)

But yeah — you have a full path from “user logs in” → “uploads” → “ingests locally” → “asks Azure using local context” → “exports.” That’s the workflow you originally described.
