"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, Building2, Lock, Mail, User } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { AuthShell, Field, FormError, PasswordInput } from "@/components/auth-shell";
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
      setError("root.server", { message: extractErrorMessage(error) });
    }
  }

  return (
    <AuthShell
      badge={inviteToken ? <>✉️ You&apos;ve been invited</> : <>✨ Free to start, no card needed</>}
      title={inviteToken ? "Accept your invitation" : "Create your workspace"}
      subtitle={
        <span data-testid="register-subtitle">
          {inviteToken ? "You'll join the organization that invited you." : "Sets up a new organization you own."}
        </span>
      }
      footer={
        <>
          Already have an account?{" "}
          <Link href="/login" className="link">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
        {!inviteToken && (
          <Field label="Organization name" error={errors.organization_name?.message} icon={Building2}>
            <input
              {...register("organization_name")}
              data-testid="organization_name"
              placeholder="Acme Corp"
              className="input h-11 w-full"
            />
          </Field>
        )}
        <Field label="Full name" error={errors.full_name?.message} icon={User}>
          <input
            {...register("full_name")}
            data-testid="full_name"
            className="input h-11 w-full"
            placeholder="Ada Lovelace"
            autoComplete="name"
          />
        </Field>
        <Field label="Work email" error={errors.email?.message} icon={Mail}>
          <input
            {...register("email")}
            data-testid="email"
            type="email"
            className="input h-11 w-full"
            placeholder="you@company.com"
            autoComplete="email"
            readOnly={!!inviteToken && !!invitedEmail}
          />
        </Field>
        <Field label="Password" error={errors.password?.message} hint="At least 8 characters." icon={Lock}>
          <PasswordInput
            {...register("password")}
            data-testid="password"
            className="input h-11 w-full"
            autoComplete="new-password"
          />
        </Field>

        <FormError message={errors.root?.server?.message} />
        <button type="submit" disabled={isSubmitting} data-testid="submit" className="btn-primary btn-lg mt-2 w-full">
          {isSubmitting ? "Creating account…" : (
            <>
              Create account <ArrowRight className="h-4 w-4" />
            </>
          )}
        </button>
      </form>
    </AuthShell>
  );
}
