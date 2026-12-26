"use client";

import { Download, KeyRound, Loader2, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useUser } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type Usage, type User } from "@/lib/api";

const PROVIDERS = [
  { id: "groq", label: "Groq", model: "openai/gpt-oss-120b" },
  { id: "openai", label: "OpenAI", model: "" },
  { id: "openrouter", label: "OpenRouter", model: "openai/gpt-oss-120b" },
  { id: "gemini", label: "Google Gemini", model: "" },
];

export default function AccountPage() {
  const initial = useUser();
  const [user, setUser] = useState<User | null>(initial);
  const [usage, setUsage] = useState<Usage | null>(null);

  useEffect(() => {
    api.usage().then(setUsage).catch(() => setUsage(null));
  }, [user?.llm]);

  if (!user) return null;
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-2xl space-y-4 p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1 className="text-xl font-semibold">Account</h1>
          <a
            className="text-muted-foreground text-sm underline underline-offset-4"
            href="https://github.com/HarshGalav/Chat-with-your-database/issues/new"
          >
            Send feedback or report a problem
          </a>
        </div>
        <Card>
          <CardHeader>
            <CardTitle>{user.is_guest ? "Demo account" : user.email}</CardTitle>
            <CardDescription>
              {user.is_guest
                ? "Deleted automatically 24 hours after it was created."
                : !user.email_enabled
                  ? "Email is not set up on this server."
                  : user.email_verified
                    ? "Email confirmed."
                    : "Email not confirmed yet."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {!user.is_guest && user.email_enabled && !user.email_verified && <ResendLink />}
            {usage && (
              <p>
                {usage.daily_limit === null
                  ? `${usage.questions_today} questions today. No daily limit: you use your own key.`
                  : `${usage.questions_today} of ${usage.daily_limit} questions used today (resets at midnight UTC).`}
              </p>
            )}
          </CardContent>
        </Card>
        {!user.is_guest && <LlmKeyCard user={user} onChange={setUser} />}
        <DataCard user={user} />
      </div>
    </div>
  );
}

function ResendLink() {
  const [state, setState] = useState<"idle" | "sent" | string>("idle");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        variant="outline"
        onClick={() =>
          api
            .resendVerification()
            .then(() => setState("sent"))
            .catch((e: unknown) => setState(e instanceof Error ? e.message : "Could not send."))
        }
      >
        Send the confirmation link again
      </Button>
      {state === "sent" && <span role="status">Sent. Check your inbox.</span>}
      {state !== "idle" && state !== "sent" && (
        <span role="alert" className="text-destructive">
          {state}
        </span>
      )}
    </div>
  );
}

function LlmKeyCard({ user, onChange }: { user: User; onChange: (user: User) => void }) {
  const [provider, setProvider] = useState(user.llm?.provider ?? "groq");
  const [model, setModel] = useState(user.llm?.model ?? PROVIDERS[0].model);
  const [key, setKey] = useState("");
  const [state, setState] = useState<"idle" | "busy" | string>("idle");

  async function run(action: () => Promise<User>) {
    setState("busy");
    try {
      onChange(await action());
      setKey("");
      setState("idle");
    } catch (e) {
      setState(e instanceof Error ? e.message : "Could not save.");
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-4" aria-hidden /> Your own LLM key
        </CardTitle>
        <CardDescription>
          Optional. Questions then go to your provider with your key, and the daily limit no longer applies. The key is
          encrypted and never shown again.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {user.llm && (
          <p className="text-sm">
            Using <strong>{PROVIDERS.find((p) => p.id === user.llm?.provider)?.label}</strong>, model{" "}
            <code>{user.llm.model}</code>.
          </p>
        )}
        <form
          className="grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run(() => api.setLlmKey(provider, model, key));
          }}
        >
          <Label className="flex flex-col items-stretch gap-1.5">
            <span>Provider</span>
            <select
              className="border-input bg-background h-9 rounded-md border px-2 text-sm"
              value={provider}
              onChange={(e) => {
                setProvider(e.target.value);
                setModel(PROVIDERS.find((p) => p.id === e.target.value)?.model ?? "");
              }}
            >
              {PROVIDERS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </Label>
          <Label className="flex flex-col items-stretch gap-1.5">
            <span>Model</span>
            <Input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="The model name your provider lists"
              required
              maxLength={100}
            />
          </Label>
          <Label className="flex flex-col items-stretch gap-1.5 sm:col-span-2">
            <span>API key</span>
            <Input
              type="password"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              required
              minLength={10}
              autoComplete="off"
            />
          </Label>
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" size="sm" disabled={state === "busy"}>
              {state === "busy" && <Loader2 className="size-4 animate-spin" />} Save key
            </Button>
            {user.llm && (
              <Button type="button" size="sm" variant="ghost" onClick={() => run(api.deleteLlmKey)}>
                Remove key
              </Button>
            )}
          </div>
        </form>
        {state !== "idle" && state !== "busy" && (
          <p role="alert" className="text-destructive text-sm">
            {state}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function DataCard({ user }: { user: User }) {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    setError(null);
    try {
      await api.deleteAccount(password);
      router.replace("/login");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete the account.");
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Your data</CardTitle>
        <CardDescription>
          See <a className="underline" href="/privacy">Privacy</a> for what is stored and what is sent to the language
          model.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Button asChild variant="outline" size="sm">
          <a href="/api/auth/export" download>
            <Download className="size-4" /> Download my data (JSON)
          </a>
        </Button>
        {!confirming ? (
          <div>
            <Button variant="outline" size="sm" className="text-destructive" onClick={() => setConfirming(true)}>
              <Trash2 className="size-4" /> Delete my account
            </Button>
          </div>
        ) : (
          <form
            className="space-y-2 rounded-lg border p-3"
            onSubmit={(e) => {
              e.preventDefault();
              void remove();
            }}
          >
            <p className="text-sm">
              This deletes your account, connected databases, conversations, query history and ratings, right away. It
              can&apos;t be undone.
            </p>
            {!user.is_guest && (
              <Label className="flex flex-col items-stretch gap-1.5">
                <span>Your password</span>
                <Input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </Label>
            )}
            {error && (
              <p role="alert" className="text-destructive text-sm">
                {error}
              </p>
            )}
            <div className="flex gap-2">
              <Button type="submit" size="sm" variant="destructive">
                Delete everything
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
