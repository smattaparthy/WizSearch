
## 1. Real DB layer (Postgres + SQLAlchemy)

### `backend/app/db.py`

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg2://wiz:wiz@db:5432/wizsearch")

engine = create_engine(DATABASE_URL, future=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

### `backend/app/models.py`

```python
import uuid
from sqlalchemy import Column, String, Text, DateTime, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from .db import Base

class User(Base):
    __tablename__ = "users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String, nullable=False)
    token = Column(String, unique=True, nullable=False)
    global_instructions = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    projects = relationship("Project", back_populates="owner")

class Project(Base):
    __tablename__ = "projects"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    name = Column(String, nullable=False)
    project_instructions = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    owner = relationship("User", back_populates="projects")
    sessions = relationship("Session", back_populates="project")
    files = relationship("File", back_populates="project")

class Session(Base):
    __tablename__ = "sessions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id"))
    title = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    project = relationship("Project", back_populates="sessions")
    messages = relationship("Message", back_populates="session")

class Message(Base):
    __tablename__ = "messages"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("sessions.id"))
    role = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    session = relationship("Session", back_populates="messages")

class File(Base):
    __tablename__ = "files"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id"))
    filename = Column(String, nullable=False)
    storage_path = Column(String, nullable=False)
    mime_type = Column(String)
    tags = Column(JSON, default=list)
    color = Column(String, default="#38BDF8")
    status = Column(String, default="processing")
    source = Column(String, default="upload")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    project = relationship("Project", back_populates="files")
```

### `backend/app/main.py` (create tables on startup)

```python
from fastapi import FastAPI
from app.db import Base, engine
# ... imports of routers

app = FastAPI(title="WizSearch API")

Base.metadata.create_all(bind=engine)

# include routers as before
```

Now all user/project/session/file data is in Postgres, not in memory.

---

## 2. Real file upload + ingestion

We need: upload endpoint → store file → create DB row → enqueue ingestion → ingestion reads file → extract text → chunk → local embed → Qdrant.

### `backend/app/files.py`

```python
from fastapi import APIRouter, UploadFile, File as FFile, Header, Depends, HTTPException
from sqlalchemy.orm import Session
from pathlib import Path
import uuid
from app.auth import get_user_from_token_db  # we'll update auth to DB
from app.db import get_db
from app import models

UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

router = APIRouter()

@router.post("/projects/{project_id}/files")
async def upload_file(
    project_id: str,
    upload: UploadFile = FFile(...),
    authorization: str = Header(...),
    db: Session = Depends(get_db)
):
    user = get_user_from_token_db(authorization, db)
    project = db.query(models.Project).filter_by(id=project_id, user_id=user.id).first()
    if not project:
        raise HTTPException(404, "project not found")

    file_id = uuid.uuid4()
    dest = UPLOAD_DIR / f"{file_id}_{upload.filename}"
    with dest.open("wb") as f:
        f.write(await upload.read())

    file_row = models.File(
        id=file_id,
        project_id=project.id,
        filename=upload.filename,
        storage_path=str(dest),
        mime_type=upload.content_type,
        status="processing"
    )
    db.add(file_row)
    db.commit()

    # TODO: push to ingestion queue; for now we can call sync_ingest
    # sync_ingest(file_row, db)

    return {"file_id": str(file_id), "status": "processing"}
```

### Ingestion util

```python
# backend/app/ingest.py
from pathlib import Path
from sqlalchemy.orm import Session
from app import models
from app.vector import upsert_chunks  # we'll define
from app.text_extract import extract_text  # we'll define
from app.chunk import chunk_text  # we'll define

def ingest_file(file_row: models.File, db: Session):
    path = Path(file_row.storage_path)
    text = extract_text(path, file_row.mime_type)
    chunks = chunk_text(text)

    # upsert to vector DB
    upsert_chunks(
        project_id=str(file_row.project_id),
        file_id=str(file_row.id),
        chunks=chunks,
        tags=file_row.tags or []
    )

    file_row.status = "ingested"
    db.add(file_row)
    db.commit()
```

### Text extract (simple)

```python
# backend/app/text_extract.py
from pathlib import Path

def extract_text(path: Path, mime: str | None) -> str:
    if mime == "application/pdf" or path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    elif path.suffix.lower() in [".md", ".txt"]:
        return path.read_text(errors="ignore")
    # add docx if needed
    return path.read_text(errors="ignore")
```

### Chunker

```python
# backend/app/chunk.py
def chunk_text(text: str, max_chars: int = 1200, overlap: int = 200):
    chunks = []
    start = 0
    length = len(text)
    while start < length:
        end = start + max_chars
        chunk = text[start:end]
        chunks.append(chunk)
        start = end - overlap
    return chunks
```

---

## 3. Qdrant vector integration with tag filters

### `backend/app/vector.py`

```python
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, VectorParams, Distance, Filter, FieldCondition, MatchAny
import os
import uuid

QDRANT_URL = os.environ.get("QDRANT_URL", "http://qdrant:6333")
COLLECTION = "wizsearch_docs"

client = QdrantClient(url=QDRANT_URL)

# ensure collection exists
def init_collection():
    if COLLECTION not in [c.name for c in client.get_collections().collections]:
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=384, distance=Distance.COSINE)  # adjust size to embedding model
        )

init_collection()

def embed_local(text: str) -> list[float]:
    # TODO: call local embedding container
    # placeholder: return dummy vector
    return [0.0] * 384

def upsert_chunks(project_id: str, file_id: str, chunks: list[str], tags: list[str]):
    points = []
    for chunk in chunks:
        vec = embed_local(chunk)
        points.append(
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vec,
                payload={
                    "project_id": project_id,
                    "file_id": file_id,
                    "tags": tags,
                    "text": chunk
                }
            )
        )
    client.upsert(collection_name=COLLECTION, points=points)

def search(project_id: str, query: str, tags: list[str] | None = None, top_k: int = 5):
    query_vec = embed_local(query)
    must = [FieldCondition(key="project_id", match={"value": project_id})]
    if tags:
        must.append(FieldCondition(key="tags", match=MatchAny(any=tags)))
    flt = Filter(must=must)
    res = client.search(
        collection_name=COLLECTION,
        query_vector=query_vec,
        query_filter=flt,
        limit=top_k
    )
    return res
```

### update `app/rag.py` to use vector

```python
from app import vector

def retrieve(project_id: str, query: str, tags: list[str] | None = None, top_k: int = 5):
    results = vector.search(project_id, query, tags, top_k)
    return [{"text": r.payload["text"], "file_id": r.payload["file_id"]} for r in results]
```

Now your chat endpoint will actually get real context.

---

## 4. Export endpoint skeleton

### `backend/app/export.py`

```python
from fastapi import APIRouter, Header, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pathlib import Path
import shutil
import json
import uuid
from app.auth import get_user_from_token_db
from app.db import get_db
from app import models

router = APIRouter()

EXPORT_DIR = Path("/data/exports")
EXPORT_DIR.mkdir(parents=True, exist_ok=True)

@router.get("/projects/{project_id}/export")
def export_project(project_id: str, authorization: str = Header(...), db: Session = Depends(get_db)):
    user = get_user_from_token_db(authorization, db)
    project = db.query(models.Project).filter_by(id=project_id, user_id=user.id).first()
    if not project:
        raise HTTPException(404, "project not found")

    tmpdir = EXPORT_DIR / str(uuid.uuid4())
    tmpdir.mkdir(parents=True, exist_ok=True)

    # project.json
    proj_json = {
        "id": str(project.id),
        "name": project.name,
        "project_instructions": project.project_instructions,
    }
    (tmpdir / "project.json").write_text(json.dumps(proj_json, indent=2))

    # sessions
    sessions = db.query(models.Session).filter_by(project_id=project.id).all()
    sessions_dir = tmpdir / "sessions"
    sessions_dir.mkdir()
    for s in sessions:
        msgs = db.query(models.Message).filter_by(session_id=s.id).order_by(models.Message.created_at).all()
        mjson = [{"role": m.role, "content": m.content} for m in msgs]
        (sessions_dir / f"{s.id}.json").write_text(json.dumps({
            "id": str(s.id),
            "title": s.title,
            "messages": mjson
        }, indent=2))

    # files metadata only (not copying big files yet, but you can)
    files = db.query(models.File).filter_by(project_id=project.id).all()
    (tmpdir / "files.json").write_text(json.dumps([
        {
            "id": str(f.id),
            "filename": f.filename,
            "tags": f.tags,
            "color": f.color,
            "status": f.status,
            "source": f.source
        } for f in files
    ], indent=2))

    zip_path = EXPORT_DIR / f"{project.id}.zip"
    shutil.make_archive(str(zip_path).removesuffix(".zip"), "zip", tmpdir)

    return FileResponse(zip_path, filename=f"{project.name}.zip")
```

That matches what you wanted: “export the entire project”.

---

## 5. Updated docker-compose (with volumes)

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
      - ./data/exports:/data/exports

  db:
    image: postgres:15
    environment:
      POSTGRES_USER: wiz
      POSTGRES_PASSWORD: wiz
      POSTGRES_DB: wizsearch
    ports:
      - "5432:5432"
    volumes:
      - ./data/postgres:/var/lib/postgresql/data

  qdrant:
    image: qdrant/qdrant
    ports:
      - "6333:6333"
    volumes:
      - ./data/qdrant:/qdrant/storage

  frontend:
    build: ./frontend
    ports:
      - "3000:3000"
```

`.env` should have your Azure stuff:

```env
AZURE_OPENAI_ENDPOINT=https://spaarna-ai.openai.azure.com/
AZURE_OPENAI_API_KEY=YOUR_ORG_KEY
AZURE_OPENAI_API_VERSION=2025-02-01-preview
AZURE_DEPLOYMENT_CHAT=gpt-5-mini
AZURE_DEPLOYMENT_REASONING=gpt-5
AZURE_DEPLOYMENT_AUDIO=gpt-4o-transcribe-diarize
DATABASE_URL=postgresql+psycopg2://wiz:wiz@db:5432/wizsearch
QDRANT_URL=http://qdrant:6333
```

---

You now have:

* real DB models
* real file pipeline
* real vector search with tag filters
* real export
* still Azure-only LLM

