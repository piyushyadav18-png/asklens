import { apiFetch } from "@/lib/api";

/**
 * Opens a stored PDF/TXT in a new tab. For PDFs, `page` jumps to that page.
 * The file is fetched with the login token and shown from a temporary blob URL,
 * because a normal link cannot carry the token.
 */
export async function openStoredFile(fileId: number, name: string, page?: number | null) {
  // Open the tab first (inside the click) so the browser does not block it as a popup.
  const tab = window.open("", "_blank");
  try {
    const res = await apiFetch(`/files/${fileId}/download`);
    const blob = await res.blob();
    const base = URL.createObjectURL(blob);
    const isPdf = blob.type === "application/pdf";
    const url = isPdf && page ? `${base}#page=${page}` : base;
    if (tab) {
      tab.location.href = url;
    } else {
      const a = document.createElement("a");
      a.href = base;
      a.download = name;
      a.click();
    }
    setTimeout(() => URL.revokeObjectURL(base), 120_000);
  } catch (err) {
    tab?.close();
    throw err;
  }
}

export function formatTime(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${m}:${String(s).padStart(2, "0")}`;
}
