"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, Lock, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { AuthShell, Field, FormError, PasswordInput } from "@/components/auth-shell";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";

const schema = z
  .object({
    new_password: z.string().min(8, "Use at least 8 characters"),
    confirm_password: z.string(),
  })
  .refine((v) => v.new_password === v.confirm_password, { message: "Passwords do not match", path: ["confirm_password"] });
type FormValues = z.infer<typeof schema>;

type LinkState = "checking" | "valid" | "invalid";

export default function ResetPasswordPage() {
  const router = useRouter();
  const logout = useAuthStore((s) => s.logout);
  const [token, setToken] = useState<string | null>(null);
  const [linkState, setLinkState] = useState<LinkState>("checking");
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    setError,
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  useEffect(() => {
    const value = new URLSearchParams(window.location.search).get("token");
    setToken(value);
    if (!value) {
      setLinkState("invalid");
      return;
    }
    apiClient
      .post("/auth/reset-password/check", { token: value })
      .then(() => setLinkState("valid"))
      .catch(() => setLinkState("invalid"));
  }, []);

  async function onSubmit(values: FormValues) {
    try {
      await apiClient.post("/auth/reset-password", { token, new_password: values.new_password });
      // Every session was signed out on the server; clear this browser's too.
      logout();
      router.push("/login?reset=1");
    } catch (error) {
      setError("root.server", { message: extractErrorMessage(error) });
    }
  }

  return (
    <AuthShell
      title="Choose a new password"
      subtitle="You'll be signed out on every device and can sign in again with the new password."
      footer={
        <Link href="/login" className="link">
          Back to sign in
        </Link>
      }
    >
      {linkState === "checking" ? (
        <div className="h-40 animate-pulse rounded-xl bg-muted/40" />
      ) : linkState === "invalid" ? (
        <div className="card flex flex-col items-start gap-3 p-5" role="alert" data-testid="reset-link-invalid">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-warning/30 bg-warning/10 text-warning">
            <TriangleAlert className="h-5 w-5" />
          </span>
          <div>
            <div className="font-medium">This link no longer works</div>
            <p className="mt-1 text-sm text-muted-foreground">
              Reset links work once and expire after an hour. Request a new one and use the latest email.
            </p>
          </div>
          <Link href="/forgot-password" className="btn-primary btn-sm">
            Request a new link
          </Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
          <Field label="New password" error={errors.new_password?.message} icon={Lock}>
            <PasswordInput
              {...register("new_password")}
              data-testid="new_password"
              autoComplete="new-password"
              className="input h-11 w-full"
            />
          </Field>
          <Field label="Confirm new password" error={errors.confirm_password?.message} icon={Lock}>
            <PasswordInput
              {...register("confirm_password")}
              data-testid="confirm_password"
              autoComplete="new-password"
              className="input h-11 w-full"
            />
          </Field>
          <FormError message={errors.root?.server?.message} />
          <button type="submit" disabled={isSubmitting} data-testid="submit" className="btn-primary btn-lg mt-2 w-full">
            {isSubmitting ? "Saving…" : (
              <>
                Set new password <ArrowRight className="h-4 w-4" />
              </>
            )}
          </button>
        </form>
      )}
    </AuthShell>
  );
}
