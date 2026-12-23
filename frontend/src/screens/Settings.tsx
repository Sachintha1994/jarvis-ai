import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { ALLOW_SENDING, api, type Delivery, type Preferences, type User } from "../api";
import { time, weekday } from "../format";
import { applyTheme, savedTheme, type Theme } from "../theme";
import { buttonClass, ConfirmButton, FIELD, Heading, LINK, Problem, Skeleton, TextButton } from "../ui";

const THEMES: Record<Theme, string> = { system: "Same as this computer", light: "Light", dark: "Dark" };

export function Settings({ user }: { user: User }) {
  const [theme, setTheme] = useState(savedTheme);
  return (
    <div className="max-w-4xl space-y-6">
      <Heading title="Settings" />
      <div className="divide-y divide-line rounded-2xl border border-line bg-surface">
        <Section title="Daily briefing" note="A short summary of your mail and tasks.">
          <BriefingSettings />
        </Section>
        <Section title="Briefing by email" note="The same briefing in your inbox.">
          <EmailSettings />
        </Section>
        <Section title="Stored mail" note="How long Jarvis keeps its own copy.">
          <StoredMail />
        </Section>
        <Section title="Colours" note="Kept in this browser.">
          <fieldset className="grid gap-3 sm:grid-cols-3">
            <legend className="sr-only">Colours</legend>
            {(Object.keys(THEMES) as Theme[]).map((value) => (
              <label
                key={value}
                className={`flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2 transition-colors ${theme === value ? "border-accent bg-accent-soft font-medium" : "border-edge hover:bg-sunken"}`}
              >
                <input
                  type="radio"
                  name="theme"
                  checked={theme === value}
                  onChange={() => {
                    setTheme(value);
                    applyTheme(value);
                  }}
                  className="size-4 shrink-0 accent-accent"
                />
                {THEMES[value]}
              </label>
            ))}
          </fieldset>
        </Section>
        <Section title="Account">
          <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-[8rem_1fr]">
            <dt className="text-muted">Login</dt>
            <dd className="wrap-anywhere">{user.email}</dd>
            <dt className="text-muted">Timezone</dt>
            <dd>{user.timezone}</dd>
          </dl>
        </Section>
      </div>
    </div>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="grid gap-x-8 gap-y-4 p-5 sm:p-6 md:grid-cols-[14rem_1fr]">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        {note && <p className="text-muted">{note}</p>}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

function usePreferences() {
  const queries = useQueryClient();
  const saved = useQuery({ queryKey: ["preferences"], queryFn: api.preferences });
  const change = useMutation({
    mutationFn: (changes: Partial<Omit<Preferences, "may_send">>) => api.changePreferences(changes),
    onSuccess: (data) => queries.setQueryData(["preferences"], data),
  });
  return { saved, change };
}

function EmailSettings() {
  const { saved, change } = usePreferences();
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: api.integrations });
  const deliveries = useQuery({ queryKey: ["deliveries"], queryFn: api.deliveries });
  const error = saved.error ?? integrations.error;
  if (error) return <Problem error={error} retry={() => void Promise.all([saved.refetch(), integrations.refetch()])} />;
  if (!saved.data || !integrations.data) return <Skeleton rows={1} />;
  const { briefing_email, briefing_enabled, may_send } = saved.data;
  const { main_address, mailboxes } = integrations.data;
  const on = briefing_email && may_send;
  return (
    <div className="space-y-4">
      {on ? (
        <>
          <p className="wrap-anywhere">
            On. Every day after the briefing is written, it goes to {main_address} and to nobody else.
            {!briefing_enabled && " The daily briefing itself is off, so nothing is sent now."}
          </p>
          <TextButton onClick={() => change.mutate({ briefing_email: false })} disabled={change.isPending}>
            Stop sending it
          </TextButton>
        </>
      ) : !mailboxes.some(({ provider, address }) => provider === "GMAIL" && address === main_address) ? (
        <p>
          Off.{" "}
          <a href="#/integrations" className={LINK}>
            Connect Gmail
          </a>{" "}
          first.
        </p>
      ) : (
        <>
          <p className="wrap-anywhere">
            {briefing_email ? "Google no longer allows it. Give the permission again to go on." : "Off."} Google asks you for one more permission, to send
            email from {main_address}. Jarvis uses it only for this briefing, only to that address, and today's goes out within a few minutes.
          </p>
          <a href={ALLOW_SENDING} className={buttonClass(true)}>
            {briefing_email ? "Give the permission again" : "Turn it on at Google"}
          </a>
        </>
      )}
      {change.error && <p role="alert">{change.error.message}</p>}
      {(deliveries.data?.items.length ?? 0) > 0 && (
        <ul aria-label="The last emails" className="space-y-1 text-sm text-muted">
          {deliveries.data?.items.slice(0, 7).map((item) => (
            <li key={item.day}>
              {weekday(item.day, "long")}: {outcome(item)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function outcome({ status, sent_at, error }: Delivery): string {
  switch (status) {
    case "SENT":
      return sent_at ? `sent at ${time(sent_at)}` : "sent";
    case "SENDING":
      return "being sent";
    case "UNCERTAIN":
      return "it may not have arrived. Jarvis does not send it twice";
    case "FAILED":
      return `not sent (${error})`;
  }
}

const LIMITS = { 90: "3 months", 180: "6 months", 365: "1 year" } as const;
type Limit = keyof typeof LIMITS;

function StoredMail() {
  const { saved, change } = usePreferences();
  const [chosen, setChosen] = useState<Limit | null>(null);
  if (saved.error) return <Problem error={saved.error} retry={() => void saved.refetch()} />;
  if (!saved.data) return <Skeleton rows={1} />;
  const { keep_mail_days: now } = saved.data;
  return (
    <div className="space-y-4">
      <p>
        {now ? `Jarvis deletes its copy of mail older than ${LIMITS[now]}.` : "Jarvis keeps its copy of your mail until you choose a limit."} Your real mailbox is
        never changed.
      </p>
      <label className="block w-60">
        <span className="font-medium">Keep mail for</span>
        <select
          value={chosen ?? now ?? ""}
          onChange={(event) => {
            const days = Number(event.target.value) as Limit | 0;
            // Keeping more is safe. Keeping less deletes, so it is asked first.
            if (!days || (now && days >= now)) {
              setChosen(null);
              change.mutate({ keep_mail_days: days || null });
            } else setChosen(days);
          }}
          className={`mt-1 ${FIELD}`}
        >
          <option value="">Always</option>
          {Object.entries(LIMITS).map(([days, name]) => (
            <option key={days} value={days}>
              {name}
            </option>
          ))}
        </select>
      </label>
      {chosen && (
        <ConfirmButton
          key={chosen}
          question={`Emails, summaries and briefings older than ${LIMITS[chosen]} are deleted from Jarvis for good. Sure?`}
          onConfirm={() => change.mutate({ keep_mail_days: chosen }, { onSettled: () => setChosen(null) })}
        >
          Delete older mail from Jarvis
        </ConfirmButton>
      )}
      <p role="status" className="text-sm text-muted">
        {change.error ? change.error.message : change.isSuccess && !chosen ? "Saved." : ""}
      </p>
    </div>
  );
}

function BriefingSettings() {
  const { saved, change } = usePreferences();
  if (saved.error) return <Problem error={saved.error} retry={() => void saved.refetch()} />;
  if (!saved.data) return <Skeleton rows={1} />;
  const { briefing_enabled, briefing_time } = saved.data;
  return (
    <div className="space-y-4">
      <label className="flex min-h-10 cursor-pointer items-center justify-between gap-4 font-medium">
        Write a briefing every day
        <input
          type="checkbox"
          role="switch"
          checked={briefing_enabled}
          onChange={() => change.mutate({ briefing_enabled: !briefing_enabled })}
          className="relative h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full bg-edge transition-colors before:absolute before:top-1 before:left-1 before:size-4 before:rounded-full before:bg-white before:transition checked:bg-accent checked:before:bg-knob checked:before:translate-x-5"
        />
      </label>
      <label className="block w-40">
        <span className="font-medium">Time</span>
        <input
          type="time"
          defaultValue={briefing_time.slice(0, 5)}
          disabled={!briefing_enabled}
          onBlur={(event) => {
            const { value } = event.target;
            if (value && value !== briefing_time.slice(0, 5)) change.mutate({ briefing_time: value });
          }}
          className={`mt-1 ${FIELD}`}
        />
      </label>
      <p role="status" className="text-sm text-muted">
        {change.error ? change.error.message : change.isSuccess ? "Saved." : "It is shown on the Daily briefing screen."}
      </p>
    </div>
  );
}
