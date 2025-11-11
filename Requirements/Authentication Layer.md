Finish auth: move temp users into Postgres properly
Add a background worker for ingestion/transcription (so big files don’t block requests)
Plug in a real local embedding service instead of the fake [0.0] * 384
Add “run logs” per chat so the UI can show “which docs were used”
Add UI-facing endpoints for tags/colors
Add basic error responses the React app can surface

1. Finish auth (DB-based temp users)
Right now the sample used in-memory users. Let’s move that to DB so your temp users survive a container restart.
app/auth.py
from fastapi import APIRouter, HTTPException, Depends, Header
from pydantic import BaseModel
from sqlalchemy.orm import Session
import uuid

from .db import get_db
from . import models

router = APIRouter()

class TempUserCreate(BaseModel):
    username: str

@router.post("/temp")
def create_temp_user(payload: TempUserCreate, db: Session = Depends(get_db)):
    token = str(uuid.uuid4())
    user = models.User(
        username=payload.username,
        token=token,
        global_instructions=""
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": token, "user_id": str(user.id), "username": user.username}

def get_user_from_token_db(authorization: str, db: Session) -> models.User:
    token = authorization.replace("Bearer ", "")
    user = db.query(models.User).filter_by(token=token).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user
Now all the other routers should import get_user_from_token_db and call it.
2. Background worker (for ingestion + audio)
Right now ingestion was synchronous. Let’s offload to a simple worker using Redis or even a dumb “polling” table.
Option A: simplest — status table + worker loop
Create a table:
CREATE TABLE jobs (
  id UUID PRIMARY KEY,
  type TEXT NOT NULL, -- 'ingest_file' | 'transcribe_audio'
  payload JSONB NOT NULL,
  status TEXT DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT now()
);
worker/worker.py
import time
import json
from sqlalchemy.orm import sessionmaker
from app.db import engine
from app import models
from app.ingest import ingest_file
from app.azure_client import azure_transcribe_audio
from pathlib import Path

SessionLocal = sessionmaker(bind=engine)

def main():
    while True:
        db = SessionLocal()
        job = db.execute("SELECT * FROM jobs WHERE status='pending' ORDER BY created_at LIMIT 1;").first()
        if not job:
            db.close()
            time.sleep(2)
            continue

        job_id = job.id
        job_type = job.type
        payload = job.payload
        db.execute("UPDATE jobs SET status='running' WHERE id=:id", {"id": job_id})
        db.commit()

        try:
            if job_type == "ingest_file":
                file_id = payload["file_id"]
                file_row = db.query(models.File).filter_by(id=file_id).first()
                ingest_file(file_row, db)

            elif job_type == "transcribe_audio":
                path = Path(payload["path"])
                audio_bytes = path.read_bytes()
                text = db.loop.run_until_complete(azure_transcribe_audio(audio_bytes, path.name))  # or make sync wrapper
                # create transcript file row and ingest
                # ...
            db.execute("UPDATE jobs SET status='done' WHERE id=:id", {"id": job_id})
            db.commit()
        except Exception as e:
            db.execute("UPDATE jobs SET status='failed' WHERE id=:id", {"id": job_id})
            db.commit()
        finally:
            db.close()

if __name__ == "__main__":
    main()
Then in your upload endpoint you just insert a job:
db.execute(
  "INSERT INTO jobs (id, type, payload) VALUES (:id, :type, :payload)",
  {"id": uuid.uuid4(), "type": "ingest_file", "payload": json.dumps({"file_id": str(file_id)})}
)
db.commit()
If you prefer Celery/RQ later, the shape is the same.
3. Real local embeddings
Right now we did:
def embed_local(text): return [0.0] * 384
Let’s turn that into “call another container” (HTTP) that runs a sentence-transformers model.
Run a simple embedding server container
You can run something like this (pseudo-FastAPI):
# embeddings/app.py
from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

app = FastAPI()
model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

class EmbedRequest(BaseModel):
    text: str

@app.post("/embed")
def embed(req: EmbedRequest):
    vec = model.encode(req.text).tolist()
    return {"embedding": vec}
Expose it on http://embeddings:8001.
Update WizSearch backend to call it
# app/vector.py
import httpx
EMBED_URL = "http://embeddings:8001/embed"

def embed_local(text: str) -> list[float]:
    with httpx.Client(timeout=30) as client:
        r = client.post(EMBED_URL, json={"text": text})
        r.raise_for_status()
        return r.json()["embedding"]
Now your vectors in Qdrant are real and your RAG will actually retrieve relevant chunks.
Add the embedding service to docker-compose.yml:
  embeddings:
    build: ./embeddings
    ports:
      - "8001:8001"
4. Run logs (so UI can show “used these docs”)
Users love to see why the model answered that way. Let’s add a tiny table:
CREATE TABLE chat_runs (
  id UUID PRIMARY KEY,
  session_id UUID REFERENCES sessions(id),
  user_message TEXT,
  assistant_message TEXT,
  used_chunks JSONB,
  created_at TIMESTAMP DEFAULT now()
);
Then in app/chat.py, after rag.retrieve(...):
used = [{"text": c["text"], "file_id": c["file_id"]} for c in contexts]
# after Azure returns:
run = models.ChatRun(
    session_id=session.id,
    user_message=req.message,
    assistant_message=assistant,
    used_chunks=used
)
db.add(run)
db.commit()
Add an endpoint:
@router.get("/sessions/{session_id}/runs")
def list_runs(session_id: str, authorization: str = Header(...), db: Session = Depends(get_db)):
    user = get_user_from_token_db(authorization, db)
    # optional: check session belongs to user's project
    runs = db.query(models.ChatRun).filter_by(session_id=session_id).order_by(models.ChatRun.created_at.desc()).all()
    return [
      {
        "id": str(r.id),
        "user_message": r.user_message,
        "assistant_message": r.assistant_message,
        "used_chunks": r.used_chunks,
        "created_at": r.created_at.isoformat()
      } for r in runs
    ]
Frontend can show a little “Sources” panel under each assistant message using this.
5. Tag/color update endpoints
Right now we can upload files but not change their tags/colors from the UI. Add:
# app/files.py
from pydantic import BaseModel

class FileUpdate(BaseModel):
    tags: list[str] | None = None
    color: str | None = None

@router.patch("/files/{file_id}")
def update_file(
    file_id: str,
    payload: FileUpdate,
    authorization: str = Header(...),
    db: Session = Depends(get_db)
):
    user = get_user_from_token_db(authorization, db)
    f = db.query(models.File).filter_by(id=file_id).first()
    if not f:
        raise HTTPException(404)
    # check ownership
    project = db.query(models.Project).filter_by(id=f.project_id, user_id=user.id).first()
    if not project:
        raise HTTPException(403)

    if payload.tags is not None:
        f.tags = payload.tags
    if payload.color is not None:
        f.color = payload.color

    db.add(f)
    db.commit()
    return {"status": "ok"}
Frontend can now let users click a tag chip → edit → PATCH.
6. Error handling / nice responses
Right now, any Azure failure will just raise. Wrap Azure calls:
from fastapi import HTTPException

async def safe_azure_chat(...):
    try:
        return await azure_chat(...)
    except Exception as e:
        raise HTTPException(status_code=502, detail="Azure LLM call failed")
Chat endpoint returns:
{
  "answer": null,
  "error": "Azure LLM call failed"
}
Frontend can show a toast.
7. Updated docker-compose (now with embeddings + worker)
version: "3.8"
services:
  api:
    build: ./backend
    env_file: .env
    ports: ["8000:8000"]
    depends_on: [db, qdrant, embeddings]
    volumes:
      - ./data/uploads:/data/uploads
      - ./data/exports:/data/exports

  worker:
    build: ./backend
    command: ["python", "-m", worker.worker"]
    env_file: .env
    depends_on: [db, qdrant, embeddings]
    volumes:
      - ./data/uploads:/data/uploads

  embeddings:
    build: ./embeddings
    ports: ["8001:8001"]

  db:
    image: postgres:15
    environment:
      POSTGRES_USER: wiz
      POSTGRES_PASSWORD: wiz
      POSTGRES_DB: wizsearch
    ports: ["5432:5432"]

  qdrant:
    image: qdrant/qdrant
    ports: ["6333:6333"]

  frontend:
    build: ./frontend
    ports: ["3000:3000"]
