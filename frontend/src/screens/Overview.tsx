import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { api, type Email, type Overview as Data } from "../api";
import { Approval } from "../Approval";
import { ago, deadline, plural, today, weekday } from "../format";
import { emailsLink, overviewLink, useRoute } from "../route";
import { Button, EmailRows, Notice, Panel, Problem, Skeleton, Tabs } from "../ui";
import { useTaskChange } from "./Tasks";

export function Overview() {
  const mailbox = useRoute().query.get("mailbox") ?? "";
  const overview = useQuery({
    queryKey: ["overview", mailbox],
    queryFn: () => api.overview(mailbox),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.counts.waiting ? 20_000 : 60_000),
  });
  const { data } = overview;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-muted">{today()}</p>
          <h1 className="mt-1 max-w-2xl text-2xl font-semibold text-balance sm:text-3xl">
            {data ? headline(data) : "Overview"}
          </h1>
        </div>
        {data?.mailboxes.some(({ status }) => status === "ACTIVE") && <Sync last={lastSync(data, mailbox)} />}
      </div>
      {data && data.mailboxes.length > 1 && (
        <Tabs
          label="Mailbox"
          items={[{ id: "", address: "All mailboxes" }, ...data.mailboxes].map(({ id, address }) => ({
            text: address,
            href: overviewLink(id),
            active: id === mailbox,
          }))}
        />
      )}
      {overview.error && <Problem error={overview.error} retry={() => void overview.refetch()} />}
      {data ? <Content data={data} mailbox={mailbox} /> : !overview.error && <Skeleton rows={5} />}
    </div>
  );
}

/** With several mailboxes, the one that was checked the longest ago. */
function lastSync({ mailboxes }: Data, chosen: string): string | null {
  const times = mailboxes
    .filter(({ id, status }) => status === "ACTIVE" && (!chosen || id === chosen))
    .map(({ last_synced_at }) => last_synced_at ?? "");
  return times.sort()[0] || null;
}

function headline({ mailboxes, counts }: Data): string {
  if (mailboxes.length === 0 && counts.total === 0) return "Connect a mailbox to begin";
  const mail = `${plural(counts.total, "email")} in the last 7 days`;
  if (counts.analysed === 0) return `${mail}, ${counts.today} today`;
  const parts = [
    counts.urgent > 0 && `${counts.urgent} urgent`,
    counts.needs_reply > 0 && `${counts.needs_reply} waiting for your reply`,
  ].filter(Boolean);
  return parts.length ? `${mail}: ${parts.join(", ")}` : `${mail}, nothing urgent`;
}

function Sync({ last }: { last: string | null }) {
  const queries = useQueryClient();
  const sync = useMutation({
    mutationFn: api.sync,
    onSuccess: async () => {
      // The worker needs a moment to fetch the mail
      await new Promise((done) => setTimeout(done, 4000));
      await queries.invalidateQueries();
    },
  });
  return (
    <div className="flex items-center gap-3 text-sm text-muted">
      <span role="status">{sync.error ? sync.error.message : last ? `Updated ${ago(last)}` : "Fetching your mail"}</span>
      <Button onClick={() => sync.mutate()} disabled={sync.isPending}>
        {sync.isPending ? "Checking" : "Check for new mail"}
      </Button>
    </div>
  );
}

function Content({ data, mailbox }: { data: Data; mailbox: string }) {
  const { counts } = data;
  const read = counts.analysed > 0;
  return (
    <>
      <Status data={data} />
      <Waiting />
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line lg:grid-cols-4">
        <Figure label="Emails" value={counts.total} note={`${counts.today} today`} href={emailsLink({ mailbox })} />
        <Figure label="Urgent" value={read ? counts.urgent : null} href={emailsLink({ show: "urgent", mailbox })} />
        <Figure label="Important" value={read ? counts.important : null} href={emailsLink({ show: "important", mailbox })} />
        <Figure label="Need a reply" value={read ? counts.needs_reply : null} href={emailsLink({ show: "reply", mailbox })} />
      </dl>
      {!mailbox && data.mailboxes.length > 1 && <EachMailbox mailboxes={data.mailboxes} />}
      <div className="grid items-start gap-6 lg:grid-cols-[1.6fr_1fr]">
        {read ? <Attention data={data} mailbox={mailbox} /> : <Latest mailbox={mailbox} several={data.mailboxes.length > 1} />}
        <div className="min-w-0 space-y-6">
          <Today mailbox={mailbox} />
          {data.deadlines.length > 0 && <Deadlines emails={data.deadlines} />}
          <PerDay days={data.days} />
          {counts.total > 0 && <Share title="Most mail from" rows={data.senders.map(({ sender, count }) => ({ name: sender.name || sender.address, count, href: emailsLink({ sender: sender.address, mailbox }) }))} />}
          {data.categories.length > 0 && <Share title="Gmail categories" rows={data.categories.map(({ category, count }) => ({ name: category.charAt(0) + category.slice(1).toLowerCase(), count }))} />}
        </div>
      </div>
    </>
  );
}

/** What is in each mailbox, in figures and in the words of today's briefing. */
function EachMailbox({ mailboxes }: Pick<Data, "mailboxes">) {
  const briefing = useQuery({ queryKey: ["briefing"], queryFn: api.briefing });
  const written = briefing.data?.content.mailboxes ?? [];
  return (
    <Panel title="Your mailboxes" link={<ManageMailboxes />}>
      <ul>
        {mailboxes.map(({ id, address, status, counts }) => {
          const wording = written.find((one) => one.id === id)?.wording;
          return (
            <li key={id} className="border-t border-line">
              <a href={overviewLink(id)} className="block space-y-1 px-5 py-3 hover:bg-sunken">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                  <span className="min-w-0 truncate font-semibold">{address}</span>
                  <span className={status === "ACTIVE" ? "text-muted" : "font-medium text-urgent"}>
                    {status === "ACTIVE" ? inFigures(counts) : "Needs a new sign-in"}
                  </span>
                </div>
                {wording && <p className="break-words">{wording}</p>}
              </a>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function inFigures({ total, urgent, needs_reply, analysed }: Data["counts"]): string {
  const parts = [plural(total, "email")];
  if (analysed > 0) parts.push(`${urgent} urgent`, `${needs_reply} to answer`);
  return parts.join(", ");
}

function ManageMailboxes() {
  return (
    <a href="#/integrations" className="text-sm font-medium text-accent hover:underline">
      Manage
    </a>
  );
}

function Status({ data: { mailboxes, counts } }: { data: Data }) {
  const link = "rounded-lg bg-brand px-4 py-2 font-semibold text-brand-ink ring-1 ring-white/20";
  if (mailboxes.length === 0) {
    return (
      <Notice title="No mailbox is connected" action={<a className={link} href="#/integrations">Connect a mailbox</a>}>
        Jarvis only reads. It cannot send, change or delete mail.
      </Notice>
    );
  }
  const stopped = mailboxes.filter(({ status }) => status === "NEEDS_REAUTH");
  if (stopped.length > 0) {
    return (
      <Notice title={`Sign in again: ${stopped.map(({ address }) => address).join(", ")}`} action={<a className={link} href="#/integrations">Open Integrations</a>}>
        New mail is not fetched there until you do. Mail that is already here stays.
      </Notice>
    );
  }
  if (counts.waiting > 0) {
    return (
      <Notice title={`The AI is reading ${plural(counts.waiting, "email")}`}>
        On your own computer this can take half a minute or more for each one. The figures grow as it goes.
      </Notice>
    );
  }
  if (counts.test_only > 0) {
    return (
      <Notice title="The AI model is off">
        {plural(counts.test_only, "email has", "emails have")} not been read by it, so priorities and summaries are missing.
        They fill in by themselves after you switch the model on.
      </Notice>
    );
  }
  return null;
}

/** Reminders that are due, and changes that Jarvis asks about. */
function Waiting() {
  const tasks = useQuery({ queryKey: ["tasks", "open"], queryFn: () => api.tasks("open"), refetchInterval: 60_000 });
  const approvals = useQuery({ queryKey: ["approvals"], queryFn: api.approvals, refetchInterval: 60_000 });
  const change = useTaskChange();
  const due = tasks.data?.items.filter(({ remind_at }) => remind_at && new Date(remind_at) <= new Date()) ?? [];
  return (
    <>
      {due.map((task) => (
        <Notice
          key={task.id}
          title={`Reminder: ${task.title}`}
          action={
            <div className="flex gap-3">
              <Button onClick={() => change.mutate({ id: task.id, changes: { status: "COMPLETED" } })}>Finished</Button>
              <Button onClick={() => change.mutate({ id: task.id, changes: { remind_at: null } })}>Hide</Button>
            </div>
          }
        >
          {task.due_at ? `Due ${deadline(task.due_at)}` : "You asked to be reminded of this."}
        </Notice>
      ))}
      {approvals.data?.items.map((approval) => <Approval key={approval.id} approval={approval} />)}
    </>
  );
}

function Today({ mailbox }: { mailbox: string }) {
  const briefing = useQuery({ queryKey: ["briefing"], queryFn: api.briefing });
  const tasks = useQuery({ queryKey: ["tasks", "open"], queryFn: () => api.tasks("open") });
  const items = tasks.data?.items ?? [];
  const wording = mailbox
    ? briefing.data?.content.mailboxes.find(({ id }) => id === mailbox)?.wording
    : briefing.data?.wording;
  return (
    <>
      {wording && (
        <Panel title="Daily briefing" link={<a href="#/briefing" className="text-sm font-medium text-accent hover:underline">Open</a>}>
          <div className="px-5 pb-4">
            <p className="line-clamp-5 break-words">{wording}</p>
          </div>
        </Panel>
      )}
      {items.length > 0 && (
        <Panel title={plural(items.length, "open task")} link={<a href="#/tasks" className="text-sm font-medium text-accent hover:underline">All tasks</a>}>
          <ul className="space-y-2 px-5 pb-4">
            {items.slice(0, 5).map(({ id, title, due_at }) => (
              <li key={id} className="flex items-baseline justify-between gap-4">
                <span className="truncate">{title}</span>
                {due_at && <span className="shrink-0 text-muted">{deadline(due_at)}</span>}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}

function Figure({ label, value, note, href }: { label: string; value: number | null; note?: string; href: string }) {
  return (
    <div className="relative bg-surface px-5 py-4 focus-within:bg-sunken hover:bg-sunken">
      <dt className="text-muted">
        {/* The link covers the whole tile */}
        <a href={href} className="after:absolute after:inset-0">
          {label}
        </a>
      </dt>
      <dd className="mt-1 text-3xl font-semibold">
        {value === null ? <span aria-label="Not known yet">–</span> : value.toLocaleString("en")}
        {note && <span className="ml-2 text-sm font-normal text-muted">{note}</span>}
      </dd>
    </div>
  );
}

function AllMail({ mailbox }: { mailbox: string }) {
  return (
    <a href={emailsLink({ mailbox })} className="text-sm font-medium text-accent hover:underline">
      All email
    </a>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="px-5 pt-1 pb-5 text-muted">{children}</p>;
}

function Attention({ data, mailbox }: { data: Data; mailbox: string }) {
  return (
    <Panel title="Needs your attention" link={<AllMail mailbox={mailbox} />}>
      {data.attention.length ? <EmailRows emails={data.attention} mailbox={data.mailboxes.length > 1 && !mailbox} /> : <Empty>Nothing is waiting for you.</Empty>}
    </Panel>
  );
}

function Deadlines({ emails }: { emails: Email[] }) {
  return (
    <Panel title="Coming deadlines">
      <ul className="space-y-2 px-5 pb-4">
        {emails.map(({ id, subject, analysis }) => (
          <li key={id} className="flex items-baseline justify-between gap-4">
            <a href={`#/emails/${id}`} className="truncate hover:underline">
              {subject || "(no subject)"}
            </a>
            <span className="shrink-0 text-muted">{analysis?.deadline && deadline(analysis.deadline)}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Latest({ mailbox, several }: { mailbox: string; several: boolean }) {
  const latest = useQuery({
    queryKey: ["emails", "latest", mailbox],
    queryFn: () => api.emails({ limit: "6", ...(mailbox && { mailbox }) }),
  });
  return (
    <Panel title="Latest email" link={<AllMail mailbox={mailbox} />}>
      {latest.data?.items.length ? (
        <EmailRows emails={latest.data.items} mailbox={several && !mailbox} />
      ) : (
        <Empty>{latest.error ? latest.error.message : latest.data ? "No mail yet." : "Loading"}</Empty>
      )}
    </Panel>
  );
}

function PerDay({ days }: { days: Data["days"] }) {
  const most = Math.max(1, ...days.map(({ count }) => count));
  return (
    <Panel title="Emails per day">
      <ol className="flex h-40 items-end px-5 pb-4">
        {days.map(({ day, count }) => (
          <li key={day} className="group flex h-full flex-1 flex-col items-center justify-end" title={`${weekday(day, "long")}: ${plural(count, "email")}`}>
            <span className="text-sm">{count}</span>
            <svg className="w-full max-w-6 flex-1 overflow-hidden text-bar group-hover:text-accent" viewBox="0 0 24 100" preserveAspectRatio="none" aria-hidden="true">
              <rect width="24" height={(count / most) * 100} y={100 - (count / most) * 100} fill="currentColor" />
            </svg>
            <span className="w-full border-t border-line pt-1 text-center text-sm text-muted">{weekday(day, "short")}</span>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function Share({ title, rows }: { title: string; rows: { name: string; count: number; href?: string }[] }) {
  return (
    <Panel title={title}>
      <ul className="space-y-2 px-5 pb-4">
        {rows.map(({ name, count, href }) => (
          <li key={href ?? name} className="flex items-baseline justify-between gap-4">
            {href ? (
              <a href={href} className="truncate hover:underline">
                {name}
              </a>
            ) : (
              <span>{name}</span>
            )}
            <span className="text-muted tabular-nums">{count}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
