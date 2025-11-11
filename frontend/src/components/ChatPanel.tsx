import { useEffect, useState, useRef } from "react";
import { api } from "../api/client";

interface Message {
  id: string;
  role: string;
  content: string;
}

interface Props {
  token: string;
  projectId: string;
}

export default function ChatPanel({ token, projectId }: Props) {
  const [session, setSession] = useState<any | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [useReasoning, setUseReasoning] = useState(false);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [availableTags, setAvailableTags] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Ensure session exists
  useEffect(() => {
    const ensureSession = async () => {
      try {
        const data = await api.post("/sessions", token, {
          project_id: projectId,
          title: "Default Session",
        });
        setSession(data);
        setMessages([]);
      } catch (error) {
        console.error("Failed to create session:", error);
      }
    };

    ensureSession();

    // Load available tags from files
    const loadTags = async () => {
      try {
        const files = await api.get(`/projects/${projectId}/files`, token);
        const tags = new Set<string>();
        files.forEach((f: any) =>
          (f.tags || []).forEach((t: string) => tags.add(t))
        );
        setAvailableTags(Array.from(tags));
      } catch (error) {
        console.error("Failed to load tags:", error);
      }
    };

    loadTags();
  }, [projectId, token]);

  // Scroll to bottom when messages change
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const sendMessage = async () => {
    if (!input.trim() || !session || loading) return;

    const userMessage = input;
    setInput("");
    setLoading(true);

    // Optimistically add user message
    const tempUserMsg = {
      id: `temp-${Date.now()}`,
      role: "user",
      content: userMessage,
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      const response = await api.post("/chat", token, {
        session_id: session.id,
        message: userMessage,
        use_reasoning: useReasoning,
        tags: selectedTags.length > 0 ? selectedTags : null,
      });

      // Add assistant message
      const assistantMsg = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: response.answer,
      };
      setMessages((prev) => [...prev.slice(0, -1), tempUserMsg, assistantMsg]);
    } catch (error) {
      alert("Failed to send message. Please try again.");
      console.error(error);
      setMessages((prev) => prev.slice(0, -1)); // Remove temp message
    } finally {
      setLoading(false);
    }
  };

  const toggleTag = (tag: string) => {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
    );
  };

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  return (
    <div className="flex-1 flex flex-col gap-3">
      {/* Controls */}
      <div className="flex gap-3 items-center flex-wrap">
        <label className="flex items-center gap-2 text-xs text-white/60">
          <input
            type="checkbox"
            checked={useReasoning}
            onChange={(e) => setUseReasoning(e.target.checked)}
            className="rounded"
          />
          Use reasoning (slower)
        </label>

        {availableTags.length > 0 && (
          <div className="flex gap-1 flex-wrap">
            <span className="text-xs text-white/40">Filter:</span>
            {availableTags.map((tag) => (
              <button
                key={tag}
                onClick={() => toggleTag(tag)}
                className={`text-[10px] px-2 py-1 rounded transition ${
                  selectedTags.includes(tag)
                    ? "bg-cyan-500 text-slate-950"
                    : "bg-white/5 text-white/70 hover:bg-white/10"
                }`}
              >
                {tag}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Messages */}
      <div className="flex-1 bg-slate-900/40 border border-white/5 rounded-xl p-3 overflow-y-auto flex flex-col gap-2">
        {messages.length === 0 ? (
          <div className="flex items-center justify-center h-full text-white/40 text-sm">
            Start a conversation...
          </div>
        ) : (
          messages.map((m) => (
            <div
              key={m.id}
              className={`max-w-[80%] rounded-lg px-3 py-2 ${
                m.role === "user"
                  ? "self-end bg-cyan-500/10 border border-cyan-500/40"
                  : "self-start bg-white/5 border border-white/5"
              }`}
            >
              <div className="text-sm whitespace-pre-wrap">{m.content}</div>
            </div>
          ))
        )}
        {loading && (
          <div className="self-start bg-white/5 border border-white/5 rounded-lg px-3 py-2">
            <div className="text-sm text-white/60">Thinking...</div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="flex gap-2">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyPress={handleKeyPress}
          placeholder="Type your message..."
          className="flex-1 bg-slate-900/40 rounded-lg border border-white/10 p-2 text-sm resize-none focus:outline-none focus:border-cyan-500/50 transition"
          rows={2}
          disabled={loading}
        />
        <button
          onClick={sendMessage}
          disabled={loading || !input.trim()}
          className="bg-cyan-500 hover:bg-cyan-400 disabled:bg-cyan-500/30 text-slate-950 px-4 rounded-lg text-sm font-medium transition"
        >
          Send
        </button>
      </div>
    </div>
  );
}
