# Security

Everything below is built unless it says otherwise. The asset that matters most is the owner's mailbox. A leaked refresh token or a stolen session exposes all of it.

## Risks, highest first

| # | Risk | Mitigation |
|---|---|---|
| S1 | **Prompt injection.** An email tells the model to leak data or take an action. | Models that read messages have no tools and can only return a validated schema. The assistant cannot send or delete anything. Every write from chat needs an approval that shows the exact content. Content is delimited and labelled as untrusted, which helps but is not relied on. |
| S2 | **Mail token or password theft.** | AES-256-GCM encryption with a key held outside the database. Read-only permission at Google and Microsoft. The permission to send is separate, is only asked for when the owner wants the briefing by email, and cannot read. Only `GMAIL_ADDRESS` and mailboxes the owner added can be connected; any other account at sign-in is refused. Disconnect deletes the secrets here and revokes the token at Google. IMAP passwords are refused for Gmail and Outlook, which have a read-only way. |
| S3 | **Dashboard takeover.** On a server it is on the public internet, and it shows private mail. | Argon2id, `HttpOnly` `Secure` `SameSite=Lax` cookie, session tokens stored hashed, login rate limit. Behind the web server: HTTPS only, HSTS, and its own login limit. **Two-factor login is not built** and must come before the first public start. |
| S4 | **Personal data sent to an AI company.** | The default is a model on the owner's own server, which has no published port. With Gemini: paid tier only. Send only the fields a prompt needs. `LLMService` refuses real content until the key is marked as paid. |
| S5 | **Data in logs, checkpoints and traces.** | Graph state holds IDs, not bodies. Logs drop known sensitive fields. LangSmith tracing stays off. Finished checkpoints are removed. |
| S6 | **Memory poisoning.** A stranger's message becomes a trusted "fact" later. | Nothing from a message is remembered by itself. A note is saved only when the owner writes it or approves its exact text. |
| S8 | **Duplicate mail.** | Unique message IDs. |
| S9 | **OAuth login attacks.** | Single-use `state` tied to the session and valid for 30 minutes, PKCE, exact redirect address. Loading the return page again only repeats the first answer. |
| S10 | **Malicious HTML email.** | Bodies are converted to plain text. HTML is never rendered in the dashboard, and remote images are never loaded. A content security policy blocks scripts, images and connections from any other site. |
| S11 | **Approval mismatch.** The action differs from what was approved. | The payload is stored and hashed when proposed. The stored payload is what runs. Approvals are single-use and expire after 24 hours. |
| S12 | **Server or backup loss.** | Database and API ports not published. Backups encrypted with a passphrase, checked after writing, copied away if set up. Restore tested. Keys and passphrase kept apart by the owner. |
| S13 | **Vulnerable dependencies.** | Pinned versions and `pip-audit` in CI. |
| S14 | **Runaway LLM cost.** | Input length caps, a daily token limit, bounded retries. |

SQL injection is covered by using SQLAlchemy parameters everywhere. Cross-site request forgery is covered by the `SameSite` cookie plus an `Origin` check on every state-changing request.

## Known limits

- **A language model can still be fooled.** An injected email can get a wrong label or a misleading summary. It cannot send, delete or open anything, because the model has no tools and Jarvis only ever reads mail.
- **An IMAP password is not limited to reading.** IMAP has no such thing. Jarvis opens the mailbox with `EXAMINE` and never marks or changes mail, but whoever steals both the database and the encryption key could do more. Use an app password, which can be deleted on its own.
- Disconnecting Outlook or an IMAP mailbox deletes the secret here, but the permission or app password must be removed at the provider.
- Text hidden with common HTML tricks and invisible characters is removed. Text in the same colour as its background is not detected.
- An injected email can also make the assistant answer wrongly or propose a change that the owner did not ask for. The approval card shows exactly what would happen, so read it before saying yes. A task made from an email carries the email's words and links to it.
- A reply draft can carry a hostile email's wording. The model that writes it sees no notes and no other mail, links are taken out, and the owner reads it before sending it.
- A sender's address can be forged. A rule that makes a sender Important also lifts mail that only claims to be from them, so a rule is about attention, not trust.
- Notifications show the sender and subject on the screen, also to others who can see it.
- Mail bodies, summaries, notes and conversations are stored unencrypted in PostgreSQL. Mail tokens and passwords are encrypted. Backups are encrypted. On a server, the provider's disk encryption covers the rest.
- Rate limits are counted in memory per API process, and behind Docker all local requests share one address.
- There is no second login factor yet. It must come before the first public start.
- For Outlook and IMAP only the inbox and the sent folder are read, so mail that a rule moves to another folder is not seen.
- Mail in spam folders is not read. If the owner later moves it to the inbox, an ordinary sync does not notice it.

## What needs approval

| Action | Rule |
|---|---|
| Reading, summarising, extracting tasks | Automatic |
| Creating or editing a task in the dashboard | The click is the approval |
| Any write proposed by the assistant chat | Approval card each time |
| Writing a reply draft | Automatic, can be turned off in Settings. It is text to copy. Nothing can send it. |
| Showing a notification | Off until the owner turns it on in the browser |
| Showing the daily briefing in Jarvis | Automatic, can be turned off in Settings |
| Emailing the briefing to the owner's own address | A standing approval: off until the owner turns it on and allows it at Google, ends when they turn it off, and both are audited. |
| Sending anything to anyone else | Not possible. There is no code for it. |
| Deleting data, including by retention rules | Explicit owner action or a retention setting the owner turned on |

## Secrets

Local secrets live in `.env`, which is ignored by Git. `.env.example` lists names only. In production they live in a file on the server that only the service account can read. Settings are typed as `SecretStr`, so printing them shows a mask. Encryption keys are versioned so they can be rotated.

## Audit log

Append-only records of logins, account connections, approvals, sends, deletions and settings changes. Entries hold who, what, when and the affected record's ID, never message content.
