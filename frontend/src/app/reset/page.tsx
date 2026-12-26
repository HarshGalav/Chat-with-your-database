"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AuthCard } from "@/components/auth-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

function Reset() {
  const token = useSearchParams().get("token") ?? "";
  const [password, setPassword] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done" | string>("idle");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setState("busy");
    try {
      await api.resetPassword(token, password);
      setState("done");
    } catch (err) {
      setState(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  return (
    <AuthCard title="Choose a new password">
      {state === "done" ? (
        <p role="status">Your password is changed and you are signed out everywhere. Sign in with the new one.</p>
      ) : (
        <form className="space-y-3" onSubmit={submit}>
          <div className="space-y-1.5">
            <Label htmlFor="password">New password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <p className="text-muted-foreground text-xs">At least 8 characters.</p>
          </div>
          {state !== "idle" && state !== "busy" && (
            <p role="alert" className="text-destructive text-sm">
              {state}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={state === "busy" || !token}>
            Change password
          </Button>
        </form>
      )}
      <Link href="/login" className="text-sm underline underline-offset-4">
        Sign in
      </Link>
    </AuthCard>
  );
}

export default function ResetPage() {
  return (
    <Suspense>
      <Reset />
    </Suspense>
  );
}
