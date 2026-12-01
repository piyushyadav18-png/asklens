"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { apiJson, AskResponse, FileItem, Source } from "@/lib/api";
import { formatTime, openStoredFile } from "@/lib/files";
import { useRequireAuth } from "@/lib/useAuth";
import Navbar from "@/components/Navbar";

type Message =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; sources: Source[] };

type Player = { videoId: string; start: number; label: string; key: number };

export default function AskPage() {
  const { user, logout, handle } = useRequireAuth();
  const [files, setFiles] = useState<FileItem[]>([]);
  const [filesLoaded, setFilesLoaded] = useState(false);
  const [scope, setScope] = useState("all");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const [player, setPlayer] = useState<Player | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const playerKey = useRef(0);

  useEffect(() => {
    if (!user) return;
    apiJson<FileItem[]>("/files")
      .then((list) => {
        setFiles(list);
        setFilesLoaded(true);
      })
      .catch((err) => {
        const msg = handle(err);
        if (msg) setError(msg);
      });
  }, [user, handle]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, asking]);

  const readyFiles = files.filter((f) => f.status === "ready");
  const processingCount = files.filter((f) => f.status === "processing").length;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const q = question.trim();
    if (!q || asking) return;
    setError("");
    setQuestion("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setAsking(true);
    try {
      const res = await apiJson<AskResponse>("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          file_ids: scope === "all" ? null : [Number(scope)],
        }),
      });
      setMessages((m) => [...m, { role: "assistant", text: res.answer, sources: res.sources }]);
    } catch (err) {
      setError(handle(err));
    } finally {
      setAsking(false);
    }
  }

  async function openSource(s: Source) {
    setError("");
    if (s.kind === "youtube" && s.video_id) {
      setPlayer({
        videoId: s.video_id,
        start: s.start_seconds ?? 0,
        label: s.label,
        key: ++playerKey.current, // new key = the player restarts at the new time
      });
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    try {
      await openStoredFile(s.file_id, s.name, s.page);
    } catch (err) {
      setError(handle(err));
    }
  }

  /** Shows [1] markers in the answer as small clickable badges. */
  function renderAnswer(text: string, sources: Source[]) {
    const clean = text.replace(/\*\*/g, "");
    return clean.split(/(\[\d+\])/g).map((part, i) => {
      const m = part.match(/^\[(\d+)\]$/);
      const src = m ? sources.find((s) => s.n === Number(m[1])) : undefined;
      if (!src) return <span key={i}>{part}</span>;
      return (
        <button
          key={i}
          onClick={() => openSource(src)}
          title={src.label}
          className="mx-0.5 rounded bg-blue-100 px-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-200"
        >
          {src.n}
        </button>
      );
    });
  }

  return (
    <div className="flex flex-1 flex-col">
      <Navbar user={user} onLogout={logout} />

      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col p-6">
        <h1 className="mb-1 text-xl font-semibold">Ask your files</h1>
        <p className="mb-4 text-sm text-slate-500">
          Answers come only from your own files and videos, with the page or time as the source.
        </p>

        {player && (
          <div className="mb-4 overflow-hidden rounded-xl bg-black shadow">
            <div className="flex items-center justify-between gap-3 bg-slate-800 px-3 py-2 text-sm text-white">
              <span className="truncate">{player.label}</span>
              <span className="flex shrink-0 gap-3">
                <a
                  href={`https://www.youtube.com/watch?v=${player.videoId}&t=${player.start}s`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline"
                >
                  Open on YouTube
                </a>
                <button onClick={() => setPlayer(null)} className="underline">
                  Close
                </button>
              </span>
            </div>
            <div className="aspect-video">
              <iframe
                key={player.key}
                src={`https://www.youtube.com/embed/${player.videoId}?start=${player.start}&autoplay=1`}
                title="YouTube player"
                allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
                referrerPolicy="strict-origin-when-cross-origin"
                allowFullScreen
                className="h-full w-full"
              />
            </div>
          </div>
        )}

        {filesLoaded && readyFiles.length === 0 ? (
          <div className="rounded-xl bg-white p-6 text-center shadow-sm">
            <p className="mb-2 text-slate-600">
              {processingCount > 0
                ? "Your files are still being prepared. Check the Library until they show Ready."
                : "You have no files yet."}
            </p>
            <Link href="/dashboard" className="text-blue-600 hover:underline">
              Go to Library
            </Link>
          </div>
        ) : (
          <>
            <div className="mb-3 flex items-center gap-2 text-sm">
              <label className="text-slate-600">Search in:</label>
              <select
                value={scope}
                onChange={(e) => setScope(e.target.value)}
                className="max-w-xs rounded border border-slate-300 bg-white px-2 py-1"
              >
                <option value="all">All my files ({readyFiles.length})</option>
                {readyFiles.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
              {processingCount > 0 && (
                <span className="text-xs text-amber-700">{processingCount} still processing</span>
              )}
            </div>

            <div className="mb-4 flex-1 space-y-4">
              {messages.length === 0 && (
                <p className="rounded bg-white p-4 text-sm text-slate-500 shadow-sm">
                  Try something like: &quot;What are the main points of this document?&quot; or
                  &quot;Where does the lecture explain gradient descent?&quot;
                </p>
              )}
              {messages.map((m, i) =>
                m.role === "user" ? (
                  <div key={i} className="flex justify-end">
                    <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-blue-600 px-4 py-2 text-white">
                      {m.text}
                    </p>
                  </div>
                ) : (
                  <div key={i} className="max-w-[92%] rounded-2xl bg-white p-4 shadow-sm">
                    <p className="whitespace-pre-wrap leading-relaxed">
                      {renderAnswer(m.text, m.sources)}
                    </p>
                    {m.sources.length > 0 && (
                      <div className="mt-3 border-t border-slate-100 pt-3">
                        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-400">
                          Sources
                        </p>
                        <div className="flex flex-wrap gap-2">
                          {m.sources.map((s) => (
                            <button
                              key={s.n}
                              onClick={() => openSource(s)}
                              title={s.snippet}
                              className="rounded-full border border-slate-300 px-3 py-1 text-xs text-slate-700 hover:border-blue-500 hover:bg-blue-50"
                            >
                              [{s.n}] {s.kind === "youtube" ? "▶ " : ""}
                              {s.kind === "youtube" && s.start_seconds !== null
                                ? `${s.name}, ${formatTime(s.start_seconds)}`
                                : s.label}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )
              )}
              {asking && <p className="animate-pulse text-sm text-slate-500">Thinking...</p>}
              <div ref={bottomRef} />
            </div>

            {error && <p className="mb-3 rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}

            <form onSubmit={onSubmit} className="sticky bottom-4 flex gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question about your files..."
                disabled={asking}
                className="min-w-0 flex-1 rounded-xl border border-slate-300 bg-white px-4 py-3 shadow-sm outline-none focus:border-blue-500"
              />
              <button
                type="submit"
                disabled={asking || !question.trim()}
                className="rounded-xl bg-blue-600 px-5 py-3 font-medium text-white hover:bg-blue-700 disabled:opacity-60"
              >
                Ask
              </button>
            </form>
          </>
        )}
      </main>
    </div>
  );
}
