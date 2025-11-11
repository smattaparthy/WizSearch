
1. **FastAPI backend skeleton** with all WizSearch endpoints as stubs, wired to Azure + local RAG hooks.
2. **React data layer** (simple fetch hooks) that matches those endpoints.

This will let your team build feature-by-feature without rethinking routes.

I’ll show it as if your repo is:

```text
wizsearch/
  backend/
    app/
      main.py
      auth.py
      projects.py
      sessions.py
      chat.py
      files.py
      audio.py
      export.py
      azure_client.py
      rag.py
      db.py
  frontend/
    src/
      api/
      components/
      pages/
```

Let’s go.

---

## 1. Backend – FastAPI skeleton

### `app/main.py`

```python
from fastapi import FastAPI
from app import auth, projects, sessions, chat, files, audio, export

app = FastAPI(title="WizSearch API")

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(projects.router, prefix="/projects", tags=["projects"])
app.include_router(sessions.router, prefix="/sessions", tags=["sessions"])
app.include_router(chat.router, tags=["chat"])
app.include_router(files.router, tags=["files"])
app.include_router(audio.router, tags=["audio"])
app.include_router(export.router, tags=["export"])
```

---

### `app/auth.py` (temp users)

```python
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import uuid

router = APIRouter()

TEMP_USERS = {}  # token -> user dict

class TempUserCreate(BaseModel):
    username: str

@router.post("/temp")
def create_temp_user(payload: TempUserCreate):
    token = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    TEMP_USERS[token] = {
        "id": user_id,
        "username": payload.username,
        "global_instructions": ""
    }
    return {"token": token, "user_id": user_id, "username": payload.username}

def get_user_from_token(token: str):
    user = TEMP_USERS.get(token)
    if not user:
        raise HTTPException(401, "Invalid token")
    return user
```

(When you move to Postgres, you just rewrite `get_user_from_token`.)

---

### `app/azure_client.py`

```python
import os
import httpx

AZURE_ENDPOINT = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/")
AZURE_KEY = os.environ["AZURE_OPENAI_API_KEY"]
AZURE_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2025-02-01-preview")

DEPLOY_CHAT = os.environ.get("AZURE_DEPLOYMENT_CHAT", "gpt-5-mini")
DEPLOY_REASONING = os.environ.get("AZURE_DEPLOYMENT_REASONING", "gpt-5")
DEPLOY_AUDIO = os.environ.get("AZURE_DEPLOYMENT_AUDIO", "gpt-4o-transcribe-diarize")

async def azure_chat(messages: list, *, reasoning: bool = False, temperature: float = 0.4) -> str:
    deployment = DEPLOY_REASONING if reasoning else DEPLOY_CHAT
    url = f"{AZURE_ENDPOINT}/openai/deployments/{deployment}/chat/completions?api-version={AZURE_API_VERSION}"
    headers = {"api-key": AZURE_KEY}
    payload = {
        "messages": messages,
        "temperature": temperature,
        "stream": False
    }
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, headers=headers, json=payload)
        r.raise_for_status()
        data = r.json()
    return data["choices"][0]["message"]["content"]

async def azure_transcribe_audio(audio_bytes: bytes, filename: str) -> str:
    url = f"{AZURE_ENDPOINT}/openai/deployments/{DEPLOY_AUDIO}/audio/transcriptions?api-version={AZURE_API_VERSION}"
    headers = {"api-key": AZURE_KEY}
    files = {"file": (filename, audio_bytes)}
    async with httpx.AsyncClient(timeout=600) as client:
        r = await client.post(url, headers=headers, files=files)
        r.raise_for_status()
        data = r.json()
    return data.get("text", "")
```

---

### `app/projects.py`

```python
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
import uuid
from app.auth import get_user_from_token

router = APIRouter()

PROJECTS = {}  # project_id -> dict

class ProjectCreate(BaseModel):
    name: str
    project_instructions: str = ""

@router.post("/")
def create_project(payload: ProjectCreate, authorization: str = Header(...)):
    user = get_user_from_token(authorization.replace("Bearer ", ""))
    project_id = str(uuid.uuid4())
    PROJECTS[project_id] = {
        "id": project_id,
        "user_id": user["id"],
        "name": payload.name,
        "project_instructions": payload.project_instructions,
    }
    return PROJECTS[project_id]

@router.get("/")
def list_projects(authorization: str = Header(...)):
    user = get_user_from_token(authorization.replace("Bearer ", ""))
    return [p for p in PROJECTS.values() if p["user_id"] == user["id"]]

@router.get("/{project_id}")
def get_project(project_id: str, authorization: str = Header(...)):
    get_user_from_token(authorization.replace("Bearer ", ""))
    project = PROJECTS.get(project_id)
    if not project:
        raise HTTPException(404)
    return project
```

(We’re doing in-memory for MVP; swap to DB later.)

---

### `app/sessions.py`

```python
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
import uuid
from app.auth import get_user_from_token
from app.projects import PROJECTS

router = APIRouter()

SESSIONS = {}  # session_id -> dict
MESSAGES = {}  # session_id -> list of messages

class SessionCreate(BaseModel):
    project_id: str
    title: str = "New session"

@router.post("/")
def create_session(payload: SessionCreate, authorization: str = Header(...)):
    get_user_from_token(authorization.replace("Bearer ", ""))
    if payload.project_id not in PROJECTS:
        raise HTTPException(404, "project not found")
    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {
      "id": session_id,
      "project_id": payload.project_id,
      "title": payload.title
    }
    MESSAGES[session_id] = []
    return SESSIONS[session_id]

@router.get("/{session_id}")
def get_session(session_id: str, authorization: str = Header(...)):
    get_user_from_token(authorization.replace("Bearer ", ""))
    return {
        "session": SESSIONS.get(session_id),
        "messages": MESSAGES.get(session_id, [])
    }
```

---

### `app/rag.py` (stub)

```python
# this will talk to qdrant/chroma in real build
def retrieve(project_id: str, query: str, tags: list[str] | None = None, top_k: int = 5):
    # return list of objects with .text
    # for now return empty
    return []
```

---

### `app/chat.py`

```python
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from app.auth import get_user_from_token
from app.sessions import SESSIONS, MESSAGES
from app.projects import PROJECTS
from app.azure_client import azure_chat
from app import rag

router = APIRouter()

class ChatRequest(BaseModel):
    session_id: str
    message: str
    use_reasoning: bool = False
    tags: list[str] | None = None

@router.post("/chat")
async def chat(req: ChatRequest, authorization: str = Header(...)):
    user = get_user_from_token(authorization.replace("Bearer ", ""))
    session = SESSIONS.get(req.session_id)
    if not session:
        raise HTTPException(404, "session not found")
    project = PROJECTS.get(session["project_id"])
    if not project:
        raise HTTPException(404, "project not found")

    history = MESSAGES.get(req.session_id, [])

    contexts = rag.retrieve(project_id=project["id"], query=req.message, tags=req.tags)

    messages = [
        {"role": "system", "content": "You are WizSearch, an AI that uses project docs."},
    ]
    if user.get("global_instructions"):
        messages.append({"role": "system", "content": user["global_instructions"]})
    if project.get("project_instructions"):
        messages.append({"role": "system", "content": project["project_instructions"]})

    # history
    for m in history:
        messages.append({"role": m["role"], "content": m["content"]})

    if contexts:
        context_text = "\n\n".join([c["text"] for c in contexts])
        messages.append({"role": "system", "content": f"Relevant docs:\n{context_text}"})

    messages.append({"role": "user", "content": req.message})

    assistant = await azure_chat(messages, reasoning=req.use_reasoning)

    # persist
    history.append({"role": "user", "content": req.message})
    history.append({"role": "assistant", "content": assistant})
    MESSAGES[req.session_id] = history

    return {"answer": assistant}
```

(You’ll replace in-memory structures with DB calls.)

---

## 2. Frontend – React data layer

Let’s make super simple fetch wrappers that always send the token.

### `src/api/client.ts`

```ts
const API_URL = "http://localhost:8000";

export const api = {
  async get(path: string, token: string) {
    const res = await fetch(`${API_URL}${path}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.json();
  },
  async post(path: string, token: string, body: any) {
    const res = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
    return res.json();
  },
  async upload(path: string, token: string, formData: FormData) {
    const res = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: formData,
    });
    return res.json();
  },
};
```

### Temp user creation

```ts
export async function createTempUser(username: string) {
  const res = await fetch("http://localhost:8000/auth/temp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username }),
  });
  return res.json(); // {token, user_id, username}
}
```

Store `token` in `localStorage`.

### Fetch projects

```ts
export async function getProjects(token: string) {
  return api.get("/projects", token);
}
```

### Create session

```ts
export async function createSession(token: string, projectId: string) {
  return api.post("/sessions", token, {
    project_id: projectId,
    title: "New session",
  });
}
```

### Chat

```ts
export async function sendChat(
  token: string,
  sessionId: string,
  message: string,
  useReasoning: boolean,
  tags: string[]
) {
  return api.post("/chat", token, {
    session_id: sessionId,
    message,
    use_reasoning: useReasoning,
    tags,
  });
}
```

Now your React components can call these in `useEffect` and `onSubmit`.

---

## 3. What’s next after this

* Swap the in-memory dicts for real Postgres calls (SQLAlchemy or Prisma for Python).
* Implement the real ingestion (pdf → text → embed → qdrant).
* Implement `/projects/{id}/export`.

But with the stubs above, WizSearch is now a real API shape + matching frontend hooks, not just a design. You can plug it straight into your React UI from the previous step.
