"use client";

import Link from "next/link";
import { useState } from "react";

import { AuthCard } from "@/components/auth-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

export default function ForgotPage() {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "sent" | string>("idle");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setState("busy");
    try {
      await api.forgotPassword(email);
      setState("sent");
    } catch (err) {
      setState(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  return (
    <AuthCard title="Reset your password" description="We'll email you a link to choose a new one.">
      {state === "sent" ? (
        <p role="status">If an account exists for {email}, a link is on its way. It works for one hour.</p>
      ) : (
        <form className="space-y-3" onSubmit={submit}>
          <div className="space-y-1.5">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          {state !== "idle" && state !== "busy" && (
            <p role="alert" className="text-destructive text-sm">
              {state}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={state === "busy"}>
            Send link
          </Button>
        </form>
      )}
      <Link href="/login" className="text-sm underline underline-offset-4">
        Back to sign in
      </Link>
    </AuthCard>
  );
}
