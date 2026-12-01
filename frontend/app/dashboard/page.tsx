"use client";

import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, apiJson, FileItem } from "@/lib/api";
import { openStoredFile } from "@/lib/files";
import { useRequireAuth } from "@/lib/useAuth";
import Navbar from "@/components/Navbar";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function StatusBadge({ status }: { status: FileItem["status"] }) {
  const styles = {
    processing: "bg-amber-50 text-amber-700",
    ready: "bg-green-50 text-green-700",
    failed: "bg-red-50 text-red-700",
  } as const;
  const label = { processing: "Processing...", ready: "Ready", failed: "Failed" } as const;
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs font-medium ${styles[status]} ${
        status === "processing" ? "animate-pulse" : ""
      }`}
    >
      {label[status]}
    </span>
  );
}

const KIND_LABEL = { pdf: "PDF", txt: "TXT", youtube: "YouTube" } as const;

export default function DashboardPage() {
  const { user, logout, handle } = useRequireAuth();
  const fileInput = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<FileItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [videoUrl, setVideoUrl] = useState("");
  const [addingVideo, setAddingVideo] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const refresh = useCallback(async () => {
    try {
      setFiles(await apiJson<FileItem[]>("/files"));
      setLoaded(true);
    } catch (err) {
      const msg = handle(err);
      if (msg) setError(msg);
    }
  }, [handle]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    apiJson<FileItem[]>("/files")
      .then((list) => {
        if (cancelled) return;
        setFiles(list);
        setLoaded(true);
      })
      .catch((err) => {
        const msg = handle(err);
        if (msg && !cancelled) setError(msg);
      });
    return () => {
      cancelled = true;
    };
  }, [user, handle]);

  // While anything is still processing, check again every 3 seconds.
  const anyProcessing = files.some((f) => f.status === "processing");
  useEffect(() => {
    if (!anyProcessing) return;
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [anyProcessing, refresh]);

  async function onUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError("");
    setMessage("");
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const item = await apiJson<FileItem>("/files/upload", { method: "POST", body: form });
      setFiles((prev) => [item, ...prev]);
      setMessage(`Uploaded ${item.name}. It is being prepared for questions.`);
    } catch (err) {
      setError(handle(err));
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function onAddVideo(e: FormEvent) {
    e.preventDefault();
    if (!videoUrl.trim()) return;
    setError("");
    setMessage("");
    setAddingVideo(true);
    try {
      const item = await apiJson<FileItem>("/videos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: videoUrl.trim() }),
      });
      setFiles((prev) => [item, ...prev]);
      setVideoUrl("");
      setMessage("Video added. Reading its captions now.");
    } catch (err) {
      setError(handle(err));
    } finally {
      setAddingVideo(false);
    }
  }

  async function onOpen(f: FileItem) {
    setError("");
    try {
      await openStoredFile(f.id, f.name);
    } catch (err) {
      setError(handle(err));
    }
  }

  async function onDelete(f: FileItem) {
    if (!window.confirm(`Delete "${f.name}"? This cannot be undone.`)) return;
    setError("");
    setMessage("");
    try {
      await apiFetch(`/files/${f.id}`, { method: "DELETE" });
      setFiles((prev) => prev.filter((x) => x.id !== f.id));
      setMessage(`Deleted ${f.name}`);
    } catch (err) {
      setError(handle(err));
    }
  }

  return (
    <div className="flex flex-1 flex-col">
      <Navbar user={user} onLogout={logout} />

      <main className="mx-auto w-full max-w-3xl flex-1 p-6">
        <h1 className="mb-1 text-xl font-semibold">My library</h1>
        <p className="mb-5 text-sm text-slate-500">
          Only you can see these. Add PDF/TXT files (up to 20 MB) or YouTube links, then go to{" "}
          <b>Ask</b>.
        </p>

        <label className="mb-3 flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed border-slate-300 bg-white p-6 text-center hover:border-blue-500">
          <span className="font-medium">{uploading ? "Uploading..." : "Click to choose a file"}</span>
          <span className="text-sm text-slate-500">.pdf or .txt</span>
          <input
            ref={fileInput}
            type="file"
            accept=".pdf,.txt,application/pdf,text/plain"
            onChange={onUpload}
            disabled={uploading}
            className="hidden"
          />
        </label>

        <form onSubmit={onAddVideo} className="mb-5 rounded-xl bg-white p-4 shadow-sm">
          <label className="mb-2 block text-sm font-medium">Or add a YouTube link</label>
          <div className="flex gap-2">
            <input
              type="text"
              value={videoUrl}
              onChange={(e) => setVideoUrl(e.target.value)}
              placeholder="https://www.youtube.com/watch?v=..."
              className="min-w-0 flex-1 rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-500"
            />
            <button
              type="submit"
              disabled={addingVideo || !videoUrl.trim()}
              className="rounded bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {addingVideo ? "Adding..." : "Add video"}
            </button>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Works for videos that have captions (English or Hindi). Only the spoken words are read.
          </p>
        </form>

        {error && <p className="mb-3 rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        {message && <p className="mb-3 rounded bg-green-50 p-3 text-sm text-green-700">{message}</p>}

        {!loaded ? (
          <p className="text-slate-500">Loading...</p>
        ) : files.length === 0 ? (
          <p className="rounded bg-white p-6 text-center text-slate-500 shadow-sm">
            Nothing here yet. Upload a file or add a YouTube link above.
          </p>
        ) : (
          <ul className="divide-y divide-slate-100 rounded-xl bg-white shadow-sm">
            {files.map((f) => (
              <li key={f.id} className="p-4">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{f.name}</p>
                    <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium">
                        {KIND_LABEL[f.kind]}
                      </span>
                      <StatusBadge status={f.status} />
                      {f.kind !== "youtube" && <span>{formatSize(f.size)}</span>}
                      <span>{new Date(f.uploaded_at).toLocaleString()}</span>
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-2 text-sm">
                    {f.kind === "youtube" ? (
                      <a
                        href={f.source_url ?? "#"}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="rounded border border-slate-300 px-3 py-1 hover:bg-slate-100"
                      >
                        Watch
                      </a>
                    ) : (
                      <button
                        onClick={() => onOpen(f)}
                        className="rounded border border-slate-300 px-3 py-1 hover:bg-slate-100"
                      >
                        Open
                      </button>
                    )}
                    <button
                      onClick={() => onDelete(f)}
                      className="rounded border border-red-300 px-3 py-1 text-red-700 hover:bg-red-50"
                    >
                      Delete
                    </button>
                  </div>
                </div>
                {f.status === "failed" && f.error && (
                  <p className="mt-2 rounded bg-red-50 p-2 text-xs text-red-700">{f.error}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}
