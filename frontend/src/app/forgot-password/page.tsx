"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, MailCheck, Mail } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { AuthShell, Field, FormError } from "@/components/auth-shell";
import { apiClient, extractErrorMessage } from "@/lib/api-client";

const schema = z.object({ email: z.string().email("Enter a valid email address") });
type FormValues = z.infer<typeof schema>;

export default function ForgotPasswordPage() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    setError,
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  async function onSubmit(values: FormValues) {
    try {
      await apiClient.post("/auth/forgot-password", values);
      setSentTo(values.email);
    } catch (error) {
      setError("root.server", { message: extractErrorMessage(error) });
    }
  }

  return (
    <AuthShell
      title="Reset your password"
      subtitle="Enter the email you sign in with and we'll send you a link to choose a new password."
      footer={
        <>
          Remembered it?{" "}
          <Link href="/login" className="link">
            Back to sign in
          </Link>
        </>
      }
    >
      {sentTo ? (
        <div className="card flex flex-col items-start gap-3 p-5" role="status" data-testid="forgot-password-sent">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-success/30 bg-success/10 text-success">
            <MailCheck className="h-5 w-5" />
          </span>
          <div>
            <div className="font-medium">Check your inbox</div>
            <p className="mt-1 text-sm text-muted-foreground">
              If <span className="text-foreground">{sentTo}</span> has an account, a reset link is on its way. It works once
              and expires in an hour. Don&apos;t see it? Check spam, or try again in a minute.
            </p>
          </div>
          <button type="button" className="link text-sm" onClick={() => setSentTo(null)}>
            Use a different email
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
          <Field label="Email" error={errors.email?.message} icon={Mail}>
            <input
              {...register("email")}
              data-testid="email"
              type="email"
              autoComplete="email"
              placeholder="you@company.com"
              className="input h-11 w-full"
            />
          </Field>
          <FormError message={errors.root?.server?.message} />
          <button type="submit" disabled={isSubmitting} data-testid="submit" className="btn-primary btn-lg mt-2 w-full">
            {isSubmitting ? "Sending…" : (
              <>
                Send reset link <ArrowRight className="h-4 w-4" />
              </>
            )}
          </button>
        </form>
      )}
    </AuthShell>
  );
}
