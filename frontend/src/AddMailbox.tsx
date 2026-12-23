import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";

import { api, signInLink, type Integrations, type Mailbox, type NewMailbox } from "./api";
import { Button, FIELD, Panel, TextButton } from "./ui";

type Kind = "GMAIL" | "OUTLOOK" | "IMAP";

const KINDS: Record<Kind, { name: string; note: string }> = {
  GMAIL: { name: "Gmail", note: "Also company mail that runs on Google" },
  OUTLOOK: { name: "Outlook", note: "Outlook.com, Hotmail, Microsoft 365" },
  IMAP: { name: "Yahoo, company or other", note: "Any mail server that allows IMAP" },
};

/** Servers of well-known providers. For any other address the owner types it. */
const SERVERS: Record<string, string> = {
  yahoo: "imap.mail.yahoo.com",
  ymail: "imap.mail.yahoo.com",
  rocketmail: "imap.mail.yahoo.com",
  aol: "imap.aol.com",
  icloud: "imap.mail.me.com",
  me: "imap.mail.me.com",
  zoho: "imap.zoho.com",
};

export function AddMailbox({ data, onDone }: { data: Integrations; onDone: () => void }) {
  const [kind, setKind] = useState<Kind>("IMAP");
  return (
    <Panel title="Add a mailbox" link={<TextButton onClick={onDone}>Close</TextButton>}>
      <div className="space-y-5 px-5 pb-5">
        <fieldset className="grid gap-3 sm:grid-cols-3">
          <legend className="sr-only">Kind of mailbox</legend>
          {(Object.keys(KINDS) as Kind[]).map((key) => (
            <label
              key={key}
              className={`flex cursor-pointer gap-3 rounded-lg border px-4 py-3 ${kind === key ? "border-accent bg-accent-soft" : "border-edge hover:bg-sunken"}`}
            >
              <input type="radio" name="kind" checked={kind === key} onChange={() => setKind(key)} className="mt-1 size-4 shrink-0 accent-accent" />
              <span>
                <span className="font-medium">{KINDS[key].name}</span>
                <span className="block text-sm text-muted">{KINDS[key].note}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {kind === "GMAIL" && <GmailForm redirect={data.google_redirect_uri} />}
        {kind === "OUTLOOK" && (
          <OutlookForm
            redirect={data.outlook_redirect_uri}
            // One application serves every Outlook mailbox
            clientId={data.mailboxes.find(({ provider }) => provider === "OUTLOOK")?.client_id ?? ""}
          />
        )}
        {kind === "IMAP" && <PasswordForm onDone={onDone} />}
      </div>
    </Panel>
  );
}

function useAdd(onSuccess: (mailbox: Mailbox) => void) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: api.addMailbox,
    onSuccess: async (mailbox) => {
      await queries.invalidateQueries();
      onSuccess(mailbox);
    },
    // The variables hold a password, so they are not kept
    gcTime: 0,
  });
}

/** Adds the mailbox and goes straight on to the sign-in. */
function useAddAndSignIn() {
  return useAdd(({ id }) => {
    window.location.assign(signInLink(id));
  });
}

function Form({ add, make, button, children }: { add: ReturnType<typeof useAdd>; make: (values: (name: string) => string) => NewMailbox; button: string; children: ReactNode }) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    add.mutate(make((name) => String(form.get(name) ?? "").trim()));
  }
  return (
    <form onSubmit={submit} className="max-w-xl space-y-4">
      {children}
      {add.error && (
        <p role="alert" className="font-medium text-urgent">
          {add.error.message}
        </p>
      )}
      <Button type="submit" main busy={add.isPending} disabled={add.isPending}>
        {add.isPending ? "Checking" : button}
      </Button>
    </form>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-sm text-muted">{hint}</span>}
    </label>
  );
}

const secret = { type: "password", autoComplete: "off", required: true, maxLength: 300, className: `${FIELD} mt-1` };
const plain = { autoComplete: "off", autoCapitalize: "off", spellCheck: false, required: true, maxLength: 300, className: `${FIELD} mt-1` };

function Address({ onChange }: { onChange?: (address: string) => void }) {
  return (
    <Field label="Email address">
      <input {...plain} type="email" name="address" onChange={(event) => onChange?.(event.target.value)} />
    </Field>
  );
}

function Outside({ href, children }: { href: string; children: string }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="font-medium text-accent underline wrap-anywhere">
      {children}
    </a>
  );
}

function Steps({ children }: { children: ReactNode }) {
  return <ol className="max-w-2xl list-decimal space-y-1.5 pl-5">{children}</ol>;
}

/** Text to paste elsewhere. One click selects all of it. */
function Copy({ children }: { children: string }) {
  return <code className="rounded bg-sunken px-1.5 py-0.5 text-sm select-all wrap-anywhere">{children}</code>;
}

function GmailForm({ redirect }: { redirect: string }) {
  return (
    <>
      <p className="max-w-2xl text-muted">
        Google lets a private app read only the account that made it, so each Gmail needs its own free Google project. It
        takes about ten minutes, once. Jarvis can then only read. For company mail at Google, choose the audience Internal
        instead. Your administrator may have to allow it.
      </p>
      <Steps>
        <li>
          Sign in to Google with the Gmail you want to add, and open{" "}
          <Outside href="https://console.cloud.google.com/auth/overview/personal">the Google Auth Platform</Outside>. Create a
          project and a client of type <b>Web application</b>.
        </li>
        <li>
          As the authorised redirect URI, paste <Copy>{redirect}</Copy>
        </li>
        <li>
          Turn on the <Outside href="https://console.cloud.google.com/apis/library/gmail.googleapis.com">Gmail API</Outside> in
          the same project.
        </li>
        <li>Paste the client ID and the client secret here.</li>
      </Steps>
      <Form
        add={useAddAndSignIn()}
        button="Add and sign in to Google"
        make={(value) => ({ provider: "GMAIL", address: value("address"), client_id: value("client_id"), client_secret: value("client_secret") })}
      >
        <Address />
        <Field label="Client ID">
          <input {...plain} name="client_id" />
        </Field>
        <Field label="Client secret">
          <input {...secret} name="client_secret" />
        </Field>
      </Form>
    </>
  );
}

function OutlookForm({ redirect, clientId }: { redirect: string; clientId: string }) {
  return (
    <>
      <p className="max-w-2xl text-muted">
        Microsoft no longer lets apps use a password here. Jarvis needs a registration of its own, once for all your Outlook
        mailboxes. It can then only read. Microsoft may want an Azure account for this and may ask for a payment card. If you
        do not want that, stop there. For a company mailbox, your IT department may have to agree.
      </p>
      <Steps>
        <li>
          Open{" "}
          <Outside href="https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade">
            App registrations
          </Outside>{" "}
          and choose <b>New registration</b>.
        </li>
        <li>
          Under supported account types, choose the one that includes <b>personal Microsoft accounts</b>.
        </li>
        <li>
          As the redirect URI, choose <b>Public client/native (mobile &amp; desktop)</b> and paste <Copy>{redirect}</Copy>
        </li>
        <li>
          Register it, and paste the <b>Application (client) ID</b> here.
        </li>
      </Steps>
      <Form
        add={useAddAndSignIn()}
        button="Add and sign in to Microsoft"
        make={(value) => ({ provider: "OUTLOOK", address: value("address"), client_id: value("client_id") })}
      >
        <Address />
        <Field label="Application (client) ID">
          <input {...plain} name="client_id" defaultValue={clientId} pattern="[0-9a-fA-F\-]{36}" title="36 letters, digits and dashes" />
        </Field>
      </Form>
    </>
  );
}

/** For a new mailbox, or for one whose password stopped working. */
export function PasswordForm({ known, onDone }: { known?: Mailbox; onDone: () => void }) {
  const [host, setHost] = useState(known?.host ?? "");
  const [suggested, setSuggested] = useState("");
  const [yahoo, setYahoo] = useState(false);
  const add = useAdd(onDone);
  function suggest(address: string) {
    const name = address.split("@")[1]?.toLowerCase().split(".")[0] ?? "";
    const server = SERVERS[name] ?? "";
    setYahoo(server === SERVERS.yahoo);
    // Leaves alone what the owner typed
    if (host === suggested) setHost(server);
    setSuggested(server);
  }
  return (
    <>
      {!known && (
        <div className="max-w-2xl space-y-2 text-muted">
          <p>
            Use an <b className="text-ink">app password</b>, not your normal one. You make it in the security settings of that
            mailbox and can delete it at any time. A company may use the normal mail password. Ask your IT department for the
            IMAP server.
          </p>
          <p>
            Such a password could do more than read. Jarvis stores it encrypted on this computer, and only opens mail for
            reading. It does not even mark mail as read.
          </p>
        </div>
      )}
      <Form
        add={add}
        button={known ? "Connect again" : "Connect"}
        make={(value) => ({
          provider: "IMAP",
          address: known?.address ?? value("address"),
          host: value("host"),
          port: Number(value("port")) || 993,
          username: value("username") || null,
          password: value("password"),
        })}
      >
        {!known && <Address onChange={suggest} />}
        <Field label={known ? `Password for ${known.address}` : "App password"}>
          <input {...secret} name="password" />
        </Field>
        {yahoo && (
          <p className="text-sm">
            For Yahoo, follow{" "}
            <Outside href="https://help.yahoo.com/kb/SLN15241.html">Yahoo's steps for an app password</Outside>.
          </p>
        )}
        <Field label="Incoming mail server (IMAP)" hint="For example mail.yourcompany.com">
          <input {...plain} name="host" value={host} onChange={(event) => setHost(event.target.value)} />
        </Field>
        <details>
          <summary className="w-fit cursor-pointer text-sm font-medium text-accent">Port and user name</summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-[7rem_1fr]">
            <Field label="Port">
              <input {...plain} name="port" type="number" min={1} max={65535} defaultValue={known?.port ?? 993} />
            </Field>
            <Field label="User name" hint="Empty means your email address">
              <input {...plain} required={false} name="username" defaultValue={known?.username === known?.address ? "" : (known?.username ?? "")} />
            </Field>
          </div>
        </details>
      </Form>
    </>
  );
}
