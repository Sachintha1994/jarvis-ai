import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { api, type Briefing as Data } from "../api";
import { deadline, plural, time, weekday } from "../format";
import { Button, EmptyCard, Heading, Notice, Panel, PriorityLabel, Problem, Skeleton } from "../ui";

export function Briefing() {
  const queries = useQueryClient();
  const write = useMutation({
    mutationFn: api.writeBriefing,
    onSuccess: () => queries.invalidateQueries({ queryKey: ["briefing"] }),
  });
  const briefing = useQuery({
    queryKey: ["briefing"],
    queryFn: api.briefing,
    // The very first briefing does not exist until the job starts
    refetchInterval: ({ state: { data } }) => (data?.writing || (!data && write.isSuccess) ? 5_000 : 60_000),
  });
  const preferences = useQuery({ queryKey: ["preferences"], queryFn: api.preferences });
  const { data } = briefing;
  const writing = write.isPending || (data ? data.writing : write.isSuccess);
  const at = preferences.data?.briefing_time.slice(0, 5) ?? "07:00";
  return (
    <div className="space-y-6">
      <Heading title="Daily briefing">
        <Button onClick={() => write.mutate()} disabled={writing}>
          {writing ? "Writing" : data ? "Write it again now" : "Write one now"}
        </Button>
      </Heading>
      <p className="text-muted">
        {preferences.data?.briefing_enabled === false ? "The daily briefing is off." : `Ready every day at ${at}, or when your computer is next on.`}{" "}
        {preferences.data?.briefing_email && preferences.data.may_send ? "It is also emailed to you." : "It is shown here and not sent anywhere."}{" "}
        <a href="#/settings" className="font-medium text-accent hover:underline">
          Change this
        </a>
      </p>
      {(briefing.error ?? write.error) && (
        <Problem error={(briefing.error ?? write.error)!} retry={() => void briefing.refetch()} />
      )}
      {briefing.isPending && <Skeleton rows={4} />}
      {data === null && <EmptyCard>There is no briefing yet.</EmptyCard>}
      {data?.writing && (
        <Notice title="The AI is writing">
          Its words appear here by themselves. On this computer that can take several minutes. You can leave this page.
        </Notice>
      )}
      {data && <Content data={data} />}
      {data && <Earlier except={data.briefing_date} />}
    </div>
  );
}

function Earlier({ except }: { except: string }) {
  const found = useQuery({ queryKey: ["briefings"], queryFn: api.briefings });
  const items = found.data?.items.filter(({ briefing_date }) => briefing_date !== except) ?? [];
  if (!items.length) return null;
  return (
    <Panel title="Earlier briefings">
      <ul className="overflow-hidden rounded-b-xl">
        {items.map(({ briefing_date, wording }) => (
          <li key={briefing_date} className="border-t border-line">
            <a href={`#/briefing/${briefing_date}`} className="block px-5 py-3 hover:bg-sunken">
              <p className="font-medium">{weekday(briefing_date, "long")}</p>
              {wording && <p className="line-clamp-2 break-words text-muted">{wording}</p>}
            </a>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export function EarlierBriefing({ day }: { day: string }) {
  const { data, error, refetch } = useQuery({ queryKey: ["briefing", day], queryFn: () => api.briefingOf(day) });
  return (
    <div className="space-y-6">
      <Heading title="Earlier briefing" />
      <a href="#/briefing" className="inline-block font-medium text-accent hover:underline">
        Back to the latest
      </a>
      {error ? <Problem error={error} retry={() => void refetch()} /> : data ? <Content data={data} /> : <Skeleton rows={4} />}
    </div>
  );
}

export function topLink({ type, id }: Data["content"]["top"][number]): string {
  return type === "EMAIL" ? `#/emails/${id}` : "#/tasks";
}

function Content({ data: { briefing_date, updated_at, wording, content } }: { data: Data }) {
  const { email, attention, tasks, top } = content;
  return (
    <>
      <section className="rounded-xl border border-line bg-surface p-5 sm:p-6">
        <p className="text-muted">
          {weekday(briefing_date, "long")}, written at {time(updated_at)}
        </p>
        {wording && <p className="mt-2 max-w-3xl text-lg leading-relaxed break-words">{wording}</p>}
        <h2 className="mt-5 font-semibold">{top.length ? "First of all" : "Nothing is waiting for you"}</h2>
        <ol className="mt-1 list-decimal space-y-1 pl-5">
          {top.map((item) => (
            <li key={item.id}>
              <a href={topLink(item)} className="break-words hover:underline">
                {item.title || "(no subject)"}
              </a>
            </li>
          ))}
        </ol>
      </section>
      {email.not_read > 0 && (
        <Notice title={`${plural(email.not_read, "new email has", "new emails have")} not been read by the AI yet`}>
          Urgent mail may be missing here. Write the briefing again when the AI has caught up.
        </Notice>
      )}
      {content.mailboxes.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-xl font-semibold">Each mailbox</h2>
          <div className="grid items-start gap-6 lg:grid-cols-2">
            {content.mailboxes.map((mailbox) => (
              <Panel key={mailbox.id} title={mailbox.address}>
                <div className="space-y-1 px-5 pb-4">
                  {mailbox.wording && <p className="break-words">{mailbox.wording}</p>}
                  <p className="text-muted">{figures(mailbox.email)}</p>
                </div>
                <Mail items={mailbox.mail} />
              </Panel>
            ))}
          </div>
        </section>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Panel title={content.mailboxes.length ? "All email" : "Email"} link={<span className="text-sm text-muted">Last 24 hours</span>}>
          <p className="px-5 pb-4">{figures(email)}</p>
          {/* With several mailboxes, each one lists its own mail above */}
          {content.mailboxes.length === 0 && <Mail items={attention} empty="No mail is waiting for you." />}
        </Panel>
        <div className="space-y-6">
          <Panel title="Tasks" link={<span className="text-sm text-muted">{content.open_tasks} open</span>}>
            <List empty="No open tasks.">
              {tasks.map((task) => (
                <li key={task.id} className="flex items-baseline justify-between gap-4 border-t border-line px-5 py-3">
                  <a href="#/tasks" className="min-w-0 break-words hover:underline">
                    {task.title}
                  </a>
                  {task.due_at && (
                    <span className={`shrink-0 text-sm ${task.due_today ? "font-medium text-urgent" : "text-muted"}`}>{deadline(task.due_at)}</span>
                  )}
                </li>
              ))}
            </List>
          </Panel>
        </div>
      </div>
    </>
  );
}

function figures({ total, urgent, important, needs_reply }: Data["content"]["email"]): string {
  const mail = plural(total, "new email");
  return total ? `${mail}, ${urgent} urgent and ${important} important. ${needs_reply} to answer.` : `${mail}.`;
}

function Mail({ items, empty = "" }: { items: Data["content"]["attention"]; empty?: string }) {
  if (!items.length && !empty) return null;
  return (
    <List empty={empty}>
      {items.map((item) => (
        <li key={item.id} className="border-t border-line">
          <a href={`#/emails/${item.id}`} className="block px-5 py-3 hover:bg-sunken">
            <p className="flex items-baseline justify-between gap-4">
              <span className="truncate font-medium">{item.subject || "(no subject)"}</span>
              {item.priority && item.priority !== "NORMAL" && <PriorityLabel priority={item.priority} />}
            </p>
            <p className="line-clamp-3 break-words text-muted">
              {item.sender}: {item.summary}
            </p>
          </a>
        </li>
      ))}
    </List>
  );
}

function List({ empty, children }: { empty: string; children: ReactNode[] }) {
  return children.length ? <ul className="overflow-hidden rounded-b-xl">{children}</ul> : <p className="px-5 pb-4 text-muted">{empty}</p>;
}
