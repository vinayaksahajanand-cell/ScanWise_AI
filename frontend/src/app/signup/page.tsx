"use client";

import Link from "next/link";
import * as React from "react";

import { AuthLayout, Field, FormError, PasswordInput, StrengthMeter } from "@/components/auth/AuthParts";
import { Button, Input } from "@/components/ui/primitives";
import { Api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AuthConfig } from "@/lib/types";

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/;

export default function SignupPage() {
  const { signUp } = useAuth();
  const [cfg, setCfg] = React.useState<AuthConfig | null>(null);
  const [name, setName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [touched, setTouched] = React.useState<Record<string, boolean>>({});
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    Api.authConfig().then(setCfg).catch(() => setCfg(null));
  }, []);

  const min = cfg?.min_password_length ?? 8;
  const problems = {
    name: name.trim() ? null : "Enter your name",
    email: EMAIL.test(email.trim()) ? null : "Enter a valid email address",
    password: password.length >= min ? null : `Use at least ${min} characters`,
    confirm: confirm === password ? null : "Passwords don't match",
  };
  const valid = !problems.name && !problems.email && !problems.password && !problems.confirm;
  const show = (k: keyof typeof problems) => (touched[k] ? problems[k] : null);
  const blur = (k: string) => () => setTouched((t) => ({ ...t, [k]: true }));
  const suffix = typeof window !== "undefined" ? window.location.search : "";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched({ name: true, email: true, password: true, confirm: true });
    if (!valid || busy) return;
    setError(null);
    setBusy(true);
    try {
      await signUp(name.trim(), email.trim(), password);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  if (cfg && !cfg.allow_registration) {
    return (
      <AuthLayout title="Sign-up is closed" subtitle="New accounts are created by an administrator." footer={<Link href="/login" className="font-medium text-accent hover:underline">Back to sign in</Link>}>
        <p className="text-center text-[14px] text-muted">Ask your administrator to add you, then sign in with the email and password they give you.</p>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title={cfg?.first_user ? "Set up ScanWise" : "Create your account"}
      subtitle={cfg?.first_user ? "This first account becomes the administrator and can add everyone else." : "Scan, review and export invoices. Your data stays in your account."}
      footer={
        <>
          Already have an account?{" "}
          <Link href={`/login${suffix}`} className="font-medium text-accent hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <FormError message={error} />
        <Field label="Full name" htmlFor="name" error={show("name")}>
          <Input id="name" autoComplete="name" autoFocus value={name} onChange={(e) => setName(e.target.value)} onBlur={blur("name")} aria-invalid={!!show("name")} placeholder="Jane Doe" maxLength={120} />
        </Field>
        <Field label="Email" htmlFor="email" error={show("email")}>
          <Input id="email" type="email" inputMode="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} onBlur={blur("email")} aria-invalid={!!show("email")} placeholder="you@company.com" />
        </Field>
        <Field label="Password" htmlFor="password" error={show("password")} hint={`At least ${min} characters.`}>
          <PasswordInput id="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} onBlur={blur("password")} aria-invalid={!!show("password")} />
        </Field>
        <StrengthMeter password={password} />
        <Field label="Confirm password" htmlFor="confirm" error={show("confirm")}>
          <PasswordInput id="confirm" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} onBlur={blur("confirm")} aria-invalid={!!show("confirm")} />
        </Field>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
          {cfg?.first_user ? "Create administrator account" : "Create account"}
        </Button>
      </form>
    </AuthLayout>
  );
}
