import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, type Draft, type EmailDetail, type Priority } from "../api";
import { deadline, fullDate } from "../format";
import { Icon } from "../icons";
import { Avatar, Button, FIELD, Panel, LINK, PRIORITIES, Problem, Skeleton, Tag, TextButton } from "../ui";

export function EmailView({ id }: { id: string }) {
  const email = useQuery({
    queryKey: ["email", id],
    queryFn: () => api.email(id),
    // Until the draft that was asked for is there
    refetchInterval: ({ state }) => (state.data?.draft?.status === "WAITING" ? (state.data.draft.asked ? 3_000 : 30_000) : false),
  });
  const { data } = email;
  // The list this was opened from can be scrolled far down
  useEffect(() => {
    // Braces matter: newer Chrome returns a Promise here, which React would call as a cleanup
    window.scrollTo(0, 0);
  }, []);
  return (
    <div className="space-y-6">
      <Button icon="back" onClick={() => (window.history.length > 1 ? window.history.back() : (window.location.hash = "#/emails"))}>
        Back
      </Button>
      {email.error && <Problem error={email.error} retry={() => void email.refetch()} />}
      {email.isPending && <Skeleton rows={4} />}
      {data && (
        <>
          <div>
            <h1 className="max-w-4xl text-2xl font-medium text-balance break-words sm:text-3xl">{data.subject || "(no subject)"}</h1>
            <div className="mt-4 flex items-start gap-3.5">
              <Avatar name={data.sender.name || data.sender.address} />
              <div className="min-w-0">
                <p className="wrap-anywhere">
                  <span className="font-semibold">{data.sender.name || data.sender.address}</span>{" "}
                  {data.sender.name && <span className="text-muted">{data.sender.address}</span>}
                </p>
                <p className="text-muted wrap-anywhere">
                  <time dateTime={data.received_at}>{fullDate(data.received_at)}</time>, in {data.mailbox}
                </p>
              </div>
            </div>
          </div>
          {/* The summary comes first on a phone, and beside the message where there is room */}
          <div className="grid items-start gap-6 lg:grid-cols-[1.7fr_1fr]">
            <div className="min-w-0 space-y-6 lg:sticky lg:top-8 lg:order-last">
              <PriorityChoice email={data} />
              <Analysis email={data} />
              <ReplyDraft email={data} />
            </div>
            <Panel title="Original message">
              {/* Always plain text: mail from strangers is never shown as HTML */}
              <p className="max-w-[75ch] px-5 pt-1 pb-6 leading-relaxed break-words whitespace-pre-wrap">
                {data.body_text?.trim() || "This message has no text."}
              </p>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}

/** The owner's own judgement after reading. It wins over the AI's, and only Jarvis knows it. */
function PriorityChoice({ email }: { email: EmailDetail }) {
  const queries = useQueryClient();
  const save = useMutation({
    mutationFn: (priority: Priority | null) => api.setPriority(email.id, priority),
    onSuccess: async (changed) => {
      queries.setQueryData(["email", email.id], changed);
      await queries.invalidateQueries({ queryKey: ["emails"] });
      await queries.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  // Every list and figure can change with a rule, this email too
  const always = useMutation({
    mutationFn: (priority: Priority) => api.setSenderRule(email.sender.address, priority),
    onSuccess: () => queries.invalidateQueries(),
  });
  const { sender_rule: rule } = email;
  const byRule = rule !== null && !email.priority_set_by_owner;
  const error = save.error ?? always.error;
  const judged = email.analysis?.priority;
  // Shown at once, before the answer comes
  const shown = save.isPending ? (save.variables ?? judged) : email.priority;
  return (
    <Panel title="Priority">
      <div className="space-y-3 px-5 pt-1 pb-5">
        <div role="group" aria-label="Priority" className="flex flex-wrap gap-2">
          {(Object.keys(PRIORITIES) as Priority[]).map((priority) => {
            const { label, icon } = PRIORITIES[priority];
            const active = shown === priority;
            return (
              <button
                key={priority}
                type="button"
                aria-pressed={active}
                disabled={save.isPending}
                onClick={() => save.mutate(priority)}
                className={`inline-flex min-h-10 items-center gap-1.5 rounded-full border px-3.5 font-medium transition-colors md:min-h-9 ${active ? "border-accent bg-action text-action-ink" : "border-line bg-surface hover:border-edge hover:bg-sunken"}`}
              >
                {icon && <Icon name={icon} className="size-4" />}
                {label}
              </button>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 text-sm text-muted">
          <p>
            {byRule
              ? `Your rule for ${email.sender.address}.${judged ? ` The AI said ${PRIORITIES[judged].label}.` : ""}`
              : email.priority_set_by_owner
                ? `You chose this.${judged ? ` The AI said ${PRIORITIES[judged].label}.` : ""}`
                : judged
                  ? "Chosen by the AI. Pick another if it is wrong."
                  : "The AI has not chosen one. You can pick it yourself."}
          </p>
          {email.priority_set_by_owner && (
            <TextButton disabled={save.isPending} onClick={() => save.mutate(null)}>
              Undo my choice
            </TextButton>
          )}
          {byRule && (
            <a href="#/settings" className={`text-sm ${LINK}`}>
              Change the rule
            </a>
          )}
        </div>
        {email.priority_set_by_owner && email.priority && rule !== email.priority && (
          <div className="space-y-3 rounded-xl bg-accent-soft px-4 py-3">
            <p className="wrap-anywhere">
              Should all mail from {email.sender.address} be {PRIORITIES[email.priority].label}? That includes the mail that is already here.
            </p>
            <Button disabled={always.isPending} onClick={() => always.mutate(email.priority!)}>
              Yes, always
            </Button>
          </div>
        )}
        {email.priority_set_by_owner && rule === email.priority && <p className="text-sm text-muted">This is also your rule for all mail from this sender.</p>}
        {error && (
          <p role="alert" className="text-urgent">
            {error.message}
          </p>
        )}
      </div>
    </Panel>
  );
}

/** Written by the AI, for the owner to check, change and copy. Nothing here can send it. */
function ReplyDraft({ email }: { email: EmailDetail }) {
  const queries = useQueryClient();
  const { draft } = email;
  const [wish, setWish] = useState(draft?.wish ?? "");
  const write = useMutation({
    mutationFn: () => api.draftReply(email.id, wish.trim()),
    onSuccess: (changed) => queries.setQueryData(["email", email.id], changed),
  });
  if (email.priority === "SPAM") return null;
  const busy = write.isPending || (draft?.status === "WAITING" && draft.asked);
  return (
    <Panel title="Reply draft">
      <div className="space-y-4 px-5 pt-1 pb-5">
        {draft?.status === "READY" && !write.isPending && <DraftText key={draft.updated_at} draft={draft} />}
        <div role="status" className="empty:hidden">
          {busy ? (
            <p>The AI is writing. This can take a minute or two. {draft?.problem && "It has to try again, so it takes longer."}</p>
          ) : draft?.status === "WAITING" ? (
            <p>The AI writes a draft when it has read your other mail.</p>
          ) : (
            draft?.status === "FAILED" && <p>The AI could not write a draft. You can try again.</p>
          )}
        </div>
        {!busy && (
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              write.mutate();
            }}
          >
            <label className="block">
              <span className="font-medium">What should it say?</span> <span className="text-sm text-muted">You can leave this empty.</span>
              <input value={wish} maxLength={500} onChange={(event) => setWish(event.target.value)} placeholder="Yes, but after Friday" className={`mt-1 ${FIELD}`} />
            </label>
            <Button type="submit" icon="reply">
              {draft?.status === "READY" ? "Write it again" : draft?.status === "WAITING" ? "Write it now" : "Write a draft"}
            </Button>
          </form>
        )}
        {write.error && (
          <p role="alert" className="text-urgent">
            {write.error.message}
          </p>
        )}
      </div>
    </Panel>
  );
}

function DraftText({ draft }: { draft: Draft }) {
  const [text, setText] = useState(draft.text ?? "");
  const [outcome, setOutcome] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setOutcome("Copied. Paste it into your reply.");
    } catch {
      setOutcome("Your browser did not allow it. Select the text and copy it yourself.");
    }
  }
  return (
    <div className="space-y-3">
      <textarea
        aria-label="Reply draft"
        value={text}
        rows={Math.min(16, Math.max(6, Math.ceil(text.length / 45) + text.split("\n").length / 2))}
        onChange={(event) => {
          setText(event.target.value);
          setOutcome("");
        }}
        className={`${FIELD} leading-relaxed`}
      />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button main icon="copy" onClick={() => void copy()}>
          Copy
        </Button>
        <p role="status" className="min-w-0 flex-1 text-sm text-muted">
          {outcome || (text.includes("[") ? "Fill in the parts in [ ] first." : "Check it first. The AI can be wrong.")}
        </p>
      </div>
      <p className="text-sm text-muted">Jarvis does not send it, and does not keep your changes here.</p>
    </div>
  );
}

function Analysis({ email: { analysis, processing_status } }: { email: EmailDetail }) {
  if (!analysis) {
    return (
      <p className="rounded-2xl bg-accent-soft px-5 py-4">
        {processing_status === "PENDING"
          ? "The AI has not read this email yet. The summary appears here when it has."
          : processing_status === "FAILED"
            ? "The AI could not read this email, so there is no summary."
            : "The AI model was off when this email arrived, so there is no summary."}
      </p>
    );
  }
  return (
    <Panel title="Summary by the AI">
      <div className="space-y-4 px-5 pb-5">
        <p className="leading-relaxed break-words">{analysis.summary}</p>
        {(analysis.requires_reply || analysis.deadline) && (
          <p className="flex flex-wrap gap-2">
            {analysis.requires_reply &&
              (analysis.replied ? (
                <Tag icon="check">You have answered</Tag>
              ) : (
                <Tag tone="good" icon="reply">
                  Needs a reply
                </Tag>
              ))}
            {analysis.deadline && <Tag icon="clock">Due {deadline(analysis.deadline)}</Tag>}
          </p>
        )}
        {analysis.deadline_text && <p className="text-sm text-muted">The date comes from the words “{analysis.deadline_text}”.</p>}
        {analysis.action_items.length > 0 && (
          <div>
            <h3 className="font-semibold">What you need to do</h3>
            <ul className="mt-2 space-y-2">
              {analysis.action_items.map((item) => (
                <li key={item} className="flex gap-2.5">
                  <Icon name="next" className="mt-0.5 size-4.5 text-accent" />
                  <span className="min-w-0 break-words">{item}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="border-t border-line pt-3 text-sm text-muted">The AI can be wrong. Check the original before you act on it.</p>
      </div>
    </Panel>
  );
}
