"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, apiJson, clearToken, getToken, User } from "@/lib/api";

/** Protects a page: no token (or an expired one) sends the person to /login. */
export function useRequireAuth() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);

  const logout = useCallback(() => {
    clearToken();
    router.replace("/login");
  }, [router]);

  /** Turns any error into a message. An expired token logs the person out. */
  const handle = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError && err.status === 401) {
        logout();
        return "";
      }
      return err instanceof Error ? err.message : "Something went wrong";
    },
    [logout]
  );

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    apiJson<User>("/auth/me")
      .then(setUser)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) logout();
      });
  }, [router, logout]);

  return { user, logout, handle };
}
