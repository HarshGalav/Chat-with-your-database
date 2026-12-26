import type { Metadata } from "next";
import Link from "next/link";

import { LegalPage } from "@/components/legal-page";

export const metadata: Metadata = { title: "Terms · Chat with your database" };

export default function TermsPage() {
  return (
    <LegalPage title="Terms" updated="26 December 2026">
      <p>
        By using Chat with your database you agree to these terms. They are short because the service is simple and
        free.
      </p>
      <h2>The service</h2>
      <ul>
        <li>It is a free, personal project, provided as is, with no warranty and no guaranteed uptime.</li>
        <li>
          Answers are written by a language model and can be wrong. Check the SQL before you rely on a result.
        </li>
        <li>Limits, such as questions per day, may change. Accounts that abuse the service may be removed.</li>
      </ul>
      <h2>Connecting a database</h2>
      <ul>
        <li>Only connect databases you are allowed to access, and only with a user that can read and not write.</li>
        <li>
          Don&apos;t connect databases holding data you may not share with a language model provider (see{" "}
          <Link href="/privacy">Privacy</Link> for exactly what is sent), or turn off sample values and summaries for
          them.
        </li>
        <li>You are responsible for the access you grant. The app checks it, but cannot vouch for it.</li>
      </ul>
      <h2>Not allowed</h2>
      <ul>
        <li>Trying to break into the service or other people&apos;s data, or to use it to reach other systems.</li>
        <li>Automated or bulk use that gets around the limits.</li>
      </ul>
    </LegalPage>
  );
}
