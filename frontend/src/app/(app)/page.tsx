"use client";

import { Check, Loader2, Menu, MessageSquarePlus, SendHorizontal, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { AnswerCard } from "@/components/answer-card";
import { ConnectionSelect, useConnections } from "@/components/connection-select";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, askStream, type Conversation, type DbConnection, type Message, type Stage, type Usage } from "@/lib/api";
import { cn } from "@/lib/utils";

const EXAMPLES = [
  "How many loans are 90+ days overdue?",
  "Monthly revenue from orders that were not cancelled",
  "Number of loans by product",
  "Which state has the most borrowers?",
  "What is the average interest rate for home loans?",
  "Show 20 customers with their city",
];

const STAGES: { key: Stage; label: string }[] = [
  { key: "choosing_tables", label: "Choosing tables" },
  { key: "writing_sql", label: "Writing SQL" },
  { key: "running", label: "Running the query" },
  { key: "summarizing", label: "Summarizing" },
];

export default function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [stages, setStages] = useState<Stage[] | null>(null); // non-null while a question is being answered
  const [error, setError] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const { connections, selected, select } = useConnections();
  const [usage, setUsage] = useState<Usage | null>(null);
  const refreshUsage = useCallback(() => {
    api
      .usage()
      .then(setUsage)
      .catch(() => setUsage(null));
  }, []);
  useEffect(refreshUsage, [refreshUsage]);
  // A conversation stays on the database it started on; the picker applies to new conversations.
  const activeConnectionId = conversations?.find((c) => c.id === activeId)?.connection_id ?? selected?.id ?? null;
  const activeConnection = connections?.find((c) => c.id === activeConnectionId) ?? null;

  const refreshConversations = useCallback(() => {
    api
      .conversations()
      .then(setConversations)
      .catch(() => setConversations([]));
  }, []);

  useEffect(refreshConversations, [refreshConversations]);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, stages]);

  async function openConversation(id: number) {
    setSheetOpen(false);
    setActiveId(id);
    setError(null);
    setLoadingMessages(true);
    try {
      setMessages((await api.conversation(id)).messages);
    } catch {
      setError("Could not load this conversation.");
    } finally {
      setLoadingMessages(false);
    }
  }

  function newConversation() {
    setSheetOpen(false);
    setActiveId(null);
    setMessages([]);
    setError(null);
  }

  async function removeConversation(id: number) {
    if (!window.confirm("Delete this conversation?")) return;
    await api.deleteConversation(id);
    if (id === activeId) newConversation();
    refreshConversations();
  }

  async function ask(question: string) {
    setError(null);
    setStages([]);
    const tempId = -Date.now();
    setMessages((m) => [
      ...m,
      { id: tempId, role: "user", content: question, payload: null, rating: null, created_at: "" },
    ]);
    try {
      const id = activeId ?? (await api.createConversation(selected?.id)).id;
      setActiveId(id);
      for await (const event of askStream(id, question)) {
        if (event.event === "stage") setStages((s) => [...(s ?? []), event.data.stage]);
        if (event.event === "error") setError(event.data.detail);
        if (event.event === "result") {
          const { message_id, ...answer } = event.data;
          setMessages((m) => [
            ...m,
            { id: message_id, role: "assistant", content: answer.summary ?? "", payload: answer, rating: null, created_at: "" },
          ]);
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setStages(null);
      refreshConversations();
      refreshUsage();
    }
  }

  const list = (
    <ConversationList
      conversations={conversations}
      activeId={activeId}
      onOpen={openConversation}
      onNew={newConversation}
      onDelete={removeConversation}
    />
  );

  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 border-r md:block" aria-label="Conversations">
        {list}
      </aside>
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Chat">
        <div className="flex items-center gap-2 border-b px-3 py-2">
          <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="sm" className="md:hidden">
                <Menu className="size-4" /> Conversations
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-72 p-0">
              <SheetTitle className="sr-only">Conversations</SheetTitle>
              {list}
            </SheetContent>
          </Sheet>
          <div className="ml-auto md:ml-0">
            <ConnectionSelect
              connections={connections}
              value={activeConnectionId}
              onChange={select}
              disabled={activeId !== null || stages !== null}
            />
          </div>
          {activeId !== null && (
            <span className="text-muted-foreground hidden text-xs sm:inline">Start a new conversation to switch.</span>
          )}
        </div>

        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-4 p-4">
            {loadingMessages ? (
              <div className="space-y-3" aria-busy="true" aria-label="Loading conversation">
                <Skeleton className="ml-auto h-10 w-2/3" />
                <Skeleton className="h-40 w-full" />
              </div>
            ) : messages.length === 0 && stages === null ? (
              <EmptyState connection={activeConnection} onPick={ask} />
            ) : (
              messages.map((m) =>
                m.role === "user" ? (
                  <div key={m.id} className="flex justify-end">
                    <p className="bg-primary text-primary-foreground max-w-[85%] rounded-2xl rounded-br-sm px-4 py-2">
                      {m.content}
                    </p>
                  </div>
                ) : m.payload ? (
                  <AnswerCard key={m.id} messageId={m.id} answer={m.payload} rating={m.rating} />
                ) : null,
              )
            )}
            {stages !== null && <Progress done={stages} />}
            {error && (
              <p role="alert" className="text-destructive text-sm">
                {error}
              </p>
            )}
            <div ref={bottom} />
          </div>
        </div>

        <Composer
          disabled={stages !== null}
          onSend={ask}
          left={usage?.daily_limit != null ? Math.max(0, usage.daily_limit - usage.questions_today) : null}
        />
      </section>
    </div>
  );
}

function ConversationList(props: {
  conversations: Conversation[] | null;
  activeId: number | null;
  onOpen: (id: number) => void;
  onNew: () => void;
  onDelete: (id: number) => void;
}) {
  return (
    <div className="flex h-full flex-col">
      <div className="p-3">
        <Button variant="outline" className="w-full justify-start" onClick={props.onNew}>
          <MessageSquarePlus className="size-4" /> New conversation
        </Button>
      </div>
      <div className="flex-1 overflow-y-auto px-2 pb-3">
        {props.conversations === null ? (
          <div className="space-y-2 p-1">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </div>
        ) : props.conversations.length === 0 ? (
          <p className="text-muted-foreground p-2 text-sm">No conversations yet.</p>
        ) : (
          <ul className="space-y-0.5">
            {props.conversations.map((c) => (
              <li key={c.id} className="group flex items-center">
                <button
                  className={cn(
                    "min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-left text-sm",
                    c.id === props.activeId ? "bg-muted font-medium" : "hover:bg-muted/60",
                  )}
                  aria-current={c.id === props.activeId ? "true" : undefined}
                  onClick={() => props.onOpen(c.id)}
                >
                  {c.title}
                </button>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-7 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                  aria-label={`Delete conversation: ${c.title}`}
                  onClick={() => props.onDelete(c.id)}
                >
                  <Trash2 className="size-3.5" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function EmptyState({ connection, onPick }: { connection: DbConnection | null; onPick: (question: string) => void }) {
  if (connection && connection.kind !== "sample") {
    return (
      <div className="py-8 text-center sm:py-16">
        <h1 className="text-2xl font-semibold tracking-tight">Ask about {connection.name}</h1>
        <p className="text-muted-foreground mx-auto mt-2 max-w-md text-sm">
          Questions run as read-only SQL on the {connection.schemas.join(", ")}{" "}
          {connection.schemas.length === 1 ? "schema" : "schemas"} of {connection.database}. See the Schema page for
          the tables the model can use.
        </p>
      </div>
    );
  }
  return (
    <div className="py-8 text-center sm:py-16">
      <h1 className="text-2xl font-semibold tracking-tight">What do you want to know?</h1>
      <p className="text-muted-foreground mx-auto mt-2 max-w-md text-sm">
        Ask about the lending book (loans, borrowers, repayments, branches) or the online store (orders, products,
        customers, refunds). Data is synthetic, as of 30 June 2025.
      </p>
      <div className="mx-auto mt-6 grid max-w-2xl gap-2 sm:grid-cols-2">
        {EXAMPLES.map((q) => (
          <button
            key={q}
            onClick={() => onPick(q)}
            className="hover:bg-muted rounded-lg border px-3 py-2 text-left text-sm transition-colors"
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}

function Progress({ done }: { done: Stage[] }) {
  const current = done.at(-1);
  return (
    <div className="rounded-lg border p-3" role="status" aria-live="polite">
      <ol className="space-y-1.5 text-sm">
        {STAGES.map(({ key, label }) => {
          const state = key === current ? "active" : done.includes(key) ? "done" : "waiting";
          return (
            <li key={key} className={cn("flex items-center gap-2", state === "waiting" && "text-muted-foreground")}>
              {state === "done" ? (
                <Check className="size-4 text-[var(--chart-1)]" aria-hidden />
              ) : state === "active" ? (
                <Loader2 className="size-4 animate-spin" aria-hidden />
              ) : (
                <span className="size-4" aria-hidden />
              )}
              {label}
              {state === "active" && <span className="sr-only">(in progress)</span>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Composer(props: { disabled: boolean; onSend: (question: string) => void; left: number | null }) {
  const { disabled, onSend, left } = props;
  const [text, setText] = useState("");
  const send = () => {
    const question = text.trim();
    if (!question || disabled) return;
    setText("");
    onSend(question);
  };
  return (
    <form
      className="border-t p-3"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <div className="mx-auto flex max-w-3xl items-end gap-2">
        <label htmlFor="question" className="sr-only">
          Your question
        </label>
        <Textarea
          id="question"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
          placeholder="Ask a question about the data…"
          maxLength={1000}
          rows={1}
          className="max-h-40 min-h-10 resize-none"
        />
        <Button type="submit" size="icon" disabled={disabled || !text.trim()} aria-label="Send question">
          <SendHorizontal className="size-4" />
        </Button>
      </div>
      <p className="text-muted-foreground mx-auto mt-1 max-w-3xl text-xs">
        Enter to send, Shift+Enter for a new line. Answers come from SQL you can inspect and edit.
        {left !== null && ` ${left} ${left === 1 ? "question" : "questions"} left today.`}
      </p>
    </form>
  );
}
