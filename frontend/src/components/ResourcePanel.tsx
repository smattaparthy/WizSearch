import { useEffect, useState } from "react";
import { api } from "../api/client";

interface File {
  id: string;
  filename: string;
  tags: string[];
  color: string;
  status: string;
  source: string;
}

interface Props {
  token: string;
  projectId: string;
}

export default function ResourcePanel({ token, projectId }: Props) {
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);

  const loadFiles = async () => {
    try {
      const data = await api.get(`/projects/${projectId}/files`, token);
      setFiles(data);
    } catch (error) {
      console.error("Failed to load files:", error);
    }
  };

  useEffect(() => {
    loadFiles();
    // Poll for status updates
    const interval = setInterval(loadFiles, 5000);
    return () => clearInterval(interval);
  }, [projectId]);

  const uploadFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files?.length) return;

    setUploading(true);
    const formData = new FormData();
    formData.append("upload", e.target.files[0]);

    try {
      await api.upload(`/projects/${projectId}/files`, token, formData);
      await loadFiles();
    } catch (error) {
      alert("Failed to upload file");
      console.error(error);
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  const updateTags = async (fileId: string, currentTags: string[]) => {
    const val = prompt("Comma separated tags", currentTags.join(", "));
    if (val === null) return;

    const tags = val.split(",").map((t) => t.trim()).filter(Boolean);

    try {
      await api.patch(`/files/${fileId}`, token, { tags });
      await loadFiles();
    } catch (error) {
      alert("Failed to update tags");
      console.error(error);
    }
  };

  return (
    <div className="w-80 border-r border-white/5 pr-3 flex flex-col gap-3">
      <div className="flex flex-col gap-2">
        <div className="text-xs font-semibold text-white/70">Upload</div>
        <input
          type="file"
          onChange={uploadFile}
          disabled={uploading}
          className="text-xs text-white/70 file:mr-2 file:py-1 file:px-2 file:rounded file:border-0 file:text-xs file:bg-white/10 file:text-white hover:file:bg-white/20 file:cursor-pointer"
        />
        {uploading && (
          <div className="text-xs text-cyan-400">Uploading...</div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto flex flex-col gap-2">
        <div className="text-xs font-semibold text-white/70">
          Files ({files.length})
        </div>
        {files.length === 0 ? (
          <div className="text-xs text-white/40">No files yet</div>
        ) : (
          files.map((f) => (
            <div
              key={f.id}
              className="flex items-center justify-between bg-white/5 rounded px-2 py-1.5 hover:bg-white/10 transition"
            >
              <div className="flex items-center gap-2 flex-1 min-w-0">
                <span
                  className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                  style={{ backgroundColor: f.color || "#38BDF8" }}
                />
                <span className="text-sm truncate">{f.filename}</span>
                {f.status === "processing" && (
                  <span className="text-[10px] text-yellow-400">⏳</span>
                )}
                {f.status === "failed" && (
                  <span className="text-[10px] text-red-400">✗</span>
                )}
              </div>
              <button
                onClick={() => updateTags(f.id, f.tags)}
                className="text-[10px] text-cyan-300 hover:text-cyan-200 px-1"
              >
                tags
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
