import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { api, type Email, type Overview as Data } from "../api";
import { Approval } from "../Approval";
import { ago, deadline, plural, today, weekday } from "../format";
import { Icon, type IconName } from "../icons";
import { emailsLink, overviewLink, useRoute } from "../route";
import { Button, buttonClass, EmailRows, LINK, Meter, Notice, Panel, Problem, Skeleton, Tabs, Tag } from "../ui";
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
          <h1 className="mt-0.5 text-2xl font-semibold text-balance sm:text-3xl">
            {data ? headline(data) : "Overview"}
          </h1>
        </div>
        {data?.mailboxes.some(({ status }) => status === "ACTIVE") && <Sync last={lastSync(data, mailbox)} />}
      </div>
      {data && data.mailboxes.length > 1 && (
        <Tabs
          scope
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
  if (counts.analysed === 0) return `${plural(counts.today, "new email")} today`;
  const parts = [
    counts.urgent > 0 && plural(counts.urgent, "urgent email"),
    counts.needs_reply > 0 && `${counts.needs_reply} waiting for your reply`,
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : "Nothing urgent in your mail";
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
      <Button icon="refresh" busy={sync.isPending} onClick={() => sync.mutate()} disabled={sync.isPending}>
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
      <section aria-labelledby="week">
        <h2 id="week" className="mb-2 font-medium text-muted">
          Last 7 days
        </h2>
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line lg:grid-cols-4">
          <Figure label="Emails" icon="mail" value={counts.total} note={`${counts.today} today`} href={emailsLink({ mailbox })} />
          <Figure label="Urgent" icon="alert" tone="text-urgent" value={read ? counts.urgent : null} href={emailsLink({ show: "urgent", mailbox })} />
          <Figure label="Important" icon="flag" tone="text-important" value={read ? counts.important : null} href={emailsLink({ show: "important", mailbox })} />
          <Figure label="Need a reply" icon="reply" tone="text-accent" value={read ? counts.needs_reply : null} href={emailsLink({ show: "reply", mailbox })} />
        </dl>
      </section>
      <div className="grid items-start gap-6 lg:grid-cols-[1.7fr_1fr]">
        <div className="min-w-0 space-y-6">
          {read ? <Attention data={data} mailbox={mailbox} /> : <Latest mailbox={mailbox} several={data.mailboxes.length > 1} />}
          {!mailbox && data.mailboxes.length > 1 && <EachMailbox mailboxes={data.mailboxes} />}
        </div>
        <div className="min-w-0 space-y-6">
          <Today mailbox={mailbox} />
          {data.deadlines.length > 0 && <Deadlines emails={data.deadlines} />}
        </div>
      </div>
      {counts.total > 0 && (
        <div className="grid items-start gap-6 md:grid-cols-2 lg:grid-cols-3">
          <PerDay days={data.days} />
          <Share title="Most mail from" rows={data.senders.map(({ sender, count }) => ({ name: sender.name || sender.address, count, href: emailsLink({ sender: sender.address, mailbox }) }))} />
          {data.categories.length > 0 && <Share title="Gmail categories" rows={data.categories.map(({ category, count }) => ({ name: category.charAt(0) + category.slice(1).toLowerCase(), count }))} />}
        </div>
      )}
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
              <a href={overviewLink(id)} className="block space-y-1 px-5 py-3 transition-colors hover:bg-sunken focus-visible:-outline-offset-2">
                <p className="truncate font-medium" title={address}>
                  {address}
                </p>
                {wording && <p className="line-clamp-3 break-words">{wording}</p>}
                {status === "ACTIVE" ? <p className="text-sm text-muted">{inFigures(counts)}</p> : <Tag tone="urgent" icon="alert">Needs a new sign-in</Tag>}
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
    <a href="#/integrations" className={`shrink-0 text-sm ${LINK}`}>
      Manage
    </a>
  );
}

function Status({ data: { mailboxes, counts } }: { data: Data }) {
  if (mailboxes.length === 0) {
    return (
      <Notice tone="info" icon="mail" title="No mailbox is connected" action={<a className={buttonClass(true)} href="#/integrations">Connect a mailbox</a>}>
        Jarvis only reads. It cannot send, change or delete mail.
      </Notice>
    );
  }
  const stopped = mailboxes.filter(({ status }) => status === "NEEDS_REAUTH");
  if (stopped.length > 0) {
    return (
      <Notice title={`Sign in again: ${stopped.map(({ address }) => address).join(", ")}`} action={<a className={buttonClass(true)} href="#/integrations">Open Integrations</a>}>
        New mail is not fetched there until you do. Mail that is already here stays.
      </Notice>
    );
  }
  if (counts.waiting > 0) {
    return (
      <Notice tone="info" title={`The AI is reading your mail, ${plural(counts.waiting, "email")} to go`}>
        On your own computer this can take half a minute or more for each one. The figures grow as it goes.
        <span className="mt-3 block max-w-md">
          <Meter part={counts.analysed} whole={counts.analysed + counts.waiting} label={`${counts.analysed} of ${counts.analysed + counts.waiting} read`} />
        </span>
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
          icon="clock"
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
        <Panel title="Daily briefing" link={<a href="#/briefing" className={`shrink-0 text-sm ${LINK}`}>Open</a>}>
          <div className="px-5 pb-4">
            <p className="line-clamp-6 leading-relaxed break-words">{wording}</p>
          </div>
        </Panel>
      )}
      {items.length > 0 && (
        <Panel title={plural(items.length, "open task")} link={<a href="#/tasks" className={`shrink-0 text-sm ${LINK}`}>All tasks</a>}>
          <ul className="space-y-2 px-5 pb-4">
            {items.slice(0, 5).map(({ id, title, due_at }) => (
              <li key={id}>
                <p className="truncate" title={title}>
                  {title}
                </p>
                {due_at && (
                  <p className={`text-sm ${new Date(due_at) < new Date() ? "font-medium text-urgent" : "text-muted"}`}>
                    {new Date(due_at) < new Date() ? "Was due" : "Due"} {deadline(due_at)}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}

function Figure({ label, icon, tone = "text-muted", value, note, href }: { label: string; icon: IconName; tone?: string; value: number | null; note?: string; href: string }) {
  return (
    <div className="relative bg-surface px-5 py-4 transition-colors focus-within:bg-sunken hover:bg-sunken">
      <dt className="flex items-center gap-2 text-muted">
        <Icon name={icon} className={`size-4.5 ${value === 0 ? "text-muted" : tone}`} />
        {/* The link covers the whole tile */}
        <a href={href} className="after:absolute after:inset-0">
          {label}
        </a>
      </dt>
      <dd className="mt-1 text-3xl font-semibold tabular-nums">
        {value === null ? <span aria-label="Not known yet">–</span> : value.toLocaleString("en")}
        {note && <span className="ml-2 text-sm font-normal text-muted">{note}</span>}
      </dd>
    </div>
  );
}

function AllMail({ mailbox }: { mailbox: string }) {
  return (
    <a href={emailsLink({ mailbox })} className={`shrink-0 text-sm ${LINK}`}>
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
          <li key={id}>
            <a href={`#/emails/${id}`} className="block truncate underline-offset-4 hover:underline" title={subject}>
              {subject || "(no subject)"}
            </a>
            <p className="text-sm text-muted">{analysis?.deadline && `Due ${deadline(analysis.deadline)}`}</p>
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
      <ol className="flex h-44 items-end gap-2 px-5 pt-2 pb-4">
        {days.map(({ day, count }, index) => {
          const today = index === days.length - 1;
          return (
            <li key={day} className="group flex h-full flex-1 flex-col items-center justify-end" title={`${weekday(day, "long")}: ${plural(count, "email")}`}>
              <span className={`text-sm tabular-nums ${today ? "font-semibold" : "text-muted"}`}>{count}</span>
              <svg className={`mt-1 w-full max-w-8 flex-1 overflow-hidden ${today ? "text-accent" : "text-bar"}`} viewBox="0 0 24 100" preserveAspectRatio="none" aria-hidden="true">
                <rect width="24" height={(count / most) * 100} y={100 - (count / most) * 100} fill="currentColor" />
              </svg>
              <span className={`pt-1.5 text-center text-sm ${today ? "font-semibold" : "text-muted"}`}>{today ? "Today" : weekday(day, "short")}</span>
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

function Share({ title, rows }: { title: string; rows: { name: string; count: number; href?: string }[] }) {
  const most = Math.max(...rows.map(({ count }) => count));
  return (
    <Panel title={title}>
      <ul className="space-y-3 px-5 pt-1 pb-5">
        {rows.map(({ name, count, href }) => (
          <li key={href ?? name}>
            <div className="mb-1 flex items-baseline justify-between gap-4">
              {href ? (
                <a href={href} className="truncate underline-offset-4 hover:underline">
                  {name}
                </a>
              ) : (
                <span>{name}</span>
              )}
              <span className="text-muted tabular-nums">{count}</span>
            </div>
            <Meter part={count} whole={most} />
          </li>
        ))}
      </ul>
    </Panel>
  );
}
