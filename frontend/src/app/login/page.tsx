"use client";

import { Database, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { api } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      router.replace("/chat");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="absolute top-3 right-3">
        <ThemeToggle />
      </div>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <div className="mb-2 flex items-center gap-2">
            <Database className="size-5" aria-hidden />
            <span className="font-semibold">Chat with your database</span>
          </div>
          <CardTitle>
            <h1>{mode === "login" ? "Sign in" : "Create an account"}</h1>
          </CardTitle>
          <CardDescription>Ask questions in plain English. Get a table, a chart and the exact SQL.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              submit(() => (mode === "login" ? api.login(email, password) : api.register(email, password)));
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-describedby="password-hint"
              />
              <p id="password-hint" className="text-muted-foreground text-xs">
                At least 8 characters.
              </p>
            </div>
            {error && (
              <p role="alert" className="text-destructive text-sm">
                {error}
              </p>
            )}
            <Button type="submit" className="w-full" disabled={busy}>
              {mode === "login" ? "Sign in" : "Create account"}
            </Button>
          </form>
          {mode === "login" && (
            <Link
              href="/forgot"
              className="text-muted-foreground hover:text-foreground block text-center text-sm underline-offset-4 hover:underline"
            >
              Forgot your password?
            </Link>
          )}
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground w-full text-center text-sm underline-offset-4 hover:underline"
            onClick={() => {
              setMode(mode === "login" ? "register" : "login");
              setError(null);
            }}
          >
            {mode === "login" ? "No account? Create one" : "Already have an account? Sign in"}
          </button>
          <div className="flex items-center gap-3">
            <Separator className="flex-1" />
            <span className="text-muted-foreground text-xs">or</span>
            <Separator className="flex-1" />
          </div>
          <Button variant="outline" className="w-full" disabled={busy} onClick={() => submit(api.guest)}>
            <Sparkles className="size-4" /> Try the demo
          </Button>
          <p className="text-muted-foreground text-center text-xs">
            The demo uses synthetic lending and store data. Demo accounts are deleted after 24 hours.
          </p>
          <p className="text-muted-foreground text-center text-xs">
            <Link href="/privacy" className="underline underline-offset-2">
              Privacy
            </Link>{" "}
            ·{" "}
            <Link href="/terms" className="underline underline-offset-2">
              Terms
            </Link>
          </p>
        </CardContent>
      </Card>
    </main>
  );
}
