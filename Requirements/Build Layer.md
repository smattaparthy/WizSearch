Nice—WizSearch is basically feature-complete for an MVP, so now we can make it civilized for a team: reusable project templates, better session management, sharing (light), and deployment/ops so it doesn’t collapse when someone `docker compose up`’s it on Friday.

I’ll keep building forward.

---

## 1. Project Templates (Research / Eng / Ops)

You already have project-level instructions. Let’s formalize it so users don’t have to type the same thing 20 times.

### 1.1 Backend: expose templates

```python
# app/templates.py
from fastapi import APIRouter

router = APIRouter()

TEMPLATES = [
    {
        "id": "research",
        "name": "Research space",
        "project_instructions": (
            "You are helping with research. Prefer summarization, source listing, and chronological ordering. "
            "When user mentions tags, retrieve only those documents."
        ),
        "default_tags": ["research", "summary"],
    },
    {
        "id": "engineering",
        "name": "Engineering / Architecture",
        "project_instructions": (
            "You are documenting and explaining software architecture. Prefer documents tagged 'architecture'. "
            "Use bullet points and code blocks when needed."
        ),
        "default_tags": ["architecture", "ops"],
    },
    {
        "id": "ops",
        "name": "Operations / SOPs",
        "project_instructions": (
            "You are answering using internal SOPs. Prefer latest documents. Always mention if a document was older."
        ),
        "default_tags": ["ops", "sop"],
    },
]

@router.get("/project-templates")
def list_templates():
    return TEMPLATES
```

Add to `main.py`:

```python
from app import templates
app.include_router(templates.router, tags=["templates"])
```

### 1.2 Frontend: pick template on “New Project”

In your `ProjectSidebar`, instead of `prompt()`, open a small modal that first fetches `/project-templates` and lets the user pick one.

Then call `POST /projects` with:

```json
{
  "name": "My ops space",
  "project_instructions": "<from template>"
}
```

Optionally, create a starter session right away.

This gets you repeatable project setups.

---

## 2. Better Session Management

Right now we create a fresh session every time. Let’s let the user see/choose sessions inside a project.

### 2.1 Backend: list sessions by project

```python
# app/sessions.py
@router.get("/projects/{project_id}/sessions")
def list_project_sessions(
    project_id: str,
    project=Depends(ensure_project_owner),  # from deps
    db: Session = Depends(get_db)
):
    sessions = db.query(models.Session).filter_by(project_id=project.id).order_by(models.Session.created_at.desc()).all()
    return [
        {"id": str(s.id), "title": s.title, "created_at": s.created_at.isoformat()}
        for s in sessions
    ]
```

### 2.2 Frontend: session list in Chat panel

Left side: resources. Right/top of chat: small horizontal session list:

```tsx
{sessions.map(s => (
  <button
    key={s.id}
    onClick={() => setActiveSessionId(s.id)}
    className={s.id === activeSessionId ? "bg-white/10" : "bg-transparent"}
  >
    {s.title}
  </button>
))}
<button onClick={createSession}>+ Session</button>
```

When user switches session:

* fetch messages for that session (`GET /sessions/{id}`)
* keep tags/reasoning toggle the same

This makes WizSearch much closer to Claude’s “multiple threads under a project.”

---

## 3. Lightweight Sharing (same org)

You said single org-level Azure key. We can safely let multiple users see the same project, as long as it’s inside WizSearch.

### 3.1 New table

```sql
CREATE TABLE project_members (
  project_id UUID REFERENCES projects(id),
  user_id UUID REFERENCES users(id),
  role TEXT DEFAULT 'viewer', -- owner | editor | viewer
  PRIMARY KEY (project_id, user_id)
);
```

### 3.2 Adjust auth checks

In `ensure_project_owner`, add another helper:

```python
def ensure_project_member(
    project_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = (
        db.query(models.Project)
        .filter(models.Project.id == project_id)
        .first()
    )
    if not project:
        raise HTTPException(404, "project not found")

    if project.user_id == user.id:
        return project

    member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project_id, user_id=user.id)
        .first()
    )
    if not member:
        raise HTTPException(403, "not a member")
    return project
```

Then for read endpoints use `ensure_project_member`, for writes use `ensure_project_owner`.

### 3.3 Add endpoint to invite user by username

```python
@router.post("/projects/{project_id}/members")
def add_member(project_id: str, payload: MemberAdd, user=Depends(get_current_user), db=Depends(get_db)):
    # project owner only
    project = db.query(models.Project).filter_by(id=project_id, user_id=user.id).first()
    if not project:
        raise HTTPException(403)
    target = db.query(models.User).filter_by(username=payload.username).first()
    if not target:
        raise HTTPException(404, "user not found")
    db.add(models.ProjectMember(project_id=project.id, user_id=target.id, role="editor"))
    db.commit()
    return {"status": "ok"}
```

Frontend: a little “Share” button in project header → ask for username → POST.

That way different temp users can test collaboration.

---

## 4. Deployability / Environments

Let’s make it actually deployable without editing code every time.

### 4.1 Split envs

Create:

* `.env.dev` – local docker (what we have)
* `.env.prod` – prod host (same vars, different URLs)

Make the backend load `ENV` var and pick appropriate `.env`.

### 4.2 Nginx reverse-proxy (optional but nice)

Add an nginx container in `docker-compose` to serve React and reverse-proxy `/api` to FastAPI.

```yaml
  nginx:
    image: nginx:alpine
    volumes:
      - ./deploy/nginx.conf:/etc/nginx/nginx.conf:ro
    ports:
      - "80:80"
    depends_on:
      - api
      - frontend
```

`nginx.conf` routes `/api` → `api:8000`, `/` → frontend. This cleans CORS headaches.

### 4.3 CORS

In FastAPI:

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten later
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

Now React can call API without browser crying.

---

## 5. Observability-lite

Just enough to debug user complaints.

### 5.1 Store Azure call duration

Add columns to `chat_runs`:

```sql
ALTER TABLE chat_runs ADD COLUMN azure_duration_ms INT;
```

In `/chat`:

```python
start = time.time()
assistant = await azure_chat(...)
dur = int((time.time() - start) * 1000)
# save dur on chat run
```

Frontend can show “LLM: 1.3s” under assistant messages. That’s a nice pro touch.

### 5.2 Store RAG count

Also store how many chunks you retrieved. If someone says “it didn’t use my doc,” you can see it retrieved 0.

---

## 6. Make the UI friendlier (micro-polish)

Now that we have project templates and session lists, add:

1. **Empty states**:

   * No projects → “Create your first project” button in center
   * No files → “Upload docs to improve answers”
   * No messages → “Start a chat in this project”

2. **Badges**:

   * In files list: show tag chips
   * In chat: show active tags (the ones sent to backend)

3. **Status banner**:

   * If `/health/deps` is degraded → show `<div className="bg-yellow-500/10 text-yellow-200 text-xs px-3 py-2">Vector/RAG may be partially unavailable. Answers may be less specific.</div>`

This moves it from “engineer tool” to “app.”

---

## 7. Final checklist to actually run this MVP

Here’s the order you can hand to your team:

1. **Backend**

   * `poetry install` / `pip install -r requirements.txt`
   * `alembic upgrade head`
   * `uvicorn app.main:app --reload`
2. **Infra**

   * `docker compose up db qdrant embeddings`
3. **Frontend**

   * `npm install`
   * `npm run dev`
4. **Seed**

   * `python scripts/seed.py`
5. **Test**

   * `pytest tests/`

At that point you can open the browser, create a project, upload, chat, export, and view admin config.

---

Next logical layer after this (if you’re still in the mood to keep evolving it) would be:

* **content-type aware viewers** (PDF, Markdown rendered, audio transcript viewer)
* **per-project default tags** (auto-apply tag on upload)
* **LLM cost logging per user/project** (since Azure is shared)
* **queue monitoring UI** (to see long audio jobs)

…but what you have now is a pretty complete, Azure-backed, local-RAG “Claude Projects but self-hosted” called WizSearch.
