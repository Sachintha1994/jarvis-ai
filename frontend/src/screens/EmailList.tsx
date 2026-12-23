import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api } from "../api";
import { emailsLink, useRoute } from "../route";
import { Button, EmailRow, EmptyCard, Heading, Problem, Skeleton, Tabs } from "../ui";

const FILTERS: { key: string; label: string; params: Record<string, string> }[] = [
  { key: "", label: "All", params: {} },
  { key: "urgent", label: "Urgent", params: { priority: "URGENT" } },
  { key: "important", label: "Important", params: { priority: "IMPORTANT" } },
  { key: "reply", label: "Need a reply", params: { requires_reply: "true" } },
  { key: "normal", label: "Normal", params: { priority: "NORMAL" } },
  { key: "spam", label: "Spam", params: { priority: "SPAM" } },
];

export function EmailList() {
  const { query } = useRoute();
  const show = query.get("show") ?? "";
  const q = query.get("q") ?? "";
  const sender = query.get("sender") ?? "";
  const mailbox = query.get("mailbox") ?? "";
  const mailboxes = useQuery({ queryKey: ["integrations"], queryFn: api.integrations }).data?.mailboxes ?? [];
  const chosen = FILTERS.find(({ key }) => key === show) ?? FILTERS[0]!;

  const emails = useInfiniteQuery({
    queryKey: ["emails", chosen.key, q, sender, mailbox],
    queryFn: ({ pageParam }) =>
      api.emails({ ...chosen.params, ...(q && { q }), ...(sender && { sender }), ...(mailbox && { mailbox }), ...(pageParam && { cursor: pageParam }) }),
    initialPageParam: "",
    getNextPageParam: (page) => page.next_cursor,
    placeholderData: keepPreviousData,
  });
  const items = emails.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="space-y-5">
      <Heading title="Email">
        <Search key={q} q={q} show={show} sender={sender} mailbox={mailbox} />
      </Heading>
      {mailboxes.length > 1 && (
        <Tabs
          label="Mailbox"
          items={[{ id: "", address: "All mailboxes" }, ...mailboxes].map(({ id, address }) => ({
            text: address,
            href: emailsLink({ show, q, sender, mailbox: id }),
            active: id === mailbox,
          }))}
        />
      )}
      <Tabs
        label="Filter"
        items={FILTERS.map(({ key, label }) => ({ text: label, href: emailsLink({ show: key, q, sender, mailbox }), active: key === chosen.key }))}
      />
      {sender && (
        <p className="text-muted">
          From {sender}.{" "}
          <a href={emailsLink({ show, q, mailbox })} className="font-medium text-accent hover:underline">
            Show every sender
          </a>
        </p>
      )}
      {emails.error && <Problem error={emails.error} retry={() => void emails.refetch()} />}
      {emails.isPending && <Skeleton rows={6} />}
      {emails.data && items.length === 0 && (
        <EmptyCard>
          {q || sender || mailbox || chosen.key ? "No email matches this." : "No mail yet. New mail is fetched every 10 minutes."}
        </EmptyCard>
      )}
      {items.length > 0 && (
        <ul className={`overflow-hidden rounded-xl border border-line bg-surface ${emails.isPlaceholderData ? "opacity-60" : ""}`}>
          {items.map((email) => (
            <EmailRow key={email.id} email={email} mailbox={mailboxes.length > 1 && !mailbox} />
          ))}
        </ul>
      )}
      {emails.hasNextPage && (
        <div className="text-center">
          <Button onClick={() => void emails.fetchNextPage()} disabled={emails.isFetchingNextPage}>
            {emails.isFetchingNextPage ? "Loading" : "Show older email"}
          </Button>
        </div>
      )}
    </div>
  );
}

/** Searches shortly after the typing stops. */
function Search({ q, show, sender, mailbox }: Record<"q" | "show" | "sender" | "mailbox", string>) {
  const [text, setText] = useState(q);
  useEffect(() => {
    if (text.trim() === q) return;
    const timer = setTimeout(() => {
      // Replaces the address, so Back does not step through every word typed
      window.location.replace(emailsLink({ show, sender, mailbox, q: text.trim() }));
    }, 400);
    return () => clearTimeout(timer);
  }, [text, q, show, sender, mailbox]);
  return (
    <input
      type="search"
      aria-label="Search subject and text"
      placeholder="Search subject and text"
      maxLength={200}
      value={text}
      onChange={(event) => setText(event.target.value)}
      className="w-full rounded-lg border border-line bg-surface px-3 py-2 sm:w-72"
    />
  );
}
