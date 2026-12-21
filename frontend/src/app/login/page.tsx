"use client";

import { ArrowRight, Lock, Mail } from "lucide-react";
import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { AuthShell, Field, FormError, PasswordInput } from "@/components/auth-shell";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { TokenResponse, UserOut } from "@/types/auth";

const schema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(1, "Password is required"),
});

type FormValues = z.infer<typeof schema>;

export default function LoginPage() {
  const router = useRouter();
  const setTokens = useAuthStore((s) => s.setTokens);
  const setUser = useAuthStore((s) => s.setUser);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    setError,
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  async function onSubmit(values: FormValues) {
    try {
      const { data } = await apiClient.post<TokenResponse>("/auth/login", values);
      setTokens(data.access_token, data.refresh_token);

      const me = await apiClient.get<UserOut>("/auth/me", {
        headers: { Authorization: `Bearer ${data.access_token}` },
      });
      setUser(me.data);

      // Return to where the user came from (e.g. an invite link), but only to
      // a same-site path - never an absolute or protocol-relative URL.
      const next = new URLSearchParams(window.location.search).get("next");
      router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard");
    } catch (error) {
      setError("root.server", { message: extractErrorMessage(error) });
    }
  }

  return (
    <AuthShell
      badge={<>👋 Good to see you again</>}
      title="Sign in to NEXUS AI"
      subtitle="Pick up your datasets, documents and agent runs where you left off."
      footer={
        <>
          No account yet?{" "}
          <Link href="/register" className="link">
            Create one
          </Link>
        </>
      }
    >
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
        <Field label="Password" error={errors.password?.message} icon={Lock}>
          <PasswordInput
            {...register("password")}
            data-testid="password"
            autoComplete="current-password"
            placeholder="••••••••"
            className="input h-11 w-full"
          />
        </Field>
        <FormError message={errors.root?.server?.message} />
        <button type="submit" disabled={isSubmitting} data-testid="submit" className="btn-primary btn-lg mt-2 w-full">
          {isSubmitting ? "Signing in…" : (
            <>
              Sign in <ArrowRight className="h-4 w-4" />
            </>
          )}
        </button>
      </form>
    </AuthShell>
  );
}
