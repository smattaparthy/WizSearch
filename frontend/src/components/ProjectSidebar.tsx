import { api } from "../api/client";

interface Project {
  id: string;
  name: string;
}

interface Props {
  token: string;
  projects: Project[];
  activeProjectId: string | null;
  onSelect: (id: string) => void;
  onRefresh: () => void;
}

export default function ProjectSidebar({
  token,
  projects,
  activeProjectId,
  onSelect,
  onRefresh,
}: Props) {
  const createProject = async () => {
    const name = prompt("Project name?");
    if (!name || !token) return;

    try {
      await api.post("/projects", token, { name });
      onRefresh();
    } catch (error) {
      alert("Failed to create project");
      console.error(error);
    }
  };

  return (
    <div className="w-64 border-r border-white/5 bg-slate-950/40 flex flex-col">
      <div className="flex items-center justify-between p-3 border-b border-white/5">
        <span className="text-sm font-semibold">Projects</span>
        <button
          onClick={createProject}
          className="text-xs bg-cyan-500/80 hover:bg-cyan-500 px-2 py-1 rounded transition"
        >
          + New
        </button>
      </div>

      <div className="flex-1 overflow-y-auto">
        {projects.length === 0 ? (
          <div className="p-3 text-xs text-white/40">No projects yet</div>
        ) : (
          projects.map((p) => (
            <div
              key={p.id}
              onClick={() => onSelect(p.id)}
              className={`px-3 py-2 text-sm cursor-pointer hover:bg-white/5 transition relative ${
                p.id === activeProjectId ? "bg-white/10" : ""
              }`}
            >
              {p.id === activeProjectId && (
                <div className="absolute left-0 top-0 bottom-0 w-1 bg-cyan-400" />
              )}
              <div className="truncate">{p.name}</div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
