"use client";

import { KeyRound, ShieldAlert, UserRoundPlus, Users } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { Field, FormError, PasswordInput } from "@/components/auth/AuthParts";
import { PageContainer } from "@/components/shell/AppShell";
import { ConfirmDialog, Sheet } from "@/components/ui/overlays";
import { Badge, Button, Card, EmptyState, Input, PageHeader, Segmented, Skeleton } from "@/components/ui/primitives";
import { Api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate } from "@/lib/dates";
import type { ManagedUser, Role } from "@/lib/types";

function NewUserSheet({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (v: boolean) => void; onCreated: () => void }) {
  const [name, setName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [role, setRole] = React.useState<Role>("member");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (open) {
      setName("");
      setEmail("");
      setPassword("");
      setRole("member");
      setError(null);
    }
  }, [open]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await Api.createUser({ name: name.trim(), email: email.trim(), password, role });
      toast.success(`Account created for ${email.trim()}`);
      onOpenChange(false);
      onCreated();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      size="sm"
      title="Add a user"
      description="They can change this password after signing in."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} disabled={!name.trim() || !email.trim() || !password} onClick={submit}>
            Create user
          </Button>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4 p-5" noValidate>
        <FormError message={error} />
        <Field label="Full name" htmlFor="nu-name">
          <Input id="nu-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" maxLength={120} autoFocus />
        </Field>
        <Field label="Email" htmlFor="nu-email">
          <Input id="nu-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
        </Field>
        <Field label="Temporary password" htmlFor="nu-pw">
          <PasswordInput id="nu-pw" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
        </Field>
        <Field label="Role" htmlFor="nu-role" hint={role === "admin" ? "Administrators can manage users and roles." : "Members only see and manage their own data."}>
          <Segmented<Role> value={role} onChange={setRole} options={[{ value: "member", label: "Member" }, { value: "admin", label: "Administrator" }]} />
        </Field>
        <button type="submit" className="hidden" />
      </form>
    </Sheet>
  );
}

function ResetPasswordSheet({ user, onClose }: { user: ManagedUser | null; onClose: () => void }) {
  const [password, setPassword] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    setPassword("");
    setError(null);
  }, [user]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    setBusy(true);
    setError(null);
    try {
      await Api.resetUserPassword(user.id, password);
      toast.success(`Password reset. ${user.name} was signed out everywhere.`);
      onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open={!!user}
      onOpenChange={(v) => !v && onClose()}
      size="sm"
      title="Reset password"
      description={user ? `Set a new password for ${user.name}.` : undefined}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={busy} disabled={!password} onClick={submit}>
            Reset password
          </Button>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4 p-5" noValidate>
        <FormError message={error} />
        <Field label="New password" htmlFor="rp-pw" hint="Share it with them securely. All their sessions end now.">
          <PasswordInput id="rp-pw" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" autoFocus />
        </Field>
        <button type="submit" className="hidden" />
      </form>
    </Sheet>
  );
}

export default function UsersPage() {
  const { user: me } = useAuth();
  const [users, setUsers] = React.useState<ManagedUser[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [adding, setAdding] = React.useState(false);
  const [resetting, setResetting] = React.useState<ManagedUser | null>(null);
  const [toggle, setToggle] = React.useState<ManagedUser | null>(null);
  const [busyId, setBusyId] = React.useState<string | null>(null);

  const isAdmin = me?.role === "admin";
  const load = React.useCallback(() => {
    Api.users()
      .then((r) => {
        setUsers(r.items);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, []);
  React.useEffect(() => {
    if (isAdmin) load();
  }, [isAdmin, load]);

  const patch = async (u: ManagedUser, data: { role?: string; is_active?: boolean }, msg: string) => {
    setBusyId(u.id);
    try {
      await Api.updateUser(u.id, data);
      toast.success(msg);
      load();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusyId(null);
      setToggle(null);
    }
  };

  if (!isAdmin) {
    return (
      <PageContainer className="max-w-3xl">
        <Card>
          <EmptyState icon={<ShieldAlert className="size-5" />} title="Administrators only" description="You don't have permission to manage users. Ask an administrator if you need access." />
        </Card>
      </PageContainer>
    );
  }

  const admins = users?.filter((u) => u.role === "admin" && u.is_active).length ?? 0;

  return (
    <PageContainer>
      <PageHeader
        title="Users"
        description="Everyone with an account. Each person only ever sees their own documents, price book and clients."
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            <UserRoundPlus className="size-4" /> Add user
          </Button>
        }
      />
      {error ? <FormError message={error} /> : null}
      {!users && !error ? (
        <div className="space-y-3">
          <Skeleton className="h-16 rounded-2xl" />
          <Skeleton className="h-16 rounded-2xl" />
        </div>
      ) : users && users.length === 0 ? (
        <Card>
          <EmptyState icon={<Users className="size-5" />} title="No users yet" />
        </Card>
      ) : users ? (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-border">
            {users.map((u) => {
              const self = u.id === me?.id;
              const lastAdmin = u.role === "admin" && u.is_active && admins <= 1;
              const locked = self || lastAdmin; // the server refuses these too
              return (
                <li key={u.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-[14.5px] font-medium">{u.name}</span>
                      {self ? <Badge tone="info">You</Badge> : null}
                      {!u.is_active ? <Badge tone="bad">Disabled</Badge> : null}
                    </div>
                    <div className="truncate text-[13px] text-muted">{u.email}</div>
                    <div className="mt-0.5 text-[12px] text-faint">
                      {u.document_count} document{u.document_count === 1 ? "" : "s"} · joined {formatDate(u.created_at)} · {u.last_login_at ? `last seen ${formatDate(u.last_login_at, true)}` : "never signed in"}
                    </div>
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <Segmented<Role>
                      size="sm"
                      stretch={false}
                      value={u.role}
                      onChange={(role) => role !== u.role && !locked && void patch(u, { role }, `${u.name} is now ${role === "admin" ? "an administrator" : "a member"}`)}
                      options={[{ value: "member", label: "Member" }, { value: "admin", label: "Admin" }]}
                      className={locked || busyId === u.id ? "pointer-events-none opacity-50" : undefined}
                    />
                    <Button size="sm" variant="secondary" onClick={() => setResetting(u)}>
                      <KeyRound className="size-3.5" /> Reset password
                    </Button>
                    <Button
                      size="sm"
                      variant={u.is_active ? "outline" : "subtle"}
                      disabled={locked && u.is_active}
                      loading={busyId === u.id}
                      onClick={() => (u.is_active ? setToggle(u) : void patch(u, { is_active: true }, `${u.name} can sign in again`))}
                    >
                      {u.is_active ? "Disable" : "Enable"}
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      ) : null}

      <NewUserSheet open={adding} onOpenChange={setAdding} onCreated={load} />
      <ResetPasswordSheet user={resetting} onClose={() => setResetting(null)} />
      <ConfirmDialog
        open={!!toggle}
        onOpenChange={(v) => !v && setToggle(null)}
        title={`Disable ${toggle?.name ?? "this user"}?`}
        description="They are signed out immediately and can't sign in until you enable the account again. Their data is kept."
        confirmLabel="Disable account"
        loading={!!toggle && busyId === toggle.id}
        onConfirm={() => toggle && void patch(toggle, { is_active: false }, `${toggle.name} was disabled`)}
      />
    </PageContainer>
  );
}
