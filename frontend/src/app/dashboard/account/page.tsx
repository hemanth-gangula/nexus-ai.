"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { useState } from "react";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";

const schema = z
  .object({
    current_password: z.string().min(1, "Enter your current password"),
    new_password: z.string().min(8, "New password must be at least 8 characters"),
    confirm_password: z.string(),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    message: "Passwords do not match",
    path: ["confirm_password"],
  });

type FormValues = z.infer<typeof schema>;

export default function AccountPage() {
  const user = useAuthStore((s) => s.user);
  const setTokens = useAuthStore((s) => s.setTokens);
  const logout = useAuthStore((s) => s.logout);
  const [signingOut, setSigningOut] = useState(false);

  async function signOutEverywhere() {
    if (!window.confirm("Sign out on every device, including this one?")) return;
    setSigningOut(true);
    try {
      await apiClient.post("/auth/logout-all");
      logout();
    } catch (error) {
      toast.error(extractErrorMessage(error));
      setSigningOut(false);
    }
  }
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  async function onSubmit(values: FormValues) {
    try {
      const { data } = await apiClient.post<{ access_token: string; refresh_token: string }>("/auth/change-password", {
        current_password: values.current_password,
        new_password: values.new_password,
      });
      // Every other session was signed out; this one continues with fresh tokens.
      setTokens(data.access_token, data.refresh_token);
      toast.success("Password changed", { description: "You were signed out on your other devices." });
      reset();
    } catch (error) {
      toast.error(extractErrorMessage(error));
    }
  }

  return (
    <div className="flex max-w-md flex-col gap-8">
      <div>
        <div className="eyebrow mb-3">Settings</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">Account</h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          {user?.full_name} · {user?.email}
        </p>
      </div>

      <section>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">Organizations</h2>
        <ul className="flex flex-col gap-1 text-sm">
          {user?.memberships.map((m) => (
            <li key={m.organization_id} className="flex justify-between rounded-md bg-muted/60 px-3 py-2">
              <span>{m.organization_name}</span>
              <span className="text-muted-foreground">{m.role}</span>
            </li>
          ))}
        </ul>
      </section>

      <form onSubmit={handleSubmit(onSubmit)} className="card-pad flex flex-col gap-4" noValidate>
        <h2 className="text-sm font-semibold">Change password</h2>
        {(
          [
            ["current_password", "Current password"],
            ["new_password", "New password"],
            ["confirm_password", "Confirm new password"],
          ] as const
        ).map(([name, label]) => (
          <label key={name} className="flex flex-col gap-1 text-sm">
            <span>{label}</span>
            <input {...register(name)} type="password" data-testid={name} className="input" />
            {errors[name] && (
              <span role="alert" className="text-xs text-danger">
                {errors[name]?.message}
              </span>
            )}
          </label>
        ))}
        <button
          type="submit"
          disabled={isSubmitting}
          data-testid="change-password-button"
          className="btn-primary"
        >
          {isSubmitting ? "Saving…" : "Change password"}
        </button>
      </form>

      <section className="card-pad flex flex-col gap-3">
        <h2 className="text-sm font-semibold">Sessions</h2>
        <p className="text-sm text-muted-foreground">
          Lost a device or signed in on a shared computer? End every session at once. You will need to sign in again.
        </p>
        <button
          type="button"
          onClick={signOutEverywhere}
          disabled={signingOut}
          data-testid="logout-all-button"
          className="btn-secondary self-start"
        >
          {signingOut ? "Signing out…" : "Sign out of all devices"}
        </button>
      </section>
    </div>
  );
}
