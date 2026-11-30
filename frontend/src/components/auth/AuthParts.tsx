"use client";

import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import * as React from "react";

import { Logo } from "@/components/shell/AppShell";
import { Input, Label } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

/** Centered card used by the sign-in and sign-up screens. */
export function AuthLayout({ title, subtitle, children, footer }: { title: string; subtitle?: React.ReactNode; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="relative grid min-h-dvh place-items-center overflow-hidden bg-bg px-4 py-10">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-72 bg-gradient-to-b from-accent/10 to-transparent" />
      <div className="relative w-full max-w-[420px]">
        <div className="mb-7 flex flex-col items-center text-center">
          <Logo className="size-12 drop-shadow-sm" />
          <h1 className="mt-5 text-[26px] font-semibold tracking-[-0.02em] text-fg">{title}</h1>
          {subtitle ? <p className="mt-1.5 max-w-sm text-[14px] text-muted">{subtitle}</p> : null}
        </div>
        <div className="rounded-3xl border border-border bg-surface p-6 shadow-pop sm:p-7">{children}</div>
        {footer ? <div className="mt-5 text-center text-[14px] text-muted">{footer}</div> : null}
        <p className="mt-6 flex items-center justify-center gap-1.5 text-[12px] text-faint">
          <ShieldCheck className="size-3.5" /> Your documents are private to your account.
        </p>
      </div>
    </div>
  );
}

export function Field({ label, htmlFor, hint, error, children }: { label: string; htmlFor: string; hint?: React.ReactNode; error?: string | null; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {error ? (
        <p id={`${htmlFor}-error`} role="alert" className="text-[12.5px] text-bad">
          {error}
        </p>
      ) : hint ? (
        <p className="text-[12.5px] text-muted">{hint}</p>
      ) : null}
    </div>
  );
}

export const PasswordInput = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(function PasswordInput({ className, ...props }, ref) {
  const [show, setShow] = React.useState(false);
  return (
    <div className="relative">
      <Input ref={ref} type={show ? "text" : "password"} className={cn("pr-11", className)} {...props} />
      <button
        type="button"
        onClick={() => setShow((v) => !v)}
        aria-label={show ? "Hide password" : "Show password"}
        aria-pressed={show}
        className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-xl text-muted transition hover:text-fg"
        tabIndex={-1}
      >
        {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </div>
  );
});

/** Live password feedback: rough strength bar plus the rule the server enforces. */
export function passwordScore(pw: string): 0 | 1 | 2 | 3 | 4 {
  if (!pw) return 0;
  let score = 0;
  if (pw.length >= 8) score++;
  if (pw.length >= 12) score++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) score++;
  return Math.min(4, Math.max(pw.length >= 8 ? 1 : 0, score)) as 0 | 1 | 2 | 3 | 4;
}

export function StrengthMeter({ password }: { password: string }) {
  const score = passwordScore(password);
  const labels = ["", "Weak", "Fair", "Good", "Strong"];
  const tones = ["bg-surface-3", "bg-bad", "bg-warn", "bg-ok", "bg-ok"];
  if (!password) return null;
  return (
    <div className="flex items-center gap-2" aria-live="polite">
      <div className="flex flex-1 gap-1">
        {[1, 2, 3, 4].map((i) => (
          <span key={i} className={cn("h-1 flex-1 rounded-full transition-colors", i <= score ? tones[score] : "bg-surface-3")} />
        ))}
      </div>
      <span className="w-12 text-right text-[12px] text-muted">{labels[score]}</span>
    </div>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="alert" className="rounded-xl border border-bad/25 bg-bad-soft px-3.5 py-2.5 text-[13.5px] text-bad">
      {message}
    </div>
  );
}
