"use client";

import { AlertCircle, ArrowLeft, Check, Eye, EyeOff, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { cloneElement, isValidElement, useId, useState, type ComponentProps, type ReactElement, type ReactNode } from "react";

import { Logo } from "@/components/ui/logo";
import { ThemeToggle } from "@/components/ui/theme-toggle";

const POINTS = [
  "Profile, analyze and forecast your datasets in minutes",
  "Ask in plain English, with every number checked against your data",
  "A team of AI agents that plan, query and report for you",
  "Role-based access and a full audit trail for every action",
];

const CHIPS = ["nl → sql", "forecasting", "quality score", "document q&a", "agents", "alerts", "pdf reports", "audit log"];

/** Split-screen frame for sign-in, sign-up and invitation pages: the form on
 * the left, a product panel on the right (hidden on small screens). */
export function AuthShell({
  title,
  subtitle,
  children,
  footer,
  badge,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  badge?: ReactNode;
}) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
      <section className="relative flex flex-col">
        <div className="flex h-20 items-center justify-between px-6 sm:px-10">
          <Link href="/" aria-label="NEXUS AI home">
            <Logo />
          </Link>
          <div className="flex items-center gap-1">
            <Link href="/" className="btn-ghost hidden sm:inline-flex">
              <ArrowLeft className="h-4 w-4" /> Back to site
            </Link>
            <ThemeToggle />
          </div>
        </div>
        <div className="flex flex-1 items-center justify-center px-6 pb-16 sm:px-10">
          <div className="animate-fade-up w-full max-w-[400px]">
            {badge && <div className="pill mb-5">{badge}</div>}
            <h1 className="text-3xl font-semibold sm:text-[2.1rem]">{title}</h1>
            {subtitle && <div className="mt-2 text-[15px] text-muted-foreground">{subtitle}</div>}
            <div className="mt-8">{children}</div>
            {footer && <div className="mt-7 text-center text-sm text-muted-foreground">{footer}</div>}
          </div>
        </div>
      </section>

      <aside className="relative hidden overflow-hidden border-l border-border bg-card/40 lg:flex lg:flex-col lg:justify-center">
        <div aria-hidden className="glow-backdrop absolute inset-0" />
        <div aria-hidden className="bg-grid absolute inset-0 opacity-70 [mask-image:radial-gradient(70%_60%_at_50%_40%,black,transparent)]" />
        <div className="relative mx-auto w-full max-w-lg px-10 py-16">
          <div className="eyebrow-plain">Enterprise intelligence</div>
          <h2 className="mt-4 text-4xl font-semibold leading-[1.08]">
            From raw data <br />
            to <em className="accent-word">decisions.</em>
          </h2>
          <ul className="mt-8 space-y-3.5">
            {POINTS.map((text) => (
              <li key={text} className="flex gap-3 text-[15px] text-foreground/85">
                <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md border border-border bg-background/60">
                  <Check className="h-3 w-3 text-teal" />
                </span>
                {text}
              </li>
            ))}
          </ul>

          <div className="window mt-10">
            <div className="window-bar">
              <span className="window-dot" />
              <span className="window-dot" />
              <span className="window-dot" />
              <span className="ml-auto flex items-center gap-2 text-[11px] text-muted-foreground">
                <span className="status-dot" /> example
              </span>
            </div>
            <div className="space-y-1.5 p-4">
              <div>
                <span className="text-primary">❯</span> ask <span className="text-teal">&quot;top region by revenue?&quot;</span>
              </div>
              <div className="text-muted-foreground">✓ sql validated · read-only · 1 table</div>
              <div className="text-muted-foreground">✓ East · $2.41M · 46% of total</div>
              <div className="text-teal">✓ 3 of 3 numbers traceable</div>
            </div>
          </div>

          <div className="mask-fade-x mt-8 overflow-hidden">
            <div className="animate-marquee flex w-max gap-2">
              {[...CHIPS, ...CHIPS].map((c, i) => (
                <span key={i} className="chip shrink-0" aria-hidden={i >= CHIPS.length}>
                  {c}
                </span>
              ))}
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}

export function Field({
  label,
  error,
  children,
  hint,
  icon: Icon,
  aside,
}: {
  label: string;
  error?: string;
  hint?: ReactNode;
  icon?: LucideIcon;
  aside?: ReactNode;
  children: ReactNode;
}) {
  // A real <label for> (not a wrapping label): the field holds other controls
  // (show-password button, "Forgot password?" link), and wrapping them left
  // the input without an accessible name.
  const autoId = useId();
  const errorId = `${autoId}-error`;
  let control = children;
  let inputId = autoId;
  if (isValidElement(children)) {
    const el = children as ReactElement<{ id?: string; "aria-invalid"?: boolean; "aria-describedby"?: string }>;
    inputId = el.props.id ?? autoId;
    control = cloneElement(el, {
      id: inputId,
      "aria-invalid": error ? true : undefined,
      "aria-describedby": error ? errorId : undefined,
    });
  }
  return (
    <div className="flex flex-col gap-1.5">
      <span className="flex items-center justify-between">
        <label htmlFor={inputId} className="label">
          {label}
        </label>
        {aside}
      </span>
      {Icon ? (
        <span className="relative block [&_.input]:pl-10">
          <Icon className="pointer-events-none absolute left-3.5 top-1/2 z-10 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          {control}
        </span>
      ) : (
        control
      )}
      {hint && !error && <span className="text-xs text-muted-foreground">{hint}</span>}
      {error && (
        <span role="alert" id={errorId} className="field-error">
          {error}
        </span>
      )}
    </div>
  );
}

/** Password input with a show/hide toggle. Takes react-hook-form's register() props. */
export function PasswordInput(props: ComponentProps<"input">) {
  const [visible, setVisible] = useState(false);
  return (
    <span className="relative block">
      <input {...props} type={visible ? "text" : "password"} className={`${props.className ?? ""} pr-11`} />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        className="absolute right-1.5 top-1/2 inline-flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground hover:text-foreground"
        aria-label={visible ? "Hide password" : "Show password"}
      >
        {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </span>
  );
}

/** A form-level error that stays on screen (a toast is easy to miss). */
export function FormError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <div role="alert" data-testid="form-error" className="flex items-start gap-2.5 rounded-lg border border-danger/30 bg-danger/10 px-3.5 py-3 text-sm text-foreground">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
      <span>{message}</span>
    </div>
  );
}
