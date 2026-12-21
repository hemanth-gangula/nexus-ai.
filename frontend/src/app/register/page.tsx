"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { TokenResponse, UserOut } from "@/types/auth";

// Organization name is required only when creating a new organization; when
// registering through an invitation link, the user joins the inviting org.
const schema = z.object({
  organization_name: z.string().optional(),
  full_name: z.string().min(1, "Full name is required"),
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type FormValues = z.infer<typeof schema>;

export default function RegisterPage() {
  // useSearchParams needs a Suspense boundary in the App Router.
  return (
    <Suspense>
      <RegisterForm />
    </Suspense>
  );
}

function RegisterForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const inviteToken = searchParams.get("invite");
  const invitedEmail = searchParams.get("email") ?? "";
  const setTokens = useAuthStore((s) => s.setTokens);
  const setUser = useAuthStore((s) => s.setUser);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    setError,
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { email: invitedEmail } });

  async function onSubmit(values: FormValues) {
    if (!inviteToken && !values.organization_name?.trim()) {
      setError("organization_name", { message: "Organization name is required" });
      return;
    }
    try {
      const payload = inviteToken
        ? { full_name: values.full_name, email: values.email, password: values.password, invite_token: inviteToken }
        : values;
      const { data } = await apiClient.post<TokenResponse>("/auth/register", payload);
      setTokens(data.access_token, data.refresh_token);

      const me = await apiClient.get<UserOut>("/auth/me", {
        headers: { Authorization: `Bearer ${data.access_token}` },
      });
      setUser(me.data);

      toast.success("Account created");
      router.push("/dashboard");
    } catch (error) {
      toast.error(extractErrorMessage(error));
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6">
      <h1 className="mb-1 text-2xl font-semibold">Create your NEXUS AI account</h1>
      <p className="mb-6 text-sm text-foreground/60" data-testid="register-subtitle">
        {inviteToken
          ? "You'll join the organization that invited you."
          : "Sets up a new organization you own."}
      </p>

      <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
        {!inviteToken && (
          <Field label="Organization name" error={errors.organization_name?.message}>
            <input
              {...register("organization_name")}
              data-testid="organization_name"
              className="input"
              placeholder="Acme Corp"
            />
          </Field>
        )}
        <Field label="Full name" error={errors.full_name?.message}>
          <input {...register("full_name")} data-testid="full_name" className="input" placeholder="Ada Lovelace" />
        </Field>
        <Field label="Email" error={errors.email?.message}>
          <input
            {...register("email")}
            data-testid="email"
            type="email"
            className="input"
            placeholder="you@company.com"
            readOnly={!!inviteToken && !!invitedEmail}
          />
        </Field>
        <Field label="Password" error={errors.password?.message}>
          <input {...register("password")} data-testid="password" type="password" className="input" />
        </Field>

        <button
          type="submit"
          disabled={isSubmitting}
          data-testid="submit"
          className="mt-2 rounded-md bg-white/90 px-4 py-2 font-medium text-background disabled:opacity-50"
        >
          {isSubmitting ? "Creating account…" : "Create account"}
        </button>
      </form>

      <p className="mt-6 text-sm text-foreground/60">
        Already have an account?{" "}
        <Link href="/login" className="underline">
          Sign in
        </Link>
      </p>
    </main>
  );
}

function Field({
  label,
  error,
  children,
}: {
  label: string;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span>{label}</span>
      {children}
      {error && (
        <span role="alert" className="text-xs text-red-400">
          {error}
        </span>
      )}
    </label>
  );
}
