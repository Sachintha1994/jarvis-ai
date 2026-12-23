export type Priority = "URGENT" | "IMPORTANT" | "NORMAL" | "SPAM";

export interface Sender {
  name: string;
  address: string;
}

export interface Analysis {
  /** What the AI said. The one that counts is the email's own. */
  priority: Priority;
  summary: string;
  requires_reply: boolean;
  replied: boolean;
  action_items: string[];
  deadline: string | null;
  deadline_text: string | null;
}

export interface Email {
  id: string;
  /** The address of your mailbox that it is in */
  mailbox: string;
  sender: Sender;
  subject: string;
  snippet: string;
  received_at: string;
  processing_status: "PENDING" | "ANALYSED" | "FAILED" | "NOT_NEEDED";
  /** null until the AI has read it or you have chosen one */
  priority: Priority | null;
  priority_set_by_owner: boolean;
  /** What you decided for all mail from this sender */
  sender_rule: Priority | null;
  analysis: Analysis | null;
}

export interface EmailDetail extends Email {
  body_text: string | null;
  draft: Draft | null;
}

/** A reply for you to copy. Jarvis cannot send it. */
export interface Draft {
  status: "WAITING" | "READY" | "FAILED";
  text: string | null;
  /** What you wanted it to say */
  wish: string | null;
  /** False while it only waits for the AI to have time */
  asked: boolean;
  problem: string | null;
  updated_at: string;
}

export interface SenderRule {
  id: string;
  sender: Sender;
  priority: Priority;
  email_count: number;
}

/** Something to show once as a notification */
export interface Alert {
  id: string;
  kind: "URGENT" | "DEADLINE";
  title: string;
  /** null for a task */
  sender: string | null;
  due_at: string | null;
  email_id: string | null;
}

export interface EmailPage {
  items: Email[];
  next_cursor: string | null;
}

export interface Mailbox {
  id: string;
  provider: "GMAIL" | "OUTLOOK" | "IMAP";
  address: string;
  status: "ACTIVE" | "NEEDS_REAUTH";
  last_synced_at: string | null;
  client_id: string | null;
  host: string | null;
  port: number | null;
  username: string | null;
}

export type NewMailbox =
  | { provider: "GMAIL"; address: string; client_id: string; client_secret: string }
  | { provider: "OUTLOOK"; address: string; client_id: string }
  | { provider: "IMAP"; address: string; host: string; port: number; username: string | null; password: string };

export interface Counts {
  total: number;
  today: number;
  urgent: number;
  important: number;
  needs_reply: number;
  analysed: number;
  waiting: number;
  failed: number;
  test_only: number;
}

export interface Overview {
  timezone: string;
  /** All of them, also when the figures are about one */
  mailboxes: (Mailbox & { counts: Counts })[];
  counts: Counts;
  days: { day: string; count: number }[];
  categories: { category: string; count: number }[];
  senders: { sender: Sender; count: number }[];
  attention: Email[];
  deadlines: Email[];
}

export interface User {
  email: string;
  timezone: string;
}

export type TaskPriority = "HIGH" | "MEDIUM" | "LOW";

export interface Task {
  id: string;
  title: string;
  notes: string | null;
  status: "PENDING" | "IN_PROGRESS" | "COMPLETED" | "CANCELLED";
  priority: TaskPriority;
  due_at: string | null;
  remind_at: string | null;
  source: "MANUAL" | "EMAIL" | "ASSISTANT";
  source_email_id: string | null;
  completed_at: string | null;
}

/** Times without an offset are read as the owner's. */
export type TaskChanges = Partial<Pick<Task, "title" | "notes" | "status" | "priority" | "due_at" | "remind_at">>;

export type Importance = "HIGH" | "NORMAL" | "LOW";

export interface Contact {
  id: string;
  name: string;
  addresses: string[];
  importance: Importance;
  importance_set_by_owner: boolean;
  notes: string | null;
  email_count: number;
  last_email_at: string | null;
}

export interface Approval {
  id: string;
  action_type: string;
  payload: { title?: string; due_at?: string | null; content?: string };
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED" | "EXECUTED" | "FAILED";
}

export interface Chat {
  id: string;
  title: string;
  updated_at: string;
}

export interface Message {
  id: string;
  role: "USER" | "ASSISTANT";
  content: string;
  created_at: string;
  sources: { id: string; subject: string }[];
  approval: Approval | null;
  status: "DONE" | "WAITING" | "FAILED";
  problem: string | null;
}

export interface Memory {
  id: string;
  content: string;
  created_at: string;
}

interface BriefingCounts {
  total: number;
  urgent: number;
  important: number;
  needs_reply: number;
  not_read: number;
}

interface BriefingMail {
  id: string;
  subject: string;
  sender: string;
  summary: string;
  priority: Priority | null;
}

export interface Briefing {
  briefing_date: string;
  updated_at: string;
  wording: string | null;
  /** The AI is still working on it */
  writing: boolean;
  content: {
    email: BriefingCounts;
    /** Empty with a single mailbox */
    mailboxes: { id: string; address: string; email: BriefingCounts; mail: BriefingMail[]; wording: string | null }[];
    open_tasks: number;
    attention: BriefingMail[];
    tasks: { id: string; title: string; priority: TaskPriority; due_at: string | null; due_today: boolean }[];
    top: { type: "EMAIL" | "TASK"; id: string; title: string }[];
  };
}

export interface Integrations {
  mailboxes: (Mailbox & { last_error: string | null })[];
  /** The Gmail address in .env, connected or not */
  main_address: string;
  google_redirect_uri: string;
  outlook_redirect_uri: string;
  model: {
    provider: "local" | "gemini" | "sample";
    last_used_at: string | null;
    last_model: string | null;
    last_error: string | null;
  };
}

export interface Preferences {
  briefing_enabled: boolean;
  briefing_time: string;
  /** Email it to the main Gmail */
  briefing_email: boolean;
  /** The permission was given at Google. It cannot be set here. */
  may_send: boolean;
  /** Write a reply draft for new mail that needs one, without being asked */
  draft_replies: boolean;
  /** Older mail is deleted from Jarvis. null keeps everything. */
  keep_mail_days: 90 | 180 | 365 | null;
}

export interface Delivery {
  day: string;
  recipient: string;
  status: "SENDING" | "SENT" | "FAILED" | "UNCERTAIN";
  attempts: number;
  error: string | null;
  sent_at: string | null;
}

interface Items<T> {
  items: T[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, init);
  } catch {
    throw new ApiError(0, "Jarvis is not answering. Check that it is running.");
  }
  if (!response.ok) {
    const problem: unknown = await response.json().catch(() => null);
    const detail =
      problem !== null && typeof problem === "object" && "detail" in problem
        ? String(problem.detail)
        : "Something went wrong.";
    throw new ApiError(response.status, detail);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (body === undefined) return request<T>(path, { method });
  return request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export const api = {
  me: () => request<User>("/auth/me"),
  logIn: (email: string, password: string) => send<void>("POST", "/auth/login", { email, password }),
  logOut: () => send<void>("POST", "/auth/logout"),
  overview: (mailbox: string) =>
    request<Overview>(`/dashboard/overview${mailbox && `?${new URLSearchParams({ mailbox })}`}`),
  emails: (params: Record<string, string>) =>
    request<EmailPage>(`/gmail/emails?${new URLSearchParams(params)}`),
  email: (id: string) => request<EmailDetail>(`/gmail/emails/${encodeURIComponent(id)}`),
  /** Changes it in Jarvis only. null goes back to what the AI said. */
  setPriority: (id: string, priority: Priority | null) =>
    send<EmailDetail>("PATCH", `/gmail/emails/${encodeURIComponent(id)}`, { priority }),
  draftReply: (id: string, wish: string) =>
    send<EmailDetail>("POST", `/gmail/emails/${encodeURIComponent(id)}/draft`, { wish: wish || null }),
  senderRules: () => request<Items<SenderRule>>("/sender-rules"),
  /** For all mail from an address, also what is already here */
  setSenderRule: (address: string, priority: Priority) => send<SenderRule>("PUT", "/sender-rules", { address, priority }),
  removeSenderRule: (id: string) => send<void>("DELETE", `/sender-rules/${id}`),
  /** Each one is given out once */
  takeAlerts: () => send<Items<Alert>>("POST", "/alerts/take"),
  sync: () => send<{ job_ids: string[] }>("POST", "/gmail/sync"),
  tasks: (view: "open" | "done") => request<Items<Task>>(`/tasks?view=${view}`),
  addTask: (task: TaskChanges) => send<Task>("POST", "/tasks", task),
  changeTask: (id: string, changes: TaskChanges) => send<Task>("PATCH", `/tasks/${id}`, changes),
  deleteTask: (id: string) => send<void>("DELETE", `/tasks/${id}`),
  contacts: (q: string) => request<Items<Contact>>(`/contacts?${new URLSearchParams({ limit: "200", ...(q && { q }) })}`),
  changeContact: (id: string, changes: Partial<Pick<Contact, "name" | "importance" | "notes">>) =>
    send<Contact>("PATCH", `/contacts/${id}`, changes),
  approvals: () => request<Items<Approval>>("/approvals?status=PENDING"),
  decide: (id: string, decision: "APPROVED" | "REJECTED") =>
    send<Approval>("POST", `/approvals/${id}/decision`, { decision }),
  chats: () => request<Items<Chat>>("/assistant/chats"),
  messages: (chatId: string) => request<Items<Message>>(`/assistant/chats/${encodeURIComponent(chatId)}`),
  ask: (message: string, chatId: string | null) =>
    send<{ chat_id: string }>("POST", "/assistant/chat", { message, chat_id: chatId }),
  memories: () => request<Items<Memory>>("/memory"),
  remember: (content: string) => send<Memory>("POST", "/memory", { content }),
  correct: (id: string, content: string) => send<Memory>("PATCH", `/memory/${id}`, { content }),
  forget: (id: string) => send<void>("DELETE", `/memory/${id}`),
  /** null when there is none yet */
  briefing: () =>
    request<Briefing>("/briefings/latest").catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }),
  briefingOf: (day: string) => request<Briefing>(`/briefings/${encodeURIComponent(day)}`),
  briefings: () => request<Items<Pick<Briefing, "briefing_date" | "wording">>>("/briefings"),
  deliveries: () => request<Items<Delivery>>("/briefings/deliveries"),
  writeBriefing: () => send<{ job_id: string }>("POST", "/briefings/generate"),
  job: (id: string) => request<{ status: "QUEUED" | "RUNNING" | "DONE" | "DEAD"; last_error: string | null }>(`/jobs/${id}`),
  integrations: () => request<Integrations>("/integrations"),
  addMailbox: (mailbox: NewMailbox) => send<Mailbox>("POST", "/mailboxes", mailbox),
  disconnectMailbox: (id: string) => send<{ confirmed: boolean }>("DELETE", `/mailboxes/${id}`),
  preferences: () => request<Preferences>("/preferences"),
  changePreferences: (changes: Partial<Omit<Preferences, "may_send">>) => send<Preferences>("PATCH", "/preferences", changes),
};

/** These leave Jarvis for the sign-in at Google or Microsoft. */
export const CONNECT_GMAIL = "/api/v1/gmail/auth";
export const ALLOW_SENDING = "/api/v1/gmail/allow-sending";
export const signInLink = (mailbox: string) => `/api/v1/mailboxes/${mailbox}/sign-in`;
