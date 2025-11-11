import { useEffect, useState } from "react";
import ProjectSidebar from "./components/ProjectSidebar";
import ResourcePanel from "./components/ResourcePanel";
import ChatPanel from "./components/ChatPanel";
import { api, createTempUser } from "./api/client";

interface Project {
  id: string;
  name: string;
  project_instructions: string;
  default_tags: string[];
  default_use_reasoning: boolean;
  rag_top_k: number;
}

function App() {
  const [token, setToken] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Bootstrap: create temp user if no token
  useEffect(() => {
    const initUser = async () => {
      const storedToken = localStorage.getItem("wiz_token");

      if (storedToken) {
        setToken(storedToken);
      } else {
        try {
          const data = await createTempUser("demo_user");
          localStorage.setItem("wiz_token", data.token);
          setToken(data.token);
        } catch (error) {
          console.error("Failed to create temp user:", error);
        }
      }
      setLoading(false);
    };

    initUser();
  }, []);

  // Load projects
  useEffect(() => {
    if (!token) return;

    const loadProjects = async () => {
      try {
        const data = await api.get("/projects", token);
        setProjects(data);
        if (data.length > 0 && !activeProjectId) {
          setActiveProjectId(data[0].id);
        }
      } catch (error) {
        console.error("Failed to load projects:", error);
      }
    };

    loadProjects();
  }, [token]);

  const refreshProjects = async () => {
    if (!token) return;
    try {
      const data = await api.get("/projects", token);
      setProjects(data);
    } catch (error) {
      console.error("Failed to refresh projects:", error);
    }
  };

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-950 text-white">
        <div>Loading WizSearch...</div>
      </div>
    );
  }

  if (!token) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-950 text-white">
        <div>Failed to initialize. Please refresh the page.</div>
      </div>
    );
  }

  return (
    <div className="flex h-screen bg-slate-950 text-white">
      <ProjectSidebar
        token={token}
        projects={projects}
        activeProjectId={activeProjectId}
        onSelect={setActiveProjectId}
        onRefresh={refreshProjects}
      />
      {activeProjectId ? (
        <div className="flex flex-1 gap-4 p-4">
          <ResourcePanel token={token} projectId={activeProjectId} />
          <ChatPanel token={token} projectId={activeProjectId} />
        </div>
      ) : (
        <div className="flex flex-1 items-center justify-center text-white/60">
          <div className="text-center">
            <div className="text-lg mb-2">No projects yet</div>
            <div className="text-sm">Create your first project to get started</div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
