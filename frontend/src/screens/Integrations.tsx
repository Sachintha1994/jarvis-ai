import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { AddMailbox, PasswordForm } from "../AddMailbox";
import { api, CONNECT_GMAIL, signInLink, type Integrations as Data, type Mailbox } from "../api";
import { ago } from "../format";
import { Button, ConfirmButton, Heading, Notice, Problem, Skeleton } from "../ui";

export function Integrations() {
  const found = useQuery({ queryKey: ["integrations"], queryFn: api.integrations, refetchInterval: 30_000 });
  const [adding, setAdding] = useState(false);
  const [gone, setGone] = useState<Mailbox | null>(null);
  const connected = found.data?.mailboxes ?? [];
  const main = found.data?.main_address;
  return (
    <div className="space-y-5">
      <Heading title="Integrations">
        {found.data && !adding && (
          <Button main onClick={() => setAdding(true)}>
            Add a mailbox
          </Button>
        )}
      </Heading>
      {gone && <Leftover mailbox={gone} />}
      {found.data && adding && <AddMailbox data={found.data} onDone={() => setAdding(false)} />}
      {found.error && <Problem error={found.error} retry={() => void found.refetch()} />}
      {found.isPending && <Skeleton rows={3} />}
      {found.data && (
        <ul className="overflow-hidden rounded-xl border border-line bg-surface">
          {main && !connected.some(({ address }) => address === main) && (
            <Item name={main} state="Not connected" detail="Gmail. Jarvis only gets permission to read.">
              <a href={CONNECT_GMAIL} className={LINK}>
                Connect Gmail
              </a>
            </Item>
          )}
          {connected.map((mailbox) => (
            <MailboxItem key={mailbox.id} mailbox={mailbox} onGone={setGone} />
          ))}
          <Model model={found.data.model} />
        </ul>
      )}
    </div>
  );
}

type Tone = "good" | "bad" | "off";
const TONES: Record<Tone, string> = { good: "text-accent", bad: "text-urgent", off: "text-muted" };

function Item({ name, state, tone = "off", detail, children }: { name: string; state: string; tone?: Tone; detail: ReactNode; children?: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line px-5 py-4 first:border-t-0">
      <div className="min-w-0 flex-1 basis-72">
        <h2 className="font-semibold wrap-anywhere">
          {name} <span className={`ml-2 text-sm font-medium ${TONES[tone]}`}>{state}</span>
        </h2>
        <p className="text-muted wrap-anywhere">{detail}</p>
      </div>
      {children}
    </li>
  );
}

const KINDS = { GMAIL: "Gmail", OUTLOOK: "Outlook", IMAP: "Mail server" };
const LINK = "rounded-lg bg-brand px-4 py-2 font-medium text-brand-ink ring-1 ring-white/20";

function MailboxItem({ mailbox, onGone }: { mailbox: Data["mailboxes"][number]; onGone: (mailbox: Mailbox) => void }) {
  const queries = useQueryClient();
  const [again, setAgain] = useState(false);
  const { id, provider, address, status, host, last_synced_at, last_error } = mailbox;
  const disconnect = useMutation({
    mutationFn: () => api.disconnectMailbox(id),
    onSuccess: ({ confirmed }) => {
      if (!confirmed) onGone(mailbox);
    },
    onSettled: () => queries.invalidateQueries(),
  });
  const active = status === "ACTIVE";
  const problem = active && last_error;
  // Without a client of its own it is the mailbox in .env
  const signIn = provider === "GMAIL" && !mailbox.client_id ? CONNECT_GMAIL : signInLink(id);
  return (
    <>
      <Item
        name={address}
        state={!active ? "Needs a sign-in" : problem ? "Having trouble" : "Connected"}
        tone={active && !problem ? "good" : "bad"}
        detail={
          disconnect.error
            ? disconnect.error.message
            : `${KINDS[provider]}${host ? ` ${host}` : ""}. ${last_synced_at ? `Last checked ${ago(last_synced_at)}.` : "Not checked yet."}${problem ? ` The last try failed (${last_error}). Jarvis tries again by itself.` : ""}`
        }
      >
        {!active && provider !== "IMAP" && (
          <a href={signIn} className={LINK}>
            Sign in to {provider === "GMAIL" ? "Google" : "Microsoft"}
          </a>
        )}
        {!active && provider === "IMAP" && !again && <Button onClick={() => setAgain(true)}>Enter the password again</Button>}
        <ConfirmButton question="Stop reading this mailbox? Mail that is already here stays." onConfirm={() => disconnect.mutate()}>
          Disconnect
        </ConfirmButton>
      </Item>
      {again && !active && (
        <li className="border-t border-line px-5 py-4">
          <PasswordForm known={mailbox} onDone={() => setAgain(false)} />
        </li>
      )}
    </>
  );
}

/** What only the owner can do after a mailbox was disconnected. */
function Leftover({ mailbox: { provider, address } }: { mailbox: Mailbox }) {
  const page = {
    GMAIL: "https://myaccount.google.com/permissions",
    OUTLOOK: "https://account.live.com/consent/Manage",
    IMAP: null,
  }[provider];
  return (
    <Notice title={`${address} is disconnected`}>
      Its tokens and passwords are deleted here.{" "}
      {page ? (
        <>
          To cancel the permission there too, remove Jarvis at{" "}
          <a href={page} rel="noreferrer" className="text-accent underline wrap-anywhere">
            {page.replace("https://", "")}
          </a>
          .
        </>
      ) : (
        "Delete the app password in the settings of that mailbox too."
      )}
    </Notice>
  );
}

function Model({ model: { provider, last_used_at, last_error } }: { model: Data["model"] }) {
  if (provider === "sample") {
    return <Item name="AI model" state="Off" detail="No summaries, priorities or answers until a model is on. See the README." />;
  }
  const name = provider === "local" ? "A free model on your own computer. Your mail does not leave it." : "Google Gemini. It costs money on the paid tier.";
  if (!last_used_at) return <Item name="AI model" state="Not used yet" detail={name} />;
  return (
    <Item
      name="AI model"
      state={last_error ? "The last try failed" : "Working"}
      tone={last_error ? "bad" : "good"}
      detail={`${name} Last used ${ago(last_used_at)}${last_error ? ` (${last_error})` : ""}.`}
    />
  );
}
