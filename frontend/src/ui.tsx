import { useState, type ReactNode } from "react";

import type { Email, Priority } from "./api";
import { deadline, shortDate } from "./format";

export function Button({
  children,
  onClick,
  disabled,
  type = "button",
  main = false,
}: {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  type?: "button" | "submit";
  /** The one thing the screen is for */
  main?: boolean;
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`rounded-lg px-4 py-2 font-medium disabled:opacity-60 ${main ? "bg-brand text-brand-ink ring-1 ring-white/20 hover:opacity-90" : "border border-line bg-surface hover:bg-sunken"}`}
    >
      {children}
    </button>
  );
}

export const FIELD = "w-full rounded-lg border border-line bg-surface px-3 py-2";

/** A quiet action inside a list */
export function TextButton({ children, onClick, disabled }: { children: ReactNode; onClick: () => void; disabled?: boolean }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} className="py-1 text-sm font-medium text-accent hover:underline disabled:opacity-60">
      {children}
    </button>
  );
}

/** Asks once more, on the page itself, before something is gone. */
export function ConfirmButton({ children, question, onConfirm }: { children: string; question: string; onConfirm: () => void }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <TextButton onClick={() => setAsking(true)}>{children}</TextButton>;
  return (
    <span className="flex flex-wrap items-center gap-x-3 text-sm">
      {question}
      <TextButton onClick={onConfirm}>Yes</TextButton>
      <TextButton onClick={() => setAsking(false)}>No</TextButton>
    </span>
  );
}

export function Heading({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4">
      <h1 className="text-2xl font-semibold sm:text-3xl">{title}</h1>
      {children}
    </div>
  );
}

export function EmptyCard({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-line bg-surface px-5 py-8 text-center text-muted">{children}</p>;
}

/** The choices above a list. Each one is an address, so Back works. */
export function Tabs({ label, items }: { label: string; items: { text: string; href: string; active: boolean }[] }) {
  return (
    <nav aria-label={label} className="flex flex-wrap gap-2">
      {items.map(({ text, href, active }) => (
        <a
          key={text}
          href={href}
          aria-current={active ? "true" : undefined}
          className={`max-w-full truncate rounded-full border px-3.5 py-1.5 font-medium ${active ? "border-brand bg-brand text-brand-ink ring-1 ring-white/20" : "border-line bg-surface hover:bg-sunken"}`}
        >
          {text}
        </a>
      ))}
    </nav>
  );
}

export function Panel({ title, link, children }: { title: string; link?: ReactNode; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-xl border border-line bg-surface">
      <div className="flex items-baseline justify-between gap-4 px-5 pt-4 pb-2">
        <h2 className="font-semibold">{title}</h2>
        {link}
      </div>
      {children}
    </section>
  );
}

export function Notice({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-xl border border-line bg-notice px-5 py-4" role="status">
      <div className="min-w-0 flex-1 basis-72">
        <p className="font-semibold">{title}</p>
        <p className="text-muted">{children}</p>
      </div>
      {action}
    </div>
  );
}

export function Problem({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-4 rounded-xl border border-line bg-surface px-5 py-4">
      <p className="flex-1 basis-60">{error.message}</p>
      <Button onClick={retry}>Try again</Button>
    </div>
  );
}

export function Skeleton({ rows }: { rows: number }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-3">
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="h-16 rounded-xl bg-sunken motion-safe:animate-pulse" />
      ))}
    </div>
  );
}

const PRIORITIES: Record<Priority, { label: string; mark: string; tone: string }> = {
  URGENT: { label: "Urgent", mark: "!!", tone: "text-urgent" },
  IMPORTANT: { label: "Important", mark: "!", tone: "text-important" },
  NORMAL: { label: "Normal", mark: "", tone: "text-muted" },
  SPAM: { label: "Spam", mark: "×", tone: "text-muted" },
};

export function PriorityLabel({ priority }: { priority: Priority }) {
  const { label, mark, tone } = PRIORITIES[priority];
  return (
    <span className={`text-sm font-semibold whitespace-nowrap ${tone}`}>
      {mark && <span aria-hidden="true">{mark} </span>}
      {label}
    </span>
  );
}

/** What the model found, or why there is nothing yet. */
export function Findings({ email }: { email: Email }) {
  const { analysis } = email;
  if (!analysis) {
    const reason = { PENDING: "Waiting for the AI", FAILED: "The AI could not read this" }[email.processing_status as string];
    return reason ? <p className="text-sm text-muted">{reason}</p> : null;
  }
  const waiting = analysis.requires_reply && !analysis.replied;
  if (analysis.priority === "NORMAL" && !waiting && !analysis.deadline) return null;
  return (
    <p className="flex flex-wrap items-baseline gap-x-4 text-sm">
      {analysis.priority !== "NORMAL" && <PriorityLabel priority={analysis.priority} />}
      {waiting && <span className="font-medium">Needs a reply</span>}
      {analysis.requires_reply && analysis.replied && <span className="text-muted">Answered</span>}
      {analysis.deadline && <span className="text-muted">Due {deadline(analysis.deadline)}</span>}
    </p>
  );
}

/** `mailbox` names the mailbox, which helps only when there are several. */
export function EmailRow({ email, mailbox = false }: { email: Email; mailbox?: boolean }) {
  return (
    <li className="border-t border-line first:border-t-0">
      <a href={`#/emails/${email.id}`} className="block space-y-1 px-5 py-3 hover:bg-sunken">
        <div className="flex items-baseline justify-between gap-4">
          <span className="truncate font-semibold">{email.sender.name || email.sender.address}</span>
          <time dateTime={email.received_at} className="shrink-0 text-sm text-muted">
            {shortDate(email.received_at)}
          </time>
        </div>
        <p className="truncate">{email.subject || "(no subject)"}</p>
        <p className="line-clamp-2 text-muted">{email.analysis?.summary ?? email.snippet}</p>
        <Findings email={email} />
        {mailbox && <p className="truncate text-sm text-muted">In {email.mailbox}</p>}
      </a>
    </li>
  );
}

export function EmailRows({ emails, mailbox = false }: { emails: Email[]; mailbox?: boolean }) {
  return (
    <ul className="overflow-hidden rounded-b-xl">
      {emails.map((email) => (
        <EmailRow key={email.id} email={email} mailbox={mailbox} />
      ))}
    </ul>
  );
}
