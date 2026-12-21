"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { AuthShell, Field } from "@/components/auth-shell";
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
      toast.error(extractErrorMessage(error));
    }
  }

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to your NEXUS AI workspace."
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
        <Field label="Email" error={errors.email?.message}>
          <input
            {...register("email")}
            data-testid="email"
            type="email"
            autoComplete="email"
            placeholder="you@company.com"
            className="input"
          />
        </Field>
        <Field label="Password" error={errors.password?.message}>
          <input
            {...register("password")}
            data-testid="password"
            type="password"
            autoComplete="current-password"
            className="input"
          />
        </Field>
        <button type="submit" disabled={isSubmitting} data-testid="submit" className="btn-primary mt-2 h-10 w-full">
          {isSubmitting ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </AuthShell>
  );
}
