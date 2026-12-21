"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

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
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6">
      <h1 className="mb-1 text-2xl font-semibold">Sign in to NEXUS AI</h1>
      <p className="mb-6 text-sm text-foreground/60">Enter your credentials to continue.</p>

      <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
        <label className="flex flex-col gap-1 text-sm">
          <span>Email</span>
          <input {...register("email")} data-testid="email" type="email" className="input" />
          {errors.email && (
            <span role="alert" className="text-xs text-red-400">
              {errors.email.message}
            </span>
          )}
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span>Password</span>
          <input {...register("password")} data-testid="password" type="password" className="input" />
          {errors.password && (
            <span role="alert" className="text-xs text-red-400">
              {errors.password.message}
            </span>
          )}
        </label>

        <button
          type="submit"
          disabled={isSubmitting}
          data-testid="submit"
          className="mt-2 rounded-md bg-white/90 px-4 py-2 font-medium text-background disabled:opacity-50"
        >
          {isSubmitting ? "Signing in…" : "Sign in"}
        </button>
      </form>

      <p className="mt-6 text-sm text-foreground/60">
        No account yet?{" "}
        <Link href="/register" className="underline">
          Create one
        </Link>
      </p>
    </main>
  );
}
