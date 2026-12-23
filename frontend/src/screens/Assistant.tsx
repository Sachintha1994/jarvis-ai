import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type SubmitEvent } from "react";

import { api, type Message } from "../api";
import { Approval } from "../Approval";
import { ago, time } from "../format";
import { Button, ConfirmButton, FIELD, Heading, Panel, Problem, Skeleton, TextButton } from "../ui";

const EXAMPLES = ["What needs my attention today?", "Which emails are waiting for my reply?", "Remind me to pay the rent on Friday"];

const PROBLEMS: Record<string, string> = {
  llm_unavailable: "The AI model does not answer. Jarvis keeps trying.",
  llm_starting: "The AI model is starting. Your answer comes as soon as it is ready.",
  token_limit: "Today's limit for the AI model is reached. Jarvis tries again later.",
  paid_tier_required: "The Gemini key has no billing, so private questions are held back.",
};

export function Assistant({ id }: { id: string | undefined }) {
  const chats = useQuery({ queryKey: ["chats"], queryFn: api.chats });
  // Without a choice, the latest conversation is shown
  const chatId = id === "new" ? null : (id ?? chats.data?.items[0]?.id ?? null);
  const ready = id !== undefined || !chats.isPending;
  return (
    <div className="space-y-5">
      <Heading title="Assistant">
        {chatId && (
          <a href="#/assistant/new" className="rounded-lg border border-line bg-surface px-4 py-2 font-medium hover:bg-sunken">
            New conversation
          </a>
        )}
      </Heading>
      {chats.error && <Problem error={chats.error} retry={() => void chats.refetch()} />}
      <div className="grid items-start gap-6 lg:grid-cols-[1.8fr_1fr]">
        {ready ? <Conversation key={chatId ?? "new"} chatId={chatId} /> : <Skeleton rows={4} />}
        <div className="min-w-0 space-y-6">
          <Memories />
          {chats.data && chats.data.items.length > 1 && (
            <Panel title="Conversations">
              <ul className="space-y-2 px-5 pb-4">
                {chats.data.items.map((chat) => (
                  <li key={chat.id} className="flex items-baseline justify-between gap-4">
                    <a href={`#/assistant/${chat.id}`} aria-current={chat.id === chatId ? "true" : undefined} className="truncate hover:underline aria-current:font-semibold">
                      {chat.title}
                    </a>
                    <span className="shrink-0 text-sm text-muted">{ago(chat.updated_at)}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}

const DECIDED = new Set(["REJECTED", "EXPIRED", "EXECUTED", "FAILED"]);

function Conversation({ chatId }: { chatId: string | null }) {
  const queries = useQueryClient();
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const messages = useQuery({
    queryKey: ["messages", chatId],
    queryFn: () => api.messages(chatId ?? ""),
    enabled: chatId !== null,
    refetchInterval: ({ state }) =>
      state.data?.items.some(({ status, approval }) => status === "WAITING" || approval?.status === "APPROVED") ? 2000 : false,
  });
  const items = messages.data?.items ?? [];
  const waiting = items.at(-1)?.status === "WAITING";
  const ask = useMutation({
    mutationFn: (question: string) => api.ask(question, chatId),
    onSuccess: async ({ chat_id }) => {
      setText("");
      await queries.invalidateQueries({ queryKey: ["messages", chat_id] });
      await queries.invalidateQueries({ queryKey: ["chats"] });
      if (chat_id !== chatId) window.location.hash = `#/assistant/${chat_id}`;
    },
  });
  const decided = items.filter(({ approval }) => approval && DECIDED.has(approval.status)).length;
  useEffect(() => {
    // An approved change shows up on the other screens
    if (decided > 0) void queries.invalidateQueries({ queryKey: ["tasks"] });
    if (decided > 0) void queries.invalidateQueries({ queryKey: ["memories"] });
  }, [decided, queries]);
  useEffect(() => {
    if (items.length > 1) end.current?.scrollIntoView({ block: "nearest" });
  }, [items.length]);

  function submit(event: { preventDefault: () => void }) {
    event.preventDefault();
    if (text.trim() && !waiting && !ask.isPending) ask.mutate(text.trim());
  }

  return (
    <section aria-label="Conversation" className="min-w-0 rounded-xl border border-line bg-surface">
      <div className="space-y-5 p-5" aria-live="polite">
        {chatId === null && (
          <div>
            <p className="text-lg font-semibold">Ask about your mail and tasks</p>
            <p className="mt-1 text-muted">
              Jarvis can also add a task, finish one, or remember something, after you approve it. It cannot send or delete
              anything.
            </p>
            <ul className="mt-4 space-y-2">
              {EXAMPLES.map((example) => (
                <li key={example}>
                  <button
                    type="button"
                    onClick={() => setText(example)}
                    className="rounded-lg border border-line px-3 py-2 text-left hover:bg-sunken"
                  >
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {messages.isLoading && <Skeleton rows={3} />}
        {messages.error && <Problem error={messages.error} retry={() => void messages.refetch()} />}
        {items.map((message) => (
          <Bubble key={message.id} message={message} />
        ))}
        <div ref={end} />
      </div>
      <form onSubmit={submit} className="flex items-end gap-3 border-t border-line p-4">
        <textarea
          aria-label="Your question"
          placeholder="Ask Jarvis"
          rows={2}
          maxLength={2000}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
          }}
          className={`resize-none ${FIELD}`}
        />
        <Button main type="submit" disabled={waiting || ask.isPending || !text.trim()}>
          Ask
        </Button>
      </form>
      {ask.error && (
        <p role="alert" className="px-4 pb-4 text-urgent">
          {ask.error.message}
        </p>
      )}
    </section>
  );
}

function Bubble({ message }: { message: Message }) {
  const { role, content, status, problem, sources, approval } = message;
  if (role === "USER") {
    return (
      <div className="space-y-2">
        <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-sunken px-4 py-2 break-words whitespace-pre-wrap">{content}</p>
        {status === "WAITING" && (
          <p role="status" className="text-muted">
            {(problem && PROBLEMS[problem]) || "Thinking. On your own computer this can take a minute."}
          </p>
        )}
        {status === "FAILED" && (
          <p role="alert" className="text-urgent">
            The AI model did not answer this. Check on the Integrations screen that it is on, then ask again.
          </p>
        )}
      </div>
    );
  }
  return (
    <div className="max-w-[95%] space-y-3">
      <p className="leading-relaxed break-words whitespace-pre-wrap">{content}</p>
      {sources.length > 0 && (
        <ul aria-label="Sources" className="text-sm">
          {sources.map(({ id, subject }) => (
            <li key={id} className="truncate">
              <a href={`#/emails/${id}`} className="text-accent hover:underline">
                {subject || "(no subject)"}
              </a>
            </li>
          ))}
        </ul>
      )}
      {approval && <Approval approval={approval} />}
      <p className="text-sm text-muted">{time(message.created_at)}</p>
    </div>
  );
}

function Memories() {
  const queries = useQueryClient();
  const memories = useQuery({ queryKey: ["memories"], queryFn: api.memories });
  const refresh = () => queries.invalidateQueries({ queryKey: ["memories"] });
  const add = useMutation({ mutationFn: api.remember, onSuccess: refresh });
  const remove = useMutation({ mutationFn: api.forget, onSettled: refresh });
  const [editing, setEditing] = useState<string | null>(null);
  const correct = useMutation({
    mutationFn: ({ id, content }: { id: string; content: string }) => api.correct(id, content),
    onSuccess: () => {
      setEditing(null);
      return refresh();
    },
  });

  function save(event: SubmitEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const content = String(new FormData(event.currentTarget).get("content")).trim();
    if (content) correct.mutate({ id, content });
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const content = String(new FormData(form).get("content")).trim();
    if (content) add.mutate(content, { onSuccess: () => form.reset() });
  }

  const problem = memories.error ?? add.error ?? correct.error ?? remove.error;
  return (
    <Panel title="What Jarvis remembers">
      <div className="space-y-4 px-5 pb-5">
        {memories.data?.items.length === 0 && <p className="text-muted">Nothing yet. It only keeps what you write or approve.</p>}
        <ul className="space-y-3">
          {memories.data?.items.map(({ id, content }) => (
            <li key={id}>
              {editing === id ? (
                <form onSubmit={(event) => save(event, id)} className="space-y-2">
                  <textarea name="content" aria-label="Change what Jarvis remembers" defaultValue={content} rows={2} maxLength={1000} required className={FIELD} />
                  <div className="flex gap-3">
                    <Button type="submit" disabled={correct.isPending}>
                      Save
                    </Button>
                    <TextButton onClick={() => setEditing(null)}>Cancel</TextButton>
                  </div>
                </form>
              ) : (
                <>
                  <p className="break-words">{content}</p>
                  <div className="flex flex-wrap gap-x-4">
                    <TextButton onClick={() => setEditing(id)}>Change</TextButton>
                    <ConfirmButton question="Forget it?" onConfirm={() => remove.mutate(id)}>
                      Forget
                    </ConfirmButton>
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
        <form onSubmit={submit} className="space-y-2">
          <textarea name="content" aria-label="Something to remember" placeholder="For example: I do not take calls before 9" rows={2} maxLength={1000} required className={FIELD} />
          <Button type="submit" disabled={add.isPending}>
            Remember
          </Button>
        </form>
        {problem && (
          <p role="alert" className="text-urgent">
            {problem.message}
          </p>
        )}
      </div>
    </Panel>
  );
}
