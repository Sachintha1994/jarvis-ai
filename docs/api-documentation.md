# API contracts

As built. Base path `/api/v1`. FastAPI generates the OpenAPI document from the code, which is the exact reference (`/docs`, off in production). Endpoints not in the original plan are marked **added**.

## Conventions

- **Login**: a session cookie. Every endpoint needs it unless marked public. Missing login gives 401. Another user's record gives 404.
- **State-changing requests** must carry an `Origin` header equal to `APP_ORIGIN`. Browsers send it by themselves. Anything else gets 403.
- **Errors** use one shape everywhere:

```json
{
  "type": "about:blank",
  "title": "Validation failed",
  "status": 422,
  "code": "validation_error",
  "detail": "due_at must include a timezone",
  "request_id": "0b7c..."
}
```

- **Lists** use a cursor: `?limit=25&cursor=...` returns `{ "items": [], "next_cursor": null }`. The maximum limit is 100.
- **Slow work** returns 202 with `{ "job_id": "...", "status": "QUEUED" }`. Poll `GET /jobs/{job_id}`.
- **Times** are ISO 8601 with an offset.
- **Rate limits** return 429 with `Retry-After`. Login allows 5 per minute, assistant chat 20, everything else 120.

## Health

| Method and path | Access | Result |
|---|---|---|
| `GET /health` | Public | 200 `{ "status": "ok", "database": "ok" }`, or 503 when the database is unreachable |
| `GET /ready` | Public | The same answer as `/health` |
| `GET /health/live` **added** | Public | 200 whenever the process is running. Used by Docker. |

## Login

| Method and path | Body | Result |
|---|---|---|
| `POST /auth/login` **added**, public | email, password | 204 and a cookie. The same 401 for an unknown email or a wrong password. |
| `POST /auth/logout` **added** | none | 204 |
| `GET /auth/me` **added** | none | id, email, display_name, timezone |

## Gmail

| Method and path | Input | Result |
|---|---|---|
| `GET /gmail/auth` | none | 303 to Google with `state` and PKCE. Open it in the browser. 503 names any missing setting. |
| `GET /gmail/allow-sending` **added** | none | 303 to Google for the separate permission to email the briefing. 409 if the main Gmail is not connected. Coming back turns the email on. |
| `GET /gmail/callback` | code, state | A small page that says whether Gmail is connected. 409 if `state` is unknown or older than 30 minutes. A `state` that was already used gives the first answer again and does nothing. 403 for any account other than the one being connected. It links to the overview. Also used by the other Gmail mailboxes. |
| `GET /outlook/callback` **added** | code, state | The same for Microsoft |
| `GET /gmail/emails` | mailbox, priority, requires_reply, sender, q, from, to, cursor, limit | list of Email from every mailbox, incoming mail only. `requires_reply=true` leaves out mail the owner has answered. |
| `GET /gmail/emails/{email_id}` **added** | none | Email with body_text |
| `PATCH /gmail/emails/{email_id}` **added** | priority, or null to go back to the model's | 200 Email with body_text. Changes it in Jarvis only, never in the mailbox. An owner's choice is never changed by Jarvis. |
| `POST /gmail/emails/{email_id}/draft` **added** | wish (optional, up to 500 characters) | 202 Email with body_text and `draft`. The worker writes a reply for the owner to copy. A new request takes the place of the last one. 409 for spam. 20 a minute, together with questions. |
| `GET /gmail/summaries` | priority, date (in the owner's timezone), cursor, limit | list of Email that has been analysed |
| `POST /gmail/sync` | none | 202 `{ "job_ids": ["..."] }`, one for each connected mailbox. Returns the running job if one exists. Also retries mail that is waiting for analysis. 409 if no mailbox can be read. |

```json
{
  "id": "uuid",
  "sender": { "name": "Asha", "address": "asha@company.example" },
  "subject": "Project Update",
  "snippet": "The deployment moved to...",
  "received_at": "2026-12-22T00:40:00Z",
  "processing_status": "ANALYSED",
  "priority": "URGENT",
  "priority_set_by_owner": true,
  "sender_rule": null,
  "analysis": {
    "priority": "IMPORTANT",
    "summary": "Project deployment discussion.",
    "requires_reply": true,
    "replied": false,
    "action_items": ["Review deployment changes"],
    "deadline": null,
    "deadline_text": null
  }
}
```

`processing_status` is `PENDING`, `ANALYSED` or `FAILED`. `priority` is the one that counts: the owner's choice for the email, or else their rule for the sender (`sender_rule`), or else the model's, or null when there is none. Filters, figures and briefings use it. `analysis.priority` is what the model said. When the owner calls a mail `SPAM`, `requires_reply` is false. `analysis` is null until it is `ANALYSED`. The text in it was written by a language model, so show it as plain text.

An Email with body_text also has `draft`, or null: `status` (`WAITING`, `READY`, `FAILED`), `text`, `wish`, `asked` (false while a draft that nobody asked for waits until the model has read all mail), `problem` and `updated_at`.

## Sender rules and alerts (added)

| Method and path | Input | Result |
|---|---|---|
| `GET /sender-rules` | none | the rules, the newest first: id, sender, priority, email_count |
| `PUT /sender-rules` | address, priority | 200 with the rule. It covers stored mail at once. 404 if this address never wrote. Audited. |
| `DELETE /sender-rules/{id}` | none | 204, audited |
| `POST /alerts/take` | none | What to show as a notification now: kind (`URGENT`, `DEADLINE`), title, sender, due_at, email_id. Each is given out once, and only while it still matters. |

## Tasks

| Method and path | Input | Result |
|---|---|---|
| `GET /tasks` | view (`open` or `done`), limit | list of Task, the next due first |
| `POST /tasks` | title, notes, priority, due_at, remind_at | 201 Task |
| `PATCH /tasks/{task_id}` | any of the above, and status | 200 Task |
| `DELETE /tasks/{task_id}` | none | 204, audited |

```json
{
  "id": "uuid",
  "title": "Review deployment changes",
  "notes": null,
  "status": "PENDING",
  "priority": "HIGH",
  "due_at": "2026-12-24T11:30:00Z",
  "remind_at": null,
  "source": "EMAIL",
  "source_email_id": "uuid",
  "completed_at": null,
  "created_at": "2026-12-22T04:10:00Z"
}
```

A time without an offset is read in the owner's timezone. Any status can change to any other, so a mistaken completion can be undone.

## Memory, contacts and preferences

| Method and path | Input | Result |
|---|---|---|
| `GET /memory` **added** | none | all notes |
| `POST /memory` **added** | content | 201 |
| `PATCH /memory/{memory_id}` **added** | content | 200 |
| `DELETE /memory/{memory_id}` **added** | none | 204, audited |
| `GET /contacts` **added** | q, limit | list of Contact, important ones first |
| `PATCH /contacts/{contact_id}` **added** | name, importance, notes | 200 Contact. An importance set here is never changed by Jarvis. |
| `GET /preferences` **added** | none | briefing_enabled, briefing_time, briefing_email, may_send (is there a permission?), draft_replies, keep_mail_days |
| `PATCH /preferences` **added** | any of them except may_send | 200. `briefing_email: true` without the permission gives 409, and `false` deletes the permission. `keep_mail_days` is null, 90, 180 or 365. |

The theme is kept in the browser.

## Assistant

| Method and path | Input | Result |
|---|---|---|
| `POST /assistant/chat` | message, chat_id (optional) | 202 with `chat_id`. The worker answers. 409 while the last question is open. 20 questions a minute. |
| `GET /assistant/chats`, also `GET /assistant/history` | none | the latest 30 conversations |
| `GET /assistant/chats/{chat_id}` | none | the messages of one conversation |

```json
{
  "id": "uuid",
  "role": "ASSISTANT",
  "content": "I can do this for you. Nothing changes until you say yes.",
  "created_at": "2026-12-22T04:10:00Z",
  "sources": [],
  "approval": { "id": "uuid", "action_type": "CREATE_TASK", "payload": { "title": "Review deployment changes", "due_at": null }, "status": "PENDING" },
  "status": "DONE",
  "problem": null
}
```

A question has the status `WAITING` until its answer appears, or `FAILED`. `problem` says why it is late, such as `llm_unavailable`. `sources` lists the mail that an answer is based on. The screens ask again every 2 seconds.

## Approvals and jobs

| Method and path | Input | Result |
|---|---|---|
| `GET /approvals` **added** | status, limit | the newest approvals, 25 by default. No cursor yet. |
| `POST /approvals/{approval_id}/decision` **added** | `APPROVED` or `REJECTED` | 200. 409 if already decided or expired. |
| `GET /jobs/{job_id}` **added** | none | status, attempts, last_error |

## Briefings

| Method and path | Input | Result |
|---|---|---|
| `GET /briefings` | none | the last 60, with day and wording only |
| `GET /briefings/latest` | none | Briefing, or 404 |
| `GET /briefings/{day}` **added** | none | Briefing of that day, or 404 |
| `GET /briefings/deliveries` **added** | none | the last 14 emails with the briefing: day, recipient, status (`SENDING`, `SENT`, `FAILED`, `UNCERTAIN`), attempts, error, sent_at |
| `POST /briefings/generate` | none | 202 with `job_id`. Rebuilds today's briefing. It is not emailed again. |

A Briefing has `briefing_date`, `updated_at`, `wording` (null until the model has answered), `writing` (true while a job is at work on it) and `content`: `email` (total, urgent, important, needs_reply, not_read), `open_tasks`, `attention` (mail), `tasks` and `top` (up to 3).

With several mailboxes, `content.mailboxes` has the address, `email`, `mail` and `wording` of each.

## Mailboxes (added)

The mail paths above keep the name `/gmail` from the plan, but cover every mailbox.

| Method and path | Input | Result |
|---|---|---|
| `POST /mailboxes` | provider `GMAIL` (address, client_id, client_secret), `OUTLOOK` (address, client_id) or `IMAP` (address, host, port, username, password) | 201 with the mailbox, never with a secret. IMAP is tried first, so a wrong password or server is refused and not saved. Sending it again replaces the details. |
| `GET /mailboxes/{id}/sign-in` | none | 303 to Google or Microsoft. Open it in the browser. |
| `DELETE /mailboxes/{id}` | none | `confirmed`: false when the permission or app password may still exist at the provider. Tokens and passwords here are deleted either way. Stored mail stays. |

## Dashboard and integrations

| Method and path | Input | Result |
|---|---|---|
| `GET /dashboard/overview` **added** | mailbox | The last 7 days in the owner's timezone, for one mailbox or all: state and counts of each mailbox, counts, emails per day, Gmail categories, top senders, mail needing attention and coming deadlines |
| `GET /integrations` **added** | none | the state of every mailbox and of the language model |
