"use client";

import { CircleUser, Database, LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, type User } from "@/lib/api";
import { cn } from "@/lib/utils";

const UserContext = createContext<User | null>(null);
export const useUser = () => useContext(UserContext);

const NAV = [
  { href: "/chat", label: "Chat" },
  { href: "/schema", label: "Schema" },
  { href: "/history", label: "History" },
  { href: "/connections", label: "Databases" },
];

/** Header and sign-in check for every signed-in page. Redirects to /login without a session. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .me()
      .then(setUser)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setError("Can't reach the server. Is the API running?");
      });
  }, [router]);

  async function logout() {
    await api.logout();
    router.replace("/login");
  }

  return (
    <div className="flex h-dvh flex-col">
      <a href="#main" className="bg-background sr-only z-50 p-2 focus:not-sr-only focus:absolute">
        Skip to content
      </a>
      <header className="flex h-14 shrink-0 items-center gap-2 border-b px-3 sm:px-4">
        <Link href="/chat" className="mr-2 flex items-center gap-2 font-semibold">
          <Database className="size-5" aria-hidden />
          <span className="hidden sm:inline">Chat with your database</span>
        </Link>
        <nav aria-label="Main" className="flex min-w-0 gap-1 overflow-x-auto">
          {[...NAV, ...(user?.is_admin ? [{ href: "/admin", label: "Admin" }] : [])].map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={pathname === item.href ? "page" : undefined}
              className={cn(
                "shrink-0 rounded-md px-2 py-1.5 text-sm sm:px-2.5",
                pathname === item.href ? "bg-muted font-medium" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-1">
          {user && (
            <span className="text-muted-foreground hidden max-w-48 truncate text-sm md:inline">
              {user.is_guest ? "Demo account" : user.email}
            </span>
          )}
          <ThemeToggle />
          <Button asChild variant="ghost" size="icon" aria-label="Account">
            <Link href="/account" aria-current={pathname === "/account" ? "page" : undefined}>
              <CircleUser className="size-4" />
            </Link>
          </Button>
          <Button variant="ghost" size="icon" aria-label="Sign out" onClick={logout}>
            <LogOut className="size-4" />
          </Button>
        </div>
      </header>
      {user && user.email_enabled && !user.is_guest && !user.email_verified && (
        <p className="bg-muted border-b px-4 py-1.5 text-center text-sm">
          Confirm your email: we sent a link to {user.email}.{" "}
          <Link href="/account" className="underline underline-offset-2">
            Resend it
          </Link>
        </p>
      )}
      <main id="main" className="min-h-0 flex-1">
        {error ? (
          <p role="alert" className="text-destructive p-6">
            {error}
          </p>
        ) : user ? (
          <UserContext.Provider value={user}>{children}</UserContext.Provider>
        ) : (
          <div className="space-y-3 p-6" aria-busy="true" aria-label="Loading">
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-24 w-full max-w-2xl" />
          </div>
        )}
      </main>
    </div>
  );
}
