"use client";

import { LogOut, ShieldCheck, UserRound } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { Field, FormError, PasswordInput, StrengthMeter } from "@/components/auth/AuthParts";
import { PageContainer } from "@/components/shell/AppShell";
import { Badge, Button, Card, CardHeader, Input, PageHeader } from "@/components/ui/primitives";
import { Api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate } from "@/lib/dates";

function ProfileCard() {
  const { user, setUser } = useAuth();
  const [name, setName] = React.useState(user?.name ?? "");
  const [email, setEmail] = React.useState(user?.email ?? "");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  if (!user) return null;
  const dirty = name.trim() !== user.name || email.trim().toLowerCase() !== user.email;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setUser(await Api.updateProfile({ name: name.trim(), email: email.trim() }));
      toast.success("Profile updated");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader icon={<UserRound className="size-4" />} title="Profile" description="How you appear in ScanWise and the email you sign in with." action={<Badge tone={user.role === "admin" ? "violet" : "muted"}>{user.role === "admin" ? "Administrator" : "Member"}</Badge>} />
      <form onSubmit={save} className="space-y-4 px-5 pb-5" noValidate>
        <FormError message={error} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" htmlFor="p-name">
            <Input id="p-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={120} />
          </Field>
          <Field label="Email" htmlFor="p-email">
            <Input id="p-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </Field>
        </div>
        <div className="flex items-center justify-between gap-3">
          <p className="text-[12.5px] text-muted">
            Member since {formatDate(user.created_at)}
          </p>
          <Button type="submit" variant="primary" loading={busy} disabled={!dirty || !name.trim() || !email.trim()}>
            Save profile
          </Button>
        </div>
      </form>
    </Card>
  );
}

function PasswordCard() {
  const [current, setCurrent] = React.useState("");
  const [next, setNext] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const mismatch = confirm !== "" && confirm !== next;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (next !== confirm) return setError("New passwords don't match");
    setBusy(true);
    setError(null);
    try {
      await Api.changePassword(current, next);
      setCurrent("");
      setNext("");
      setConfirm("");
      toast.success("Password changed. Your other sessions were signed out.");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader icon={<ShieldCheck className="size-4" />} title="Password" description="Changing it signs you out everywhere else." />
      <form onSubmit={submit} className="space-y-4 px-5 pb-5" noValidate>
        <FormError message={error} />
        <Field label="Current password" htmlFor="pw-current">
          <PasswordInput id="pw-current" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="New password" htmlFor="pw-new">
            <PasswordInput id="pw-new" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
          </Field>
          <Field label="Confirm new password" htmlFor="pw-confirm" error={mismatch ? "Passwords don't match" : null}>
            <PasswordInput id="pw-confirm" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </Field>
        </div>
        <StrengthMeter password={next} />
        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={busy} disabled={!current || !next || !confirm || mismatch}>
            Change password
          </Button>
        </div>
      </form>
    </Card>
  );
}

function SessionsCard() {
  const { signOut } = useAuth();
  const [busy, setBusy] = React.useState(false);
  const everywhere = async () => {
    setBusy(true);
    try {
      await Api.logoutEverywhere();
      await signOut();
    } catch (err) {
      toast.error((err as Error).message);
      setBusy(false);
    }
  };
  return (
    <Card>
      <CardHeader icon={<LogOut className="size-4" />} title="Sessions" description="Lost a device or used a shared computer? End every session, including this one." />
      <div className="flex flex-wrap justify-end gap-2 px-5 pb-5">
        <Button variant="secondary" onClick={() => void signOut()}>
          Sign out
        </Button>
        <Button variant="danger" loading={busy} onClick={everywhere}>
          Sign out everywhere
        </Button>
      </div>
    </Card>
  );
}

export default function AccountPage() {
  return (
    <PageContainer className="max-w-3xl">
      <PageHeader title="Account" description="Your profile and sign-in security." />
      <div className="space-y-5">
        <ProfileCard />
        <PasswordCard />
        <SessionsCard />
      </div>
    </PageContainer>
  );
}
