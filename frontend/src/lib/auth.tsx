"use client";

import { usePathname, useRouter } from "next/navigation";
import * as React from "react";

import { Api, UNAUTHORIZED_EVENT } from "./api";
import { safeNext } from "./safeNext";
import type { AuthUser } from "./types";

type Status = "loading" | "authed" | "anon";

interface AuthContextValue {
  user: AuthUser | null;
  status: Status;
  signIn: (email: string, password: string) => Promise<AuthUser>;
  signUp: (name: string, email: string, password: string) => Promise<AuthUser>;
  signOut: () => Promise<void>;
  setUser: (u: AuthUser) => void;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = React.useState<AuthUser | null>(null);
  const [status, setStatus] = React.useState<Status>("loading");

  React.useEffect(() => {
    let live = true;
    Api.me()
      .then((u) => {
        if (!live) return;
        setUserState(u);
        setStatus("authed");
      })
      .catch(() => {
        if (!live) return;
        setUserState(null);
        setStatus("anon");
      });
    return () => {
      live = false;
    };
  }, []);

  // any API call answering 401 means the session ended: drop to the sign-in screen
  React.useEffect(() => {
    const onEnd = () => {
      setUserState(null);
      setStatus("anon");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onEnd);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onEnd);
  }, []);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      user,
      status,
      signIn: async (email, password) => {
        const { user: u } = await Api.login(email, password);
        setUserState(u);
        setStatus("authed");
        return u;
      },
      signUp: async (name, email, password) => {
        const { user: u } = await Api.register(name, email, password);
        setUserState(u);
        setStatus("authed");
        return u;
      },
      signOut: async () => {
        try {
          await Api.logout();
        } finally {
          setUserState(null);
          setStatus("anon");
        }
      },
      setUser: (u) => setUserState(u),
    }),
    [user, status],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const isAuthRoute = (pathname: string) => pathname === "/login" || pathname === "/signup";

/** Renders the app only for signed-in users; sends everyone else to /login (and signed-in users away from it). */
export function AuthGate({ children, shell }: { children: React.ReactNode; shell: (c: React.ReactNode) => React.ReactNode }) {
  const { status } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const onAuthPage = isAuthRoute(pathname);

  React.useEffect(() => {
    if (status === "anon" && !onAuthPage) {
      const here = pathname + (typeof window !== "undefined" ? window.location.search : "");
      router.replace(here && here !== "/" ? `/login?next=${encodeURIComponent(here)}` : "/login");
    }
    if (status === "authed" && onAuthPage) {
      const next = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("next") : null;
      router.replace(safeNext(next));
    }
  }, [status, onAuthPage, pathname, router]);

  if (status === "loading" || (status === "anon" && !onAuthPage) || (status === "authed" && onAuthPage)) {
    return (
      <div className="grid min-h-dvh place-items-center bg-bg" role="status" aria-label="Loading">
        <div className="size-8 animate-spin rounded-full border-2 border-border-strong border-t-accent" />
      </div>
    );
  }
  return onAuthPage ? <>{children}</> : <>{shell(children)}</>;
}
