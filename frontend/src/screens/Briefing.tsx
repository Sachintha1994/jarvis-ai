import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { api, type Briefing as Data } from "../api";
import { deadline, plural, time, weekday } from "../format";
import { Icon } from "../icons";
import { Button, EmptyCard, Heading, LINK, Notice, Panel, PriorityLabel, Problem, Skeleton } from "../ui";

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
  const when = (
    <>
      {preferences.data?.briefing_enabled === false ? "The daily briefing is off." : `Ready every day at ${at}, or when your computer is next on.`}{" "}
      {preferences.data?.briefing_email && preferences.data.may_send ? "It is also emailed to you." : "It is shown here and not sent anywhere."}{" "}
      <a href="#/settings" className={LINK}>
        Change this
      </a>
    </>
  );
  return (
    <div className="space-y-6">
      <Heading title="Daily briefing" note={when}>
        <Button icon="refresh" busy={writing} onClick={() => write.mutate()} disabled={writing}>
          {writing ? "Writing" : data ? "Write it again now" : "Write one now"}
        </Button>
      </Heading>
      {(briefing.error ?? write.error) && (
        <Problem error={(briefing.error ?? write.error)!} retry={() => void briefing.refetch()} />
      )}
      {briefing.isPending && <Skeleton rows={4} />}
      {data === null && <EmptyCard icon="briefing">There is no briefing yet.</EmptyCard>}
      {data?.writing && (
        <Notice tone="info" title="The AI is writing">
          Its words appear here by themselves. On this computer that can take several minutes. You can leave this page.
        </Notice>
      )}
      {data && (
        <Content data={data}>
          <Earlier except={data.briefing_date} />
        </Content>
      )}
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
            <a href={`#/briefing/${briefing_date}`} className="block px-5 py-3 transition-colors hover:bg-sunken focus-visible:-outline-offset-2">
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
      <div>
        <a href="#/briefing" className={`mb-2 inline-flex min-h-9 items-center gap-2 ${LINK}`}>
          <Icon name="back" className="size-4.5" />
          Latest briefing
        </a>
        <Heading title={/^\d{4}-\d\d-\d\d$/.test(day) ? weekday(day, "long") : "Earlier briefing"} />
      </div>
      {error ? <Problem error={error} retry={() => void refetch()} /> : data ? <Content data={data} /> : <Skeleton rows={4} />}
    </div>
  );
}

export function topLink({ type, id }: Data["content"]["top"][number]): string {
  return type === "EMAIL" ? `#/emails/${id}` : "#/tasks";
}

function Content({ data: { briefing_date, updated_at, wording, content }, children }: { data: Data; children?: ReactNode }) {
  const { email, attention, tasks, top, mailboxes } = content;
  return (
    <>
      <section className="grid rounded-xl border border-line bg-surface lg:grid-cols-[1.4fr_1fr]">
        <div className="p-5 sm:p-7">
          <p className="text-muted">
            {weekday(briefing_date, "long")}, written at {time(updated_at)}
          </p>
          {wording ? (
            <p className="mt-3 max-w-[60ch] text-lg leading-relaxed break-words sm:text-xl sm:leading-relaxed">{wording}</p>
          ) : (
            <p className="mt-3 max-w-[60ch] text-lg leading-relaxed">{figures(email)}</p>
          )}
        </div>
        <div className="border-t border-line p-5 sm:p-7 lg:border-t-0 lg:border-l">
          <h2 className="font-semibold">{top.length ? "Do these first" : "Nothing is waiting for you"}</h2>
          <ol className="mt-2 -mb-2">
            {top.map((item, index) => (
              <li key={item.id}>
                <a href={topLink(item)} className="group flex min-h-11 items-start gap-3 py-2">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-sm font-semibold text-accent tabular-nums">{index + 1}</span>
                  <span className="min-w-0 break-words underline-offset-4 group-hover:underline">
                    {item.title || "(no subject)"}
                    <span className="sr-only">{item.type === "EMAIL" ? ", email" : ", task"}</span>
                  </span>
                </a>
              </li>
            ))}
          </ol>
        </div>
      </section>
      {email.not_read > 0 && (
        <Notice title={`${plural(email.not_read, "new email has", "new emails have")} not been read by the AI yet`}>
          Urgent mail may be missing here. Write the briefing again when the AI has caught up.
        </Notice>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[1.7fr_1fr]">
        <div className="min-w-0 space-y-6">
          {/* With several mailboxes, each one lists its own mail */}
          {mailboxes.length === 0 && (
            <Panel title="Email" link={<span className="text-sm text-muted">Last 24 hours</span>}>
              <p className="px-5 pb-4 text-muted">{figures(email)}</p>
              <Mail items={attention} empty="No mail is waiting for you." />
            </Panel>
          )}
          {mailboxes.map((mailbox) => (
            <Panel key={mailbox.id} title={mailbox.address} link={<span className="shrink-0 text-sm text-muted">Last 24 hours</span>}>
              <div className="space-y-1 px-5 pb-4">
                {mailbox.wording && <p className="break-words">{mailbox.wording}</p>}
                <p className="text-muted">{figures(mailbox.email)}</p>
              </div>
              <Mail items={mailbox.mail} />
            </Panel>
          ))}
        </div>
        <div className="min-w-0 space-y-6">
          <Panel title="Tasks" link={<span className="text-sm text-muted">{content.open_tasks} open</span>}>
            <List empty="No open tasks.">
              {tasks.map((task) => (
                <li key={task.id} className="border-t border-line px-5 py-3">
                  <a href="#/tasks" className="break-words underline-offset-4 hover:underline">
                    {task.title}
                  </a>
                  {task.due_at && (
                    <p className={`text-sm ${task.due_today || new Date(task.due_at) < new Date() ? "font-medium text-urgent" : "text-muted"}`}>
                      Due {deadline(task.due_at)}
                    </p>
                  )}
                </li>
              ))}
            </List>
          </Panel>
          {children}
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
          <a href={`#/emails/${item.id}`} className="block px-5 py-3.5 transition-colors hover:bg-sunken focus-visible:-outline-offset-2">
            <p className="flex items-start justify-between gap-4">
              <span className="line-clamp-2 min-w-0 font-semibold break-words">{item.subject || "(no subject)"}</span>
              {item.priority && item.priority !== "NORMAL" && <PriorityLabel priority={item.priority} />}
            </p>
            <p className="mt-0.5 line-clamp-3 max-w-[80ch] break-words text-muted">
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
