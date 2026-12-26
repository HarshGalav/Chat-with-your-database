"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { AuthCard } from "@/components/auth-card";
import { api } from "@/lib/api";

function Verify() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"working" | "done" | string>(token ? "working" : "This link is incomplete.");
  const sent = useRef(false); // React may run effects twice in development; the token works once

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true;
    api
      .verifyEmail(token)
      .then(() => setState("done"))
      .catch((e: unknown) => setState(e instanceof Error ? e.message : "Could not confirm your email."));
  }, [token]);

  return (
    <AuthCard title="Confirm your email">
      {state === "working" ? (
        <p role="status">Confirming…</p>
      ) : state === "done" ? (
        <p role="status">Your email is confirmed. You can now connect your own databases.</p>
      ) : (
        <p role="alert" className="text-destructive">
          {state} Sign in and ask for a new link on the Account page.
        </p>
      )}
      <Link href="/chat" className="text-sm underline underline-offset-4">
        Go to the app
      </Link>
    </AuthCard>
  );
}

export default function VerifyPage() {
  return (
    <Suspense>
      <Verify />
    </Suspense>
  );
}
