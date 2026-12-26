import type { Metadata } from "next";
import Link from "next/link";

import { LegalPage } from "@/components/legal-page";

export const metadata: Metadata = { title: "Privacy · Chat with your database" };

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy" updated="26 December 2026">
      <p>
        Chat with your database is a personal project run by one developer. This page says plainly what it stores,
        what it sends elsewhere, and how to get your data out or deleted.
      </p>

      <h2>What is stored</h2>
      <ul>
        <li>Your email address and a hash of your password (argon2id). The password itself is never stored.</li>
        <li>Sign-in sessions, as hashes of random tokens.</li>
        <li>
          Your conversations: questions, the SQL, and the answers, including up to 1,000 result rows per answer, so you
          can reopen them later.
        </li>
        <li>A log of every query run for you, whether it ran or was refused, and your 👍/👎 ratings.</li>
        <li>
          For databases you connect: the host, database, user and password, encrypted with a key only the server
          has, plus your descriptions, notes and settings. The password is never sent back to your browser.
        </li>
        <li>If you add your own LLM key: the key, encrypted the same way.</li>
        <li>How many questions you asked each day, for the daily limit.</li>
      </ul>

      <h2>What is sent to the language model</h2>
      <p>To write SQL, each question is sent to a language model provider together with:</p>
      <ul>
        <li>the names, types, comments and your descriptions of the tables that look relevant, and your notes;</li>
        <li>common values and ranges from Postgres statistics, unless you turn this off for that database;</li>
        <li>your last few questions in the conversation, and SQL you marked 👍 on that database;</li>
        <li>
          after the query runs, up to 20 result rows to write a one-line summary, unless you turn summaries off for
          that database.
        </li>
      </ul>
      <p>
        The rest of your data is never sent. The provider is the one this server is set up with (on the hosted demo,
        Groq), or your own if you added a key. What the provider does with requests is covered by its own terms.
      </p>

      <h2>Other services</h2>
      <ul>
        <li>Hosting: Vercel (web app), Render (API) and Neon (Postgres database).</li>
        <li>Email, if enabled: Resend, to send confirmation and password-reset links.</li>
        <li>
          Error reports, if enabled: Sentry receives the error and where in the code it happened, never request data,
          cookies or your queries.
        </li>
        <li>No analytics, no advertising, no tracking cookies. The only cookie is the sign-in session.</li>
      </ul>

      <h2>What the operator sees</h2>
      <p>
        An admin page shows counts (questions per day, sign-ups, how many queries ran or were refused, ratings) and
        the slowest queries on the sample database. It shows nothing about databases you connect.
      </p>

      <h2>How long it is kept</h2>
      <ul>
        <li>Demo (guest) accounts and everything in them are deleted after 24 hours.</li>
        <li>
          Your data stays until you delete it. Deleting a conversation, a database connection or your account removes
          it from the app&apos;s database at once. The database host&apos;s backups may hold a copy for their restore
          window (hours to days, depending on the plan).
        </li>
      </ul>

      <h2>Your choices</h2>
      <p>
        On the <Link href="/account">Account</Link> page you can download everything stored about you as JSON, and
        delete your account. Questions: open an issue on the project&apos;s{" "}
        <a className="underline" href="https://github.com/HarshGalav/Chat-with-your-database">
          GitHub repository
        </a>
        .
      </p>
    </LegalPage>
  );
}
