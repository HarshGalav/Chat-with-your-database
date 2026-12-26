"use client";

import { ArrowRight, Database, Eye, Lock, MessageSquareText, ShieldCheck, Sparkles, Table2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const REPO = "https://github.com/HarshGalav/Chat-with-your-database";

export default function LandingPage() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Signed in already: go straight to the app.
  useEffect(() => {
    api
      .me()
      .then(() => router.replace("/chat"))
      .catch(() => undefined);
  }, [router]);

  async function tryDemo() {
    setBusy(true);
    setError(null);
    try {
      await api.guest();
      router.push("/chat");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the demo.");
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex h-14 max-w-5xl items-center gap-2 px-4">
        <Database className="size-5" aria-hidden />
        <span className="font-semibold">Chat with your database</span>
        <nav aria-label="Site" className="ml-auto flex items-center gap-1">
          <Link href="/privacy" className="text-muted-foreground hover:text-foreground hidden px-2 text-sm sm:inline">
            Privacy
          </Link>
          <Link href="/login" className="text-muted-foreground hover:text-foreground px-2 text-sm">
            Sign in
          </Link>
          <ThemeToggle />
        </nav>
      </header>

      <main>
        <section className="mx-auto max-w-3xl px-4 pt-12 pb-16 text-center sm:pt-20">
          <h1 className="text-3xl font-semibold tracking-tight text-balance sm:text-5xl">
            Ask your Postgres database questions in plain English
          </h1>
          <p className="text-muted-foreground mx-auto mt-4 max-w-xl text-lg text-balance">
            Get the answer as a table, a chart and the exact SQL that produced it. Every query is checked and runs
            read-only, so nothing can change your data.
          </p>
          <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
            <Button size="lg" onClick={tryDemo} disabled={busy}>
              <Sparkles className="size-4" /> Try the sample database
            </Button>
            <Button size="lg" variant="outline" asChild>
              <Link href="/login">
                Connect your database <ArrowRight className="size-4" />
              </Link>
            </Button>
          </div>
          <p className="text-muted-foreground mt-3 text-sm">The sample needs no sign-up. Free accounts can connect a database.</p>
          {error && (
            <p role="alert" className="text-destructive mt-2 text-sm">
              {error}
            </p>
          )}
        </section>

        <section aria-labelledby="how" className="bg-muted/40 border-y">
          <div className="mx-auto max-w-5xl px-4 py-14">
            <h2 id="how" className="text-center text-2xl font-semibold tracking-tight">
              How it works
            </h2>
            <ol className="mt-8 grid gap-6 sm:grid-cols-3">
              <Step icon={Lock} title="Connect with a read-only user">
                Postgres on Neon, Supabase, RDS or your own server. A login that can write is refused, and the app
                shows you the SQL to create a read-only one.
              </Step>
              <Step icon={MessageSquareText} title="Ask a question">
                “Monthly revenue from orders that weren’t cancelled.” Describe your tables in your own words, and
                answers you mark correct become examples.
              </Step>
              <Step icon={Table2} title="Check the answer">
                A table or chart, the SQL, and the assumptions made. Edit the SQL and run it again, or export CSV.
              </Step>
            </ol>
          </div>
        </section>

        <section aria-labelledby="safety" className="mx-auto max-w-5xl px-4 py-14">
          <div className="grid gap-10 md:grid-cols-2">
            <div>
              <h2 id="safety" className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
                <ShieldCheck className="size-6" aria-hidden /> Safe by construction
              </h2>
              <p className="text-muted-foreground mt-3">
                The model’s SQL is treated as untrusted. Four separate layers, each tested on its own:
              </p>
              <ul className="mt-4 space-y-2 text-sm">
                <li>A SQL parser allows exactly one SELECT, on allowed tables and functions only (78 attack tests).</li>
                <li>The SQL that runs is rebuilt from the checked parse tree, with a row limit.</li>
                <li>Each query runs in a read-only transaction that stops after 5 seconds.</li>
                <li>The database user itself can only read, and that is checked when you connect.</li>
              </ul>
            </div>
            <div>
              <h2 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
                <Eye className="size-6" aria-hidden /> Measured, not claimed
              </h2>
              <p className="text-muted-foreground mt-3">
                On 50 held-out test questions, a free 3-billion-parameter model running on a laptop answered 71.4% of
                the answerable ones correctly, judged by comparing results with hand-written SQL. Every run is saved,
                including the ones that didn’t go my way. The hosted demo uses a larger model, which hasn’t been
                measured yet.
              </p>
              <a className="mt-3 inline-block text-sm underline underline-offset-4" href={`${REPO}/blob/main/eval/RESULTS.md`}>
                See every saved evaluation run
              </a>
            </div>
          </div>
        </section>

        <section aria-labelledby="privacy" className="bg-muted/40 border-y">
          <div className="mx-auto max-w-3xl px-4 py-14">
            <h2 id="privacy" className="text-2xl font-semibold tracking-tight">
              What leaves your database
            </h2>
            <p className="text-muted-foreground mt-3">
              To write SQL, the language model sees your question, the names and descriptions of the relevant tables
              and columns, and, unless you turn them off, common values from Postgres statistics and up to 20 result
              rows for a one-line summary. Nothing else. Your password is encrypted and never sent back to the browser.
              You can download or delete everything at any time.
            </p>
            <Link href="/privacy" className="mt-3 inline-block text-sm underline underline-offset-4">
              Read the privacy page
            </Link>
          </div>
        </section>
      </main>

      <footer className="text-muted-foreground mx-auto flex max-w-5xl flex-wrap gap-x-4 gap-y-1 px-4 py-8 text-sm">
        <span>A free project by one developer.</span>
        <a href={REPO} className="hover:text-foreground underline-offset-4 hover:underline">
          Source code
        </a>
        <a href={`${REPO}/issues/new`} className="hover:text-foreground underline-offset-4 hover:underline">
          Send feedback
        </a>
        <Link href="/privacy" className="hover:text-foreground underline-offset-4 hover:underline">
          Privacy
        </Link>
        <Link href="/terms" className="hover:text-foreground underline-offset-4 hover:underline">
          Terms
        </Link>
      </footer>
    </div>
  );
}

function Step(props: { icon: typeof Lock; title: string; children: React.ReactNode }) {
  const Icon = props.icon;
  return (
    <li className="bg-background rounded-lg border p-5">
      <Icon className="size-5" aria-hidden />
      <h3 className="mt-3 font-medium">{props.title}</h3>
      <p className="text-muted-foreground mt-1 text-sm">{props.children}</p>
    </li>
  );
}
