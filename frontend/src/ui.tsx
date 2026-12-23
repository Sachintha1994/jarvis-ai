import { useEffect, useRef, useState, type ReactNode } from "react";

import type { Email, Priority } from "./api";
import { deadline, shortDate, time } from "./format";
import { Icon, type IconName } from "./icons";

/** For a button, and for a link that looks like one. `main` is the one thing the screen is for. */
export function buttonClass(main = false): string {
  const look = main
    ? "bg-action text-action-ink hover:opacity-85"
    : "border border-line bg-surface hover:border-edge hover:bg-sunken";
  return `inline-flex min-h-11 items-center justify-center gap-2 rounded-full px-5 py-2 font-medium whitespace-nowrap transition-colors disabled:opacity-60 md:min-h-10 ${look}`;
}

export function Button({
  children,
  onClick,
  disabled,
  type = "button",
  main = false,
  icon,
  busy = false,
}: {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  type?: "button" | "submit";
  main?: boolean;
  icon?: IconName;
  /** Turns the icon while something is under way */
  busy?: boolean;
}) {
  return (
    <button type={type} onClick={onClick} disabled={disabled} className={buttonClass(main)}>
      {(icon || busy) && <Icon name={busy ? "refresh" : icon!} className={`size-4.5 ${busy ? "motion-safe:animate-spin" : ""}`} />}
      {children}
    </button>
  );
}

export const FIELD = "min-h-11 w-full rounded-xl border border-edge bg-surface px-3 py-2 placeholder:text-muted disabled:opacity-60 md:min-h-10";
export const LINK = "font-medium text-accent decoration-edge underline underline-offset-4 hover:decoration-current hover:decoration-2";

/** A quiet action inside a list */
export function TextButton({
  children,
  onClick,
  disabled,
  danger = false,
  autoFocus = false,
}: {
  children: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
  autoFocus?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      autoFocus={autoFocus}
      className={`min-h-9 text-sm font-medium decoration-edge underline underline-offset-4 hover:decoration-current hover:decoration-2 disabled:opacity-60 ${danger ? "text-urgent" : "text-accent"}`}
    >
      {children}
    </button>
  );
}

export function IconButton({ icon, label, onClick }: { icon: IconName; label: string; onClick: () => void }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} className="grid size-10 place-items-center rounded-lg text-muted transition-colors hover:bg-sunken hover:text-ink">
      <Icon name={icon} />
    </button>
  );
}

/** Something that is on or off, with its name in front */
export function Switch({ children, checked, onChange, disabled }: { children: ReactNode; checked: boolean; onChange: () => void; disabled?: boolean }) {
  return (
    <label className="flex min-h-10 cursor-pointer items-center justify-between gap-4 font-medium">
      {children}
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        onChange={onChange}
        className="relative h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full bg-edge transition-colors before:absolute before:top-1 before:left-1 before:size-4 before:rounded-full before:bg-white before:transition checked:bg-accent checked:before:bg-knob checked:before:translate-x-5 disabled:opacity-60"
      />
    </label>
  );
}

/** Asks once more, on the page itself, before something is gone. */
export function ConfirmButton({ children, question, onConfirm, icon }: { children: string; question: string; onConfirm: () => void; icon?: IconName }) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return icon ? (
      <IconButton icon={icon} label={children} onClick={() => setAsking(true)} />
    ) : (
      <TextButton onClick={() => setAsking(true)}>{children}</TextButton>
    );
  }
  return (
    <span role="group" aria-label={question} className="flex flex-wrap items-center gap-x-4 text-sm">
      {question}
      <TextButton danger onClick={onConfirm}>
        Yes
      </TextButton>
      {/* The button that was pressed is gone, so the keyboard goes on from the safe answer */}
      <TextButton autoFocus onClick={() => setAsking(false)}>
        No
      </TextButton>
    </span>
  );
}

export function Heading({ title, children, note }: { title: string; children?: ReactNode; note?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-2xl font-medium text-balance sm:text-3xl">{title}</h1>
        {note && <p className="mt-1 max-w-2xl text-muted">{note}</p>}
      </div>
      {children}
    </div>
  );
}

export function EmptyCard({ children, icon = "check" }: { children: ReactNode; icon?: IconName }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-2xl border border-line bg-surface px-5 py-12 text-center">
      <span className="grid size-11 place-items-center rounded-full bg-lime text-lime-ink">
        <Icon name={icon} />
      </span>
      <p className="max-w-md text-muted">{children}</p>
    </div>
  );
}

export function SearchField({ label, value, onChange }: { label: string; value: string; onChange: (text: string) => void }) {
  return (
    <div className="relative w-full sm:w-80">
      <Icon name="search" className="pointer-events-none absolute top-1/2 left-3 size-4.5 -translate-y-1/2 text-muted" />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        maxLength={200}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={`${FIELD} pl-10`}
      />
    </div>
  );
}

/** The choices above a list. Each one is an address, so Back works. `scope` picks whose mail, the others filter it. */
export function Tabs({ label, items, scope = false }: { label: string; items: { text: string; href: string; active: boolean }[]; scope?: boolean }) {
  const row = useRef<HTMLElement>(null);
  const chosen = items.findIndex(({ active }) => active);
  useEffect(() => {
    // On a phone the row scrolls sideways, and the choice could be out of sight
    const tab = row.current?.children[chosen];
    if (row.current && tab instanceof HTMLElement) row.current.scrollLeft = tab.offsetLeft - row.current.clientWidth / 3;
  }, [chosen]);
  const look = (active: boolean) =>
    scope
      ? `border-b-2 px-1 py-2.5 ${active ? "border-accent text-ink" : "border-transparent text-muted hover:border-edge hover:text-ink"}`
      : `rounded-full border px-3.5 py-2 md:py-1.5 ${active ? "border-accent bg-action text-action-ink" : "border-line bg-surface hover:border-edge hover:bg-sunken"}`;
  return (
    <nav
      ref={row}
      aria-label={label}
      className={`relative flex overflow-x-auto [scrollbar-width:none] max-md:-mx-4 max-md:px-4 ${scope ? "gap-5 border-b border-line" : "gap-2 py-1"}`}
    >
      {items.map(({ text, href, active }) => (
        <a
          key={text}
          href={href}
          aria-current={active ? "true" : undefined}
          className={`shrink-0 font-medium whitespace-nowrap transition-colors focus-visible:-outline-offset-2 ${look(active)}`}
        >
          {text}
        </a>
      ))}
    </nav>
  );
}

export function Panel({ title, link, children }: { title: string; link?: ReactNode; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-2xl border border-line bg-surface">
      <div className="flex items-center justify-between gap-4 px-5 pt-4 pb-2">
        <h2 className="min-w-0 truncate text-base font-semibold" title={title}>
          {title}
        </h2>
        {link}
      </div>
      {children}
    </section>
  );
}

const NOTICES = {
  warning: { look: "bg-notice", mark: "text-important", icon: "alert" },
  info: { look: "bg-accent-soft", mark: "text-accent", icon: "spark" },
} as const;

/** A warning needs the owner. Info only says what is going on. */
export function Notice({ title, children, action, tone = "warning", icon }: { title: string; children: ReactNode; action?: ReactNode; tone?: keyof typeof NOTICES; icon?: IconName }) {
  const { look, mark, icon: usual } = NOTICES[tone];
  return (
    <div className={`flex flex-wrap items-center gap-x-6 gap-y-3 rounded-2xl px-5 py-4 ${look}`} role="status">
      <Icon name={icon ?? usual} className={`mt-0.5 size-5 self-start max-sm:hidden ${mark}`} />
      <div className="min-w-0 flex-1 basis-64 sm:-ml-2">
        <p className="font-semibold wrap-anywhere">{title}</p>
        <div>{children}</div>
      </div>
      {action}
    </div>
  );
}

export function Problem({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-4 rounded-2xl bg-urgent-soft px-5 py-4">
      <Icon name="alert" className="size-5 text-urgent" />
      <p className="flex-1 basis-60">{error.message}</p>
      <Button onClick={retry}>Try again</Button>
    </div>
  );
}

export function Skeleton({ rows }: { rows: number }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-3">
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="h-16 rounded-2xl bg-sunken motion-safe:animate-pulse" />
      ))}
    </div>
  );
}

/** A share of a whole. An SVG, because the page allows no inline styles. */
export function Meter({ part, whole, label }: { part: number; whole: number; label?: string }) {
  return (
    <svg
      viewBox="0 0 100 1"
      preserveAspectRatio="none"
      className="h-1.5 w-full rounded-full bg-sunken text-accent"
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    >
      <rect width={(part / Math.max(1, whole)) * 100} height="1" fill="currentColor" />
    </svg>
  );
}

/** The first letters of a name, to find a person in a long list faster */
export function Avatar({ name }: { name: string }) {
  const letters = name
    .split(/[\s@.]+/)
    .map((word) => word.match(/[\p{L}\p{N}]/u)?.[0] ?? "")
    .filter(Boolean)
    .slice(0, 2)
    .join("");
  return (
    <span aria-hidden="true" className="grid size-10 shrink-0 place-items-center rounded-full bg-sunken text-sm font-semibold text-muted uppercase">
      {letters || <Icon name="mail" className="size-4.5" />}
    </span>
  );
}

const TONES = {
  urgent: "bg-urgent-soft text-urgent",
  important: "bg-important-soft text-important",
  good: "bg-lime text-lime-ink",
  plain: "bg-sunken text-muted",
};
export type Tone = keyof typeof TONES;

export function Tag({ children, tone = "plain", icon }: { children: ReactNode; tone?: Tone; icon?: IconName }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-sm font-medium whitespace-nowrap ${TONES[tone]}`}>
      {icon && <Icon name={icon} className="size-3.5" />}
      {children}
    </span>
  );
}

export const PRIORITIES: Record<Priority, { label: string; tone: Tone; icon?: IconName }> = {
  URGENT: { label: "Urgent", tone: "urgent", icon: "alert" },
  IMPORTANT: { label: "Important", tone: "important", icon: "flag" },
  NORMAL: { label: "Normal", tone: "plain" },
  SPAM: { label: "Spam", tone: "plain", icon: "spam" },
};

export function PriorityLabel({ priority }: { priority: Priority }) {
  const { label, tone, icon } = PRIORITIES[priority];
  return (
    <Tag tone={tone} icon={icon}>
      {label}
    </Tag>
  );
}

/** What the model found, or why there is nothing yet. */
function Findings({ email, mailbox }: { email: Email; mailbox: boolean }) {
  const { analysis } = email;
  const reason = analysis ? undefined : { PENDING: "Waiting for the AI", FAILED: "The AI could not read this" }[email.processing_status as string];
  const special = email.priority !== null && email.priority !== "NORMAL";
  if (!reason && !special && !analysis?.requires_reply && !analysis?.deadline && !mailbox) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 pt-1.5 text-sm text-muted">
      {reason && <span>{reason}</span>}
      {special && <PriorityLabel priority={email.priority!} />}
      {analysis?.requires_reply &&
        (analysis.replied ? (
          <Tag icon="check">Answered</Tag>
        ) : (
          <Tag tone="good" icon="reply">
            Needs a reply
          </Tag>
        ))}
      {analysis?.deadline && <Tag icon="clock">Due {deadline(analysis.deadline)}</Tag>}
      {mailbox && <span className="min-w-0 truncate">In {email.mailbox}</span>}
    </div>
  );
}

/** `mailbox` names the mailbox, which helps only when there are several. `clock` is for lists where the day is a heading. */
export function EmailRow({ email, mailbox = false, clock = false }: { email: Email; mailbox?: boolean; clock?: boolean }) {
  const sender = email.sender.name || email.sender.address;
  return (
    <li className="border-t border-line first:border-t-0">
      <a href={`#/emails/${email.id}`} className="flex gap-3.5 px-4 py-3.5 transition-colors hover:bg-sunken focus-visible:-outline-offset-2 sm:px-5">
        <Avatar name={sender} />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline justify-between gap-4">
            <span className="truncate text-muted">{sender}</span>
            <time dateTime={email.received_at} className="shrink-0 text-sm text-muted">
              {clock ? time(email.received_at) : shortDate(email.received_at)}
            </time>
          </div>
          <p className="line-clamp-2 font-semibold break-words sm:line-clamp-1">{email.subject || "(no subject)"}</p>
          <p className="mt-0.5 line-clamp-2 max-w-[80ch] break-words text-muted">{email.analysis?.summary ?? email.snippet}</p>
          <Findings email={email} mailbox={mailbox} />
        </div>
      </a>
    </li>
  );
}

export function EmailRows({ emails, mailbox = false }: { emails: Email[]; mailbox?: boolean }) {
  return (
    <ul className="overflow-hidden rounded-b-2xl">
      {emails.map((email) => (
        <EmailRow key={email.id} email={email} mailbox={mailbox} />
      ))}
    </ul>
  );
}
