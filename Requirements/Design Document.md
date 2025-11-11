
## 1. Layout (3-pane Claude-ish)

**Top-level structure (desktop):**

* **Left rail (fixed, 72–80px):** app logo (“WZ”), quick actions, user avatar.
* **Project sidebar (240–280px):** list of projects, search, “+ New Project”.
* **Main workspace (flex-1):** split vertically into:

  * top: project header (name, instructions button, export button)
  * main: two columns:

    * **Resource panel (280–320px):** files, tags, upload
    * **Chat panel (flex-1):** messages + input bar

So visually:

```text
[Left rail][Project list] | [Resources] [Chat]
```

This is familiar to users coming from Claude “Projects”.

**Mobile / narrow:** collapse project sidebar into a drawer, chat becomes full width, resources as a slide-out.

---

## 2. Visual language

### Colors

Go modern, low-contrast, Claude-adjacent:

* Background: `#0F172A` (slate-900) or just `#0F1115` if you want darker
* Surface: `#111827` / `#1F2937` (cards)
* Borders: `rgba(255,255,255,0.04)`
* Primary accent: `#38BDF8` (cyan-400) or `#6366F1` (indigo-500)
* Subtle text: `rgba(255,255,255,0.6)`
* Strong text: `#FFFFFF`

Color dots for files: just use a fixed palette:

* architecture → `#F97316`
* ops → `#22C55E`
* finance → `#E11D48`
* legal → `#6366F1`

That way you can render a tiny `w-2 h-2 rounded-full` before the filename.

### Typography

* Root: `font-sans`, 14–15px base
* Project titles: 16–18px, semibold
* Chat messages: 14px, relaxed leading
* Labels/chips: 12px uppercase, tracking-widest, 60% opacity

---

## 3. Key Screens / Components

### 3.1 Left rail

* Logo at top: small rounded square with “WZ”
* Icon buttons: Home, Projects, Settings
* Avatar at bottom
* Classes: `flex flex-col h-screen w-20 border-r border-white/5 bg-slate-950`

### 3.2 Project Sidebar

Content:

* Search bar: “Search projects…”
* “+ New project” button
* List of projects with last-opened indicator

Each project row:

* name
* small secondary text (“6 sessions”, “Updated 2h ago”)
* active state with left bar `bg-cyan-400 w-1 absolute left-0`

```tsx
<div className="w-64 bg-slate-950/40 border-r border-white/5 flex flex-col">
  {/* search */}
  {/* list */}
</div>
```

### 3.3 Resource Panel (per project)

This is where WizSearch is different from Claude — you show files, tags, and status.

Sections:

1. **Upload** (`+ Upload file`, `+ Upload audio`)
2. **Tags** (chips)
3. **Files list** (with color dots, tags, status)

File row:

```tsx
<div className="flex items-center justify-between gap-2 py-1.5 px-2 rounded hover:bg-white/5">
  <div className="flex items-center gap-2">
    <span className="w-2.5 h-2.5 rounded-full bg-orange-400" />
    <span className="text-sm text-white/90">2026-architecture-plan.pdf</span>
  </div>
  <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/5 text-white/60">architecture</span>
</div>
```

Also show ingestion status with a tiny badge:

* `processing` → spinner dot
* `ingested` → check
* `failed` → red dot

### 3.4 Chat Panel

Classic bubble layout, but add 2 controls at the top of the input:

* Tag selector: dropdown with project tags (multi-select)
* “Use reasoning (slower)” toggle

Message styling:

* User messages: right-aligned, `bg-cyan-500/10 border border-cyan-500/30`
* Assistant: left, `bg-white/3 border border-white/5`

Input bar:

```tsx
<div className="border border-white/10 rounded-xl bg-slate-950/60">
  <div className="flex gap-2 px-3 py-2 border-b border-white/5">
    {/* tag selector */}
    {/* toggle */}
  </div>
  <div className="flex items-center px-3 py-2 gap-2">
    <textarea ... />
    <button className="bg-cyan-500 hover:bg-cyan-400 text-slate-950 rounded-lg px-3 py-1.5 text-sm">Send</button>
  </div>
</div>
```

### 3.5 Settings Drawers (for instructions)

You need two similar drawers:

1. **User (global) instructions**
2. **Project instructions**

Both should look like a right-side sheet with:

* Title
* Description (“These instructions apply to all chats” / “These instructions apply to this project only”)
* A large textarea
* “Save” button

Keep them identical so users understand the hierarchy.

---

## 4. Interaction details

1. **Tag-aware chat**

   * When user selects tags in the chat panel, show them as chips above the textarea
   * On send → include tags in payload
   * Show subtle text in assistant message footer: “Used: architecture, ops”

2. **File upload**

   * On drop → show file row immediately as `processing`
   * When backend finishes ingestion → row updates to `ingested`
   * On failure → row turns red, show “Retry” (just re-hit ingestion endpoint)

3. **Audio upload**

   * Since it’s long-running, show a progress-ish row: “Transcribing via Azure…”
   * When transcript is ready, auto-add a file row named like `<original>.transcript.txt`

4. **Project export**

   * Button in project header: “Export”
   * On click → call `/projects/{id}/export` → browser download
   * Show toast “Export started / completed”

5. **Project switching**

   * When switching, chat panel should reset to latest session
   * Resource panel re-renders with that project’s files
   * Keep scroll positions independent

---

## 5. Design system choices (to make dev fast)

* **Spacing scale:** 4, 6, 8, 12, 16, 20, 24
* **Border radius:** `rounded-lg` for normal, `rounded-2xl` for chat bubbles/panels
* **Shadows:** minimal, it’s a dark app — rely on borders instead
* **Icons:** lucide-react (Folder, Upload, Mic, Tag)

---

## 6. Accessibility & states

* Focus rings on all interactive elements: `focus:ring-2 focus:ring-cyan-400/60`
* Loading state on Send button when Azure is responding
* Error toast when Azure call fails (“Azure LLM unavailable, try again”)
* Show timestamp on hover over a chat bubble

---

## 7. What to hand to the frontend dev

1. **Page layout wireframe** (the 3-pane layout above)
2. **Component list**:

   * `SidebarProjects`
   * `ProjectResources`
   * `ChatPanel`
   * `TagSelector`
   * `InstructionsDrawer`
3. **Color tokens**:

   * `--bg: #0F172A`
   * `--surface: #111827`
   * `--border: rgba(255,255,255,0.04)`
   * `--accent: #38BDF8`
4. **API contracts** (already in PRD) so they can wire upload/chat/export

That’s enough to get someone to make WizSearch feel like “a serious AI project workspace” instead of “a random chat box with file upload.”

Next natural polish after this: small run-log panel in the chat that tells the user *which* docs were pulled — it reinforces your tag-based RAG as a real feature, not magic.
