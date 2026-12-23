import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useDeferredValue, useState, type SubmitEvent } from "react";

import { api, type Contact, type Importance } from "../api";
import { plural, shortDate } from "../format";
import { emailsLink } from "../route";
import { Button, EmptyCard, FIELD, Heading, Problem, Skeleton, TextButton } from "../ui";

const IMPORTANCE: Record<Importance, string> = { HIGH: "Important", NORMAL: "Normal", LOW: "Not important" };

export function Contacts() {
  const [text, setText] = useState("");
  const q = useDeferredValue(text.trim());
  const contacts = useQuery({
    queryKey: ["contacts", q],
    queryFn: () => api.contacts(q),
    placeholderData: keepPreviousData,
  });
  const items = contacts.data?.items ?? [];
  return (
    <div className="space-y-5">
      <Heading title="Contacts">
        <input
          type="search"
          aria-label="Search names and addresses"
          placeholder="Search names and addresses"
          maxLength={200}
          value={text}
          onChange={(event) => setText(event.target.value)}
          className={`${FIELD} sm:w-72`}
        />
      </Heading>
      <p className="max-w-2xl text-muted">
        Everyone who wrote to you. Jarvis takes their importance into account when it judges their mail. It marks people you write to
        often, and your own choice always wins.
      </p>
      {contacts.error && <Problem error={contacts.error} retry={() => void contacts.refetch()} />}
      {contacts.isPending && <Skeleton rows={6} />}
      {contacts.data && items.length === 0 && (
        <EmptyCard>{q ? "Nobody matches this." : "People appear here when their first email arrives."}</EmptyCard>
      )}
      {items.length > 0 && (
        <ul className="overflow-hidden rounded-xl border border-line bg-surface">
          {items.map((contact) => (
            <ContactRow key={contact.id} contact={contact} />
          ))}
        </ul>
      )}
    </div>
  );
}

function ContactRow({ contact }: { contact: Contact }) {
  const queries = useQueryClient();
  const [editing, setEditing] = useState(false);
  const save = useMutation({
    mutationFn: (changes: Parameters<typeof api.changeContact>[1]) => api.changeContact(contact.id, changes),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ["contacts"] });
      setEditing(false);
    },
  });

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const importance = form.get("importance") as Importance;
    save.mutate({
      name: String(form.get("name")).trim(),
      notes: String(form.get("notes")).trim() || null,
      // Sent only when changed, so that Jarvis may keep judging the others
      ...(importance !== contact.importance && { importance }),
    });
  }

  if (editing) {
    return (
      <li className="border-t border-line p-5 first:border-t-0">
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
          <label>
            <span className="font-medium">Name</span>
            <input name="name" required maxLength={200} defaultValue={contact.name} className={`mt-1 ${FIELD}`} />
          </label>
          <label>
            <span className="font-medium">Importance</span>
            <select name="importance" defaultValue={contact.importance} className={`mt-1 ${FIELD}`}>
              {Object.entries(IMPORTANCE).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="sm:col-span-2">
            <span className="font-medium">Notes</span>
            <textarea name="notes" rows={2} maxLength={4000} defaultValue={contact.notes ?? ""} className={`mt-1 ${FIELD}`} />
          </label>
          {save.error && (
            <p role="alert" className="text-urgent sm:col-span-2">
              {save.error.message}
            </p>
          )}
          <div className="flex gap-3">
            <Button main type="submit" disabled={save.isPending}>
              Save
            </Button>
            <Button onClick={() => setEditing(false)}>Cancel</Button>
          </div>
        </form>
      </li>
    );
  }
  return (
    <li className="flex items-start gap-4 border-t border-line px-5 py-3 first:border-t-0">
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-baseline gap-x-3">
          <span className="font-semibold break-words">{contact.name || contact.addresses[0]}</span>
          {contact.importance !== "NORMAL" && (
            <span className={`text-sm font-medium ${contact.importance === "HIGH" ? "text-important" : "text-muted"}`}>
              {IMPORTANCE[contact.importance]}
            </span>
          )}
        </p>
        <p className="text-muted wrap-anywhere">{contact.addresses.join(", ")}</p>
        {contact.notes && <p className="break-words whitespace-pre-wrap">{contact.notes}</p>}
        <p className="text-sm text-muted">
          <a href={emailsLink({ sender: contact.addresses[0] ?? "" })} className="text-accent hover:underline">
            {plural(contact.email_count, "email")}
          </a>
          {contact.last_email_at && `, last one ${shortDate(contact.last_email_at)}`}
        </p>
      </div>
      <TextButton onClick={() => setEditing(true)}>Edit</TextButton>
    </li>
  );
}
