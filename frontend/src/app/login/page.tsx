"use client";

import Link from "next/link";
import * as React from "react";

import { AuthLayout, Field, FormError, PasswordInput } from "@/components/auth/AuthParts";
import { Button, Input } from "@/components/ui/primitives";
import { Api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AuthConfig } from "@/lib/types";

export default function LoginPage() {
  const { signIn } = useAuth();
  const [cfg, setCfg] = React.useState<AuthConfig | null>(null);
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    Api.authConfig().then(setCfg).catch(() => setCfg(null));
  }, []);

  // keep ?next= when moving between the two screens
  const suffix = typeof window !== "undefined" ? window.location.search : "";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      await signIn(email.trim(), password); // AuthGate then sends the user to ?next= (or the dashboard)
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to scan, review and export your documents."
      footer={
        cfg?.allow_registration ? (
          <>
            {cfg.first_user ? "No accounts yet. " : "New to ScanWise? "}
            <Link href={`/signup${suffix}`} className="font-medium text-accent hover:underline">
              {cfg.first_user ? "Create the administrator account" : "Create an account"}
            </Link>
          </>
        ) : (
          "Need an account? Ask your administrator to create one."
        )
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <FormError message={error} />
        <Field label="Email" htmlFor="email">
          <Input id="email" type="email" inputMode="email" autoComplete="username" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
        </Field>
        <Field label="Password" htmlFor="password">
          <PasswordInput id="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" />
        </Field>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy} disabled={!email.trim() || !password}>
          Sign in
        </Button>
      </form>
    </AuthLayout>
  );
}
