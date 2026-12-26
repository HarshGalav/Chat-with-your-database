import { Database } from "lucide-react";
import Link from "next/link";

import { ThemeToggle } from "@/components/theme-toggle";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** The centred card used by the signed-out pages (verify, forgot, reset). */
export function AuthCard(props: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="absolute top-3 right-3">
        <ThemeToggle />
      </div>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <Link href="/login" className="mb-2 flex items-center gap-2">
            <Database className="size-5" aria-hidden />
            <span className="font-semibold">Chat with your database</span>
          </Link>
          <CardTitle>
            <h1>{props.title}</h1>
          </CardTitle>
          {props.description && <CardDescription>{props.description}</CardDescription>}
        </CardHeader>
        <CardContent className="space-y-4">{props.children}</CardContent>
      </Card>
    </main>
  );
}
