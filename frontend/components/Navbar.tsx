"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { User } from "@/lib/api";

export default function Navbar({ user, onLogout }: { user: User | null; onLogout: () => void }) {
  const path = usePathname();
  const link = (href: string, label: string) => (
    <Link
      href={href}
      className={`rounded px-3 py-1 text-sm font-medium ${
        path === href ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-100"
      }`}
    >
      {label}
    </Link>
  );

  return (
    <nav className="flex items-center justify-between bg-white px-6 py-3 shadow-sm">
      <div className="flex items-center gap-4">
        <span className="text-lg font-bold">AskLens</span>
        {link("/dashboard", "Library")}
        {link("/ask", "Ask")}
      </div>
      <div className="flex items-center gap-4 text-sm">
        <span className="text-slate-600">{user?.name}</span>
        <button
          onClick={onLogout}
          className="rounded border border-slate-300 px-3 py-1 hover:bg-slate-100"
        >
          Log out
        </button>
      </div>
    </nav>
  );
}
