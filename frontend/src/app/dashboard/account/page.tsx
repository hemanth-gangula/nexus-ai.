"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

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
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  async function onSubmit(values: FormValues) {
    try {
      await apiClient.post("/auth/change-password", {
        current_password: values.current_password,
        new_password: values.new_password,
      });
      toast.success("Password changed");
      reset();
    } catch (error) {
      toast.error(extractErrorMessage(error));
    }
  }

  return (
    <div className="flex max-w-md flex-col gap-8">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Account</h1>
        <p className="text-sm text-foreground/60">
          {user?.full_name} · {user?.email}
        </p>
      </div>

      <section>
        <h2 className="mb-3 text-sm font-medium text-foreground/70">Organizations</h2>
        <ul className="flex flex-col gap-1 text-sm">
          {user?.memberships.map((m) => (
            <li key={m.organization_id} className="flex justify-between rounded-md bg-white/5 px-3 py-2">
              <span>{m.organization_name}</span>
              <span className="text-foreground/60">{m.role}</span>
            </li>
          ))}
        </ul>
      </section>

      <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
        <h2 className="text-sm font-medium text-foreground/70">Change password</h2>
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
              <span role="alert" className="text-xs text-red-400">
                {errors[name]?.message}
              </span>
            )}
          </label>
        ))}
        <button
          type="submit"
          disabled={isSubmitting}
          data-testid="change-password-button"
          className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
        >
          {isSubmitting ? "Saving…" : "Change password"}
        </button>
      </form>
    </div>
  );
}
