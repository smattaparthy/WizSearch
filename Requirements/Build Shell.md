Cool, onward into the front-end trenches 🛠️. You’ve got the backend bones; now we make WizSearch actually usable: wire React to the API, add the panels we designed, and handle the slightly annoying parts (file upload progress, tag editing, choosing “reasoning,” showing sources).

I’ll give you a concrete “what to build” in React + how each talks to your FastAPI.

---

## 1. App shell & routing

You don’t need a big router yet — this can be a single-page layout that pulls the active project from state.

```tsx
// src/App.tsx
import { useEffect, useState } from "react";
import { ProjectSidebar } from "./components/ProjectSidebar";
import { ResourcePanel } from "./components/ResourcePanel";
import { ChatPanel } from "./components/ChatPanel";
import { getProjects } from "./api/projects";

export default function App() {
  const [token, setToken] = useState<string | null>(null);
  const [projects, setProjects] = useState<any[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);

  // bootstrap: create temp user if no token
  useEffect(() => {
    const t = localStorage.getItem("wiz_token");
    if (!t) {
      // call /auth/temp
      fetch("http://localhost:8000/auth/temp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: "demo" }),
      })
        .then((r) => r.json())
        .then((data) => {
          localStorage.setItem("wiz_token", data.token);
          setToken(data.token);
        });
    } else {
      setToken(t);
    }
  }, []);

  // load projects
  useEffect(() => {
    if (!token) return;
    getProjects(token).then((res) => {
      setProjects(res);
      if (res.length && !activeProjectId) setActiveProjectId(res[0].id);
    });
  }, [token]);

  return (
    <div className="flex h-screen bg-slate-950 text-white">
      <ProjectSidebar
        token={token}
        projects={projects}
        activeProjectId={activeProjectId}
        onSelect={setActiveProjectId}
      />
      {activeProjectId && (
        <div className="flex flex-1 gap-4 p-4">
          <ResourcePanel token={token!} projectId={activeProjectId} />
          <ChatPanel token={token!} projectId={activeProjectId} />
        </div>
      )}
    </div>
  );
}
```

That’s your skeleton.

---

## 2. Project sidebar

Calls `GET /projects`, lets you create one with `POST /projects`.

```tsx
// src/components/ProjectSidebar.tsx
export function ProjectSidebar({ token, projects, activeProjectId, onSelect }) {
  async function createProject() {
    const name = prompt("Project name?");
    if (!name || !token) return;
    const res = await fetch("http://localhost:8000/projects", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ name }),
    }).then((r) => r.json());
    // you can refetch projects in parent; skipping here
  }

  return (
    <div className="w-64 border-r border-white/5 bg-slate-950/40 flex flex-col">
      <div className="flex items-center justify-between p-3">
        <span className="text-sm font-semibold">Projects</span>
        <button
          onClick={createProject}
          className="text-xs bg-cyan-500/80 px-2 py-1 rounded"
        >
          + New
        </button>
      </div>
      <div className="flex-1 overflow-y-auto">
        {projects.map((p) => (
          <div
            key={p.id}
            onClick={() => onSelect(p.id)}
            className={`px-3 py-2 text-sm cursor-pointer ${
              p.id === activeProjectId ? "bg-white/5" : "hover:bg-white/5/40"
            }`}
          >
            {p.name}
          </div>
        ))}
      </div>
    </div>
  );
}
```

---

## 3. Resource panel (files, tags, upload)

This talks to:

* `GET /projects/{id}/files`
* `POST /projects/{id}/files`
* `PATCH /files/{id}` (to update tags/color)

```tsx
// src/components/ResourcePanel.tsx
import { useEffect, useState } from "react";

export function ResourcePanel({ token, projectId }) {
  const [files, setFiles] = useState<any[]>([]);

  async function loadFiles() {
    const res = await fetch(
      `http://localhost:8000/projects/${projectId}/files`,
      {
        headers: { Authorization: `Bearer ${token}` },
      }
    );
    const data = await res.json();
    setFiles(data);
  }

  useEffect(() => {
    loadFiles();
  }, [projectId]);

  async function uploadFile(e: React.ChangeEvent<HTMLInputElement>) {
    if (!e.target.files?.length) return;
    const form = new FormData();
    form.append("upload", e.target.files[0]);
    await fetch(`http://localhost:8000/projects/${projectId}/files`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: form,
    });
    loadFiles();
  }

  async function updateTags(fileId: string) {
    const val = prompt("Comma separated tags");
    if (val == null) return;
    const tags = val.split(",").map((t) => t.trim());
    await fetch(`http://localhost:8000/files/${fileId}`, {
      method: "PATCH",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ tags }),
    });
    loadFiles();
  }

  return (
    <div className="w-80 border-r border-white/5 pr-3 flex flex-col gap-3">
      <div>
        <label className="text-xs text-white/40">Upload file</label>
        <input
          type="file"
          onChange={uploadFile}
          className="block text-xs mt-1"
        />
      </div>
      <div className="text-xs text-white/40">Files</div>
      <div className="flex-1 overflow-y-auto flex flex-col gap-1">
        {files.map((f) => (
          <div
            key={f.id}
            className="flex items-center justify-between bg-white/5/20 rounded px-2 py-1.5"
          >
            <div className="flex items-center gap-2">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: f.color || "#38BDF8" }}
              />
              <span className="text-sm">{f.filename}</span>
            </div>
            <button
              onClick={() => updateTags(f.id)}
              className="text-[10px] text-cyan-200"
            >
              tags
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
```

That gives you a basic resource panel; you can add audio upload right below file upload, calling `/projects/{id}/audio`.

---

## 4. Chat panel with tag selector + reasoning toggle

We need:

* a current session (create one if none)
* messages
* chat input
* selector for tags (we can derive from files we fetched in `ResourcePanel`; but to keep it simple, we can refetch files here too)

```tsx
// src/components/ChatPanel.tsx
import { useEffect, useState } from "react";

export function ChatPanel({ token, projectId }) {
  const [session, setSession] = useState<any | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [input, setInput] = useState("");
  const [useReasoning, setUseReasoning] = useState(false);
  const [availableTags, setAvailableTags] = useState<string[]>([]);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);

  // ensure session
  useEffect(() => {
    async function ensureSession() {
      const res = await fetch("http://localhost:8000/sessions", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ project_id: projectId, title: "Default" }),
      });
      const data = await res.json();
      setSession(data);
      setMessages([]);
    }
    ensureSession();
    // load tags for this project
    fetch(`http://localhost:8000/projects/${projectId}/files`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((files) => {
        const tags = new Set<string>();
        files.forEach((f) => (f.tags || []).forEach((t: string) => tags.add(t)));
        setAvailableTags(Array.from(tags));
      });
  }, [projectId]);

  async function sendMessage() {
    if (!input.trim() || !session) return;
    const body = {
      session_id: session.id,
      message: input,
      use_reasoning: useReasoning,
      tags: selectedTags,
    };
    const res = await fetch("http://localhost:8000/chat", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    setMessages((prev) => [
      ...prev,
      { role: "user", content: input },
      { role: "assistant", content: data.answer },
    ]);
    setInput("");
  }

  function toggleTag(tag: string) {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
    );
  }

  return (
    <div className="flex-1 flex flex-col gap-3">
      <div className="flex gap-2 items-center">
        <label className="text-xs text-white/50">Use reasoning</label>
        <input
          type="checkbox"
          checked={useReasoning}
          onChange={(e) => setUseReasoning(e.target.checked)}
        />
        <div className="flex gap-1 flex-wrap">
          {availableTags.map((tag) => (
            <button
              key={tag}
              onClick={() => toggleTag(tag)}
              className={`text-[10px] px-2 py-1 rounded ${
                selectedTags.includes(tag)
                  ? "bg-cyan-500 text-slate-950"
                  : "bg-white/5 text-white/70"
              }`}
            >
              {tag}
            </button>
          ))}
        </div>
      </div>
      <div className="flex-1 bg-slate-900/40 border border-white/5 rounded-xl p-3 overflow-y-auto flex flex-col gap-2">
        {messages.map((m, i) => (
          <div
            key={i}
            className={`max-w-[70%] rounded-lg px-3 py-2 ${
              m.role === "user"
                ? "self-end bg-cyan-500/10 border border-cyan-500/40"
                : "self-start bg-white/5 border border-white/5"
            }`}
          >
            {m.content}
          </div>
        ))}
      </div>
      <div className="flex gap-2">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          className="flex-1 bg-slate-900/40 rounded-lg border border-white/10 p-2 text-sm"
          rows={2}
        />
        <button
          onClick={sendMessage}
          className="bg-cyan-500 hover:bg-cyan-400 text-slate-950 px-4 rounded-lg text-sm"
        >
          Send
        </button>
      </div>
    </div>
  );
}
```

Now you have the “reasoning” toggle actually sending `use_reasoning: true` to FastAPI, which switches to your Azure `gpt-5` deployment.

---

## 5. Show “sources used” (run logs)

We added a `chat_runs` table on the backend — in the UI, when you render assistant messages, you can fetch `/sessions/{id}/runs` and show a small footer.

Minimal version:

```tsx
// after sending message:
const runs = await fetch(`http://localhost:8000/sessions/${session.id}/runs`, {
  headers: { Authorization: `Bearer ${token}` }
}).then(r => r.json());
// match latest run to latest assistant message
```

Then render:

```tsx
{m.role === "assistant" && m.used_chunks && (
  <div className="mt-1 text-[10px] text-white/40">
    Used: {m.used_chunks.map(c => c.file_id).join(", ")}
  </div>
)}
```

(You’d merge run data into your message list.)

---

## 6. Export button in UI

In the project header (you can put a tiny header above Resource+Chat):

```tsx
<button
  onClick={() => {
    fetch(`http://localhost:8000/projects/${projectId}/export`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.blob())
      .then((blob) => {
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "wizsearch-project.zip";
        a.click();
      });
  }}
  className="text-xs bg-white/10 px-2 py-1 rounded"
>
  Export
</button>
```

That hooks right into the export endpoint we added.

---

## 7. What to do right after this

* Swap the hardcoded `http://localhost:8000` to an env-based config
* Add toasts/snackbars for errors (Azure fail, upload fail)
* Add a spinner in chat while Azure responds
* Add audio upload input next to file upload, calling `/projects/{id}/audio`

At this point the whole round-trip is there:

1. temp user
2. create project
3. upload doc
4. tag doc
5. chat with tags
6. use Azure for LLM
7. export

