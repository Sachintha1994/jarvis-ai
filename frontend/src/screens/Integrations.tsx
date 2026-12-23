import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { AddMailbox, PasswordForm } from "../AddMailbox";
import { api, CONNECT_GMAIL, signInLink, type Integrations as Data, type Mailbox } from "../api";
import { ago } from "../format";
import { Icon, type IconName } from "../icons";
import { Button, buttonClass, ConfirmButton, Heading, Notice, Problem, Skeleton, Tag, type Tone } from "../ui";

export function Integrations() {
  const found = useQuery({ queryKey: ["integrations"], queryFn: api.integrations, refetchInterval: 30_000 });
  const [adding, setAdding] = useState(false);
  const [gone, setGone] = useState<Mailbox | null>(null);
  const connected = found.data?.mailboxes ?? [];
  const main = found.data?.main_address;
  return (
    <div className="space-y-5">
      <Heading title="Integrations" note="The mailboxes that Jarvis reads, and the AI model that reads them.">
        {found.data && !adding && (
          <Button main icon="plus" onClick={() => setAdding(true)}>
            Add a mailbox
          </Button>
        )}
      </Heading>
      {gone && <Leftover mailbox={gone} />}
      {found.data && adding && <AddMailbox data={found.data} onDone={() => setAdding(false)} />}
      {found.error && <Problem error={found.error} retry={() => void found.refetch()} />}
      {found.isPending && <Skeleton rows={3} />}
      {found.data && (
        <List title="Mailboxes">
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
        </List>
      )}
      {found.data && (
        <List title="AI model">
          <Model model={found.data.model} />
        </List>
      )}
    </div>
  );
}

function List({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 font-medium text-muted">{title}</h2>
      <ul className="overflow-hidden rounded-2xl border border-line bg-surface">{children}</ul>
    </section>
  );
}

function Item({ name, state, tone = "plain", icon = "mail", detail, children }: { name: string; state: string; tone?: Tone; icon?: IconName; detail: ReactNode; children?: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line px-4 py-4 first:border-t-0 sm:px-5">
      <div className="flex min-w-0 flex-1 basis-80 items-start gap-3.5">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-sunken text-muted">
          <Icon name={icon} />
        </span>
        <div className="min-w-0">
          <h3 className="flex flex-wrap items-center gap-x-3 gap-y-1 font-semibold wrap-anywhere">
            {name}
            <Tag tone={tone} icon={tone === "good" ? "check" : tone === "urgent" ? "alert" : undefined}>
              {state}
            </Tag>
          </h3>
          <p className="mt-0.5 text-muted wrap-anywhere">{detail}</p>
        </div>
      </div>
      {children}
    </li>
  );
}

const KINDS = { GMAIL: "Gmail", OUTLOOK: "Outlook", IMAP: "Mail server" };
const LINK = buttonClass(true);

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
        tone={active && !problem ? "good" : "urgent"}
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
    <Notice tone="info" icon="check" title={`${address} is disconnected`}>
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
    return <Item icon="spark" name="AI model" state="Off" detail="No summaries, priorities or answers until a model is on. See the README." />;
  }
  const [name, about] =
    provider === "local" ? ["Model on your own computer", "Free, and your mail does not leave it."] : ["Google Gemini", "It costs money on the paid tier."];
  if (!last_used_at) return <Item icon="spark" name={name} state="Not used yet" detail={about} />;
  return (
    <Item
      icon="spark"
      name={name}
      state={last_error ? "The last try failed" : "Working"}
      tone={last_error ? "urgent" : "good"}
      detail={`${about} Last used ${ago(last_used_at)}${last_error ? ` (${last_error})` : ""}.`}
    />
  );
}
