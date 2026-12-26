// Typed calls to the FastAPI backend. Next.js proxies /api/* to it (see next.config.ts),
// so requests are same-origin and the httpOnly session cookie is sent automatically.

export type User = {
  id: number;
  email: string;
  is_guest: boolean;
  is_admin: boolean;
  email_verified: boolean;
  email_enabled: boolean; // the server can send email (verification, password reset)
  llm: { provider: string; model: string } | null; // the user's own LLM key, if set
};
export type AdminStats = {
  totals: { users: number; guests_now: number; connected_databases: number };
  days: { day: string; questions: number; signups: number }[];
  outcomes_7d: { source: "llm" | "user"; status: string; count: number }[];
  ratings_30d: { up: number; down: number };
  slowest_sample_queries_7d: { sql: string; status: string; duration_ms: number; at: string }[];
};
export type Usage = { questions_today: number; daily_limit: number | null };
export type Conversation = { id: number; title: string; created_at: string; connection_id: number };

export type DbConnection = {
  id: number;
  kind: "sample" | "postgres";
  name: string;
  schemas: string[];
  notes: string;
  send_samples: boolean;
  summarize: boolean;
  host?: string;
  port?: number;
  database?: string;
  user?: string;
  created_at: string;
  refreshed_at: string | null;
};
export type ConnectionList = {
  connections: DbConnection[];
  can_connect: boolean;
  sslmodes: string[];
  read_only_sql: string;
};
export type ConnectionChanges = {
  name?: string;
  notes?: string;
  send_samples?: boolean;
  summarize?: boolean;
  descriptions?: Record<string, string>; // merged; "" removes one
  hidden?: string[]; // replaces
};
export type ConnectionForm = {
  host: string;
  port: number;
  database: string;
  user: string;
  password: string;
  sslmode: string;
};
export type Column = { name: string; kind: "number" | "date" | "boolean" | "text" };
export type Chart =
  | { type: "table" }
  | { type: "stat"; y: string }
  | { type: "line" | "bar"; x: string; y: string[] };

export type Answer = {
  status: "answered" | "clarify" | "unanswerable" | "failed";
  question: string;
  tables: string[];
  sql: string | null;
  assumptions: string[];
  clarifying_question: string | null;
  columns: Column[];
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
  chart: Chart;
  summary: string | null;
  error: string | null;
  retries: number;
  timings_ms: Record<string, number>;
};

export type Message = {
  id: number;
  role: "user" | "assistant";
  content: string;
  payload: Answer | null;
  rating: number | null;
  created_at: string;
};

export type RunResult = {
  sql: string;
  columns: Column[];
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
  chart: Chart;
  duration_ms: number;
};

export type SchemaColumn = {
  name: string;
  type: string;
  comment: string; // from the database
  description: string; // the owner's own, which replaces the comment in the prompt
  hidden: boolean;
  references: string | null;
};
export type SchemaTable = {
  schema: string;
  name: string;
  comment: string;
  description: string;
  hidden: boolean;
  columns: SchemaColumn[];
};

export type HistoryRow = {
  id: number;
  source: "llm" | "user";
  question: string | null;
  sql: string;
  status: "ok" | "rejected" | "db_error" | "timeout";
  validation_reason: string | null;
  error: string | null;
  row_count: number | null;
  retries: number;
  duration_ms: number | null;
  created_at: string;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init.headers },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body: { detail?: unknown } = await response.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) return "Please check the form: some fields are not valid.";
  } catch {
    // not JSON
  }
  return response.status === 429 ? "Too many requests. Please wait a minute." : `Request failed (${response.status})`;
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  me: () => request<User>("/auth/me"),
  login: (email: string, password: string) => post<User>("/auth/login", { email, password }),
  register: (email: string, password: string) => post<User>("/auth/register", { email, password }),
  guest: () => post<User>("/auth/guest"),
  logout: () => post<void>("/auth/logout"),
  verifyEmail: (token: string) => post<User>("/auth/verify", { token }),
  resendVerification: () => post<void>("/auth/verify/resend"),
  forgotPassword: (email: string) => post<void>("/auth/forgot", { email }),
  resetPassword: (token: string, password: string) => post<void>("/auth/reset", { token, password }),
  usage: () => request<Usage>("/auth/usage"),
  adminStats: () => request<AdminStats>("/admin/stats"),
  deleteAccount: (password: string) =>
    request<void>("/auth/me", { method: "DELETE", body: JSON.stringify({ password }) }),
  setLlmKey: (provider: string, model: string, apiKey: string) =>
    request<User>("/auth/llm-key", { method: "PUT", body: JSON.stringify({ provider, model, api_key: apiKey }) }),
  deleteLlmKey: () => request<User>("/auth/llm-key", { method: "DELETE" }),
  conversations: () => request<Conversation[]>("/conversations"),
  createConversation: (connectionId?: number) =>
    post<Conversation>("/conversations", { connection_id: connectionId }),
  conversation: (id: number) => request<{ id: number; title: string; messages: Message[] }>(`/conversations/${id}`),
  deleteConversation: (id: number) => request<void>(`/conversations/${id}`, { method: "DELETE" }),
  runSql: (sql: string, messageId?: number, connectionId?: number) =>
    post<RunResult>("/query/run", { sql, message_id: messageId, connection_id: connectionId }),
  schema: (connectionId?: number) =>
    request<SchemaTable[]>(connectionId ? `/schema?connection_id=${connectionId}` : "/schema"),
  connections: () => request<ConnectionList>("/connections"),
  testConnection: (form: ConnectionForm) => post<{ schemas: string[] }>("/connections/test", form),
  createConnection: (form: ConnectionForm & { name: string; schemas: string[]; notes: string }) =>
    post<DbConnection>("/connections", form),
  updateConnection: (id: number, changes: ConnectionChanges) =>
    request<DbConnection>(`/connections/${id}`, { method: "PATCH", body: JSON.stringify(changes) }),
  refreshConnection: (id: number) => post<DbConnection & { tables: number }>(`/connections/${id}/refresh`),
  deleteConnection: (id: number) => request<void>(`/connections/${id}`, { method: "DELETE" }),
  history: () => request<HistoryRow[]>("/history"),
  feedback: (messageId: number, rating: 1 | -1) => post<{ rating: number }>(`/messages/${messageId}/feedback`, { rating }),
};

export type Stage = "choosing_tables" | "writing_sql" | "running" | "summarizing";
export type AskEvent =
  | { event: "stage"; data: { stage: Stage } }
  | { event: "result"; data: Answer & { message_id: number } }
  | { event: "error"; data: { detail: string } }
  | { event: "done"; data: Record<string, never> };

/** POST a question and yield the server-sent events as they arrive. */
export async function* askStream(conversationId: number, question: string): AsyncGenerator<AskEvent> {
  const response = await fetch(`/api/conversations/${conversationId}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!response.ok || !response.body) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    let end: number;
    while ((end = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const event = /^event: (.*)$/m.exec(block)?.[1];
      const data = /^data: (.*)$/m.exec(block)?.[1];
      if (event && data) yield { event, data: JSON.parse(data) } as AskEvent;
    }
  }
}
