# Database schema

As built, migration 0012. PostgreSQL 17 with `pgvector`. Three tables of the plan turned out not to be needed: `user_preferences` (columns on `users`), `reminders` (a column on `tasks`) and `briefing_sources` (IDs inside the briefing). Tables marked **added** are not in the plan.

## Conventions

- UUID primary keys. `created_at` and `updated_at` on every table, omitted below. Append-only tables have `created_at` only.
- Timestamps are `timestamptz` in UTC. Asia/Colombo is applied when scheduling and displaying.
- Every table is owned by a user through `user_id`, directly or through its parent.
- Status fields are `text` with a `CHECK`, which is easier to change than a PostgreSQL enum.
- Every foreign key is indexed.

## ERD

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ connected_accounts : has
    user_sessions ||--o{ sign_ins : starts
    connected_accounts ||--o{ sign_ins : is_for
    users ||--o{ contacts : knows
    users ||--o{ tasks : owns
    users ||--o{ memory_records : owns
    users ||--o{ daily_briefings : receives
    users ||--o{ notification_logs : is_sent
    users ||--o{ approvals : decides
    users ||--o{ chat_sessions : opens
    users ||--o{ audit_logs : generates
    users ||--o{ jobs : owns
    connected_accounts ||--o{ oauth_tokens : secures
    connected_accounts ||--o{ emails : syncs
    contacts ||--o{ email_addresses : uses
    email_addresses ||--o{ emails : sends
    emails ||--o| email_summaries : summarised_as
    emails ||--o{ tasks : source_of
    emails ||--o| reply_drafts : answered_by
    emails ||--o{ alerts : is_about
    tasks ||--o{ alerts : is_about
    users ||--o{ alerts : is_shown
    chat_messages ||--o| approvals : proposes
    chat_sessions ||--o{ chat_messages : contains
    jobs ||--o{ processing_logs : records

    users {
        uuid id PK
        text email UK
        text password_hash
        text timezone
    }
    connected_accounts {
        uuid id PK
        uuid user_id FK
        text provider
        text external_account_id
        text status
        text sync_cursor
    }
    emails {
        uuid id PK
        uuid connected_account_id FK
        uuid sender_id FK
        text gmail_message_id
        text subject
        text body_text
        timestamptz received_at
    }
    email_summaries {
        uuid id PK
        uuid email_id FK
        text priority
        text summary
        bool requires_reply
        jsonb action_items
        timestamptz deadline
    }
    tasks {
        uuid id PK
        uuid user_id FK
        text title
        text status
        text priority
        timestamptz due_at
        timestamptz remind_at
        text dedupe_key
    }
    memory_records {
        uuid id PK
        uuid user_id FK
        text content
    }
    daily_briefings {
        uuid id PK
        uuid user_id FK
        date briefing_date
        jsonb content
        text wording
    }
    approvals {
        uuid id PK
        uuid user_id FK
        text action_type
        jsonb payload
        text status
        timestamptz expires_at
    }
    jobs {
        uuid id PK
        uuid user_id FK
        text kind
        text dedupe_key
        text status
        timestamptz run_at
    }
```

## Tables

### Identity

| Table | Main columns | Constraints and indexes |
|---|---|---|
| `users` | email, password_hash, display_name, timezone (default `Asia/Colombo`), is_active, briefing_enabled (default true), briefing_time (default 07:00), briefing_email (default false), draft_replies (default true), keep_mail_days (empty, 90, 180 or 365) | unique `lower(email)` |
| `user_sessions` **added** | user_id, token_hash, expires_at, revoked_at | unique `token_hash` |
| `sign_ins` **added** | One sign-in at Google or Microsoft: session_id, state_hash, account_id (empty for the main Gmail), sending, verifier_enc (cleared on first use), key_version, expires_at, used_at, result_status, result_detail | unique `state_hash`; (session_id); (account_id) |
| `connected_accounts` | user_id, provider (`GMAIL`, `OUTLOOK`, `IMAP`), external_account_id, client_id, imap_host, imap_port, imap_username, secret_enc (client secret or mail password) and secret_key_version, status (`ACTIVE`, `NEEDS_REAUTH`, `DISCONNECTED`), sync_cursor, last_synced_at, next_sync_at. The last error is on the `jobs` row. | unique (user_id, provider, external_account_id) |
| `oauth_tokens` | connected_account_id, purpose (`READ`, `SEND`), access_token_enc, refresh_token_enc, key_version, scopes, expires_at | unique (connected_account_id, purpose). Ciphertext in `bytea`. |

### Contacts and email

| Table | Main columns | Constraints and indexes |
|---|---|---|
| `contacts` **added** | user_id, display_name, importance (`HIGH`, `NORMAL`, `LOW`), importance_source (`OWNER`, `INFERRED`), notes | (user_id) |
| `email_addresses` **added** | user_id, contact_id, address, display_name, rule_priority and rule_set_at (the owner's rule for all mail from here) | unique (user_id, address). Stored in lower case. |
| `emails` | connected_account_id, sender_id, direction (`INCOMING`, `OUTGOING`), gmail_message_id, gmail_thread_id, subject, snippet, body_text, recipients, labels, received_at, processing_status (`PENDING`, `ANALYSED`, `FAILED`, `NOT_NEEDED`), owner_priority (the owner's own choice, which wins over the rule of the sender and over the one in `email_summaries`) | unique (connected_account_id, gmail_message_id); (connected_account_id, received_at, id); (connected_account_id, gmail_thread_id); GIN on recipients. No body or snippet is kept for outgoing mail. |
| `email_summaries` | email_id, priority (`URGENT`, `IMPORTANT`, `NORMAL`, `SPAM`), summary, requires_reply, action_items, deadline, deadline_text, model, prompt_version | unique `email_id`; (priority) |
| `reply_drafts` **added** | email_id, request_id (changes with each request, so older work is dropped), status (`WAITING`, `READY`, `FAILED`), wish, text, model, prompt_version | unique `email_id`; unique `request_id`. Deleted with the email. |

`sender` and `subject` in the plan's summary output are joined from `emails` in the API response. The model does not repeat them, so it cannot change them.

### Tasks and memory

| Table | Main columns | Constraints and indexes |
|---|---|---|
| `tasks` | user_id, title, notes, status (`PENDING`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`), priority (`HIGH`, `MEDIUM`, `LOW`), due_at, remind_at, source (`MANUAL`, `EMAIL`, `ASSISTANT`), source_email_id, dedupe_key (`email:<id>:<number>`), completed_at | unique (user_id, dedupe_key); (user_id, status, due_at) |
| `memory_records` | user_id, content. Only what the owner wrote or approved, so no trust level is needed. | (user_id) |

### Briefing and delivery

| Table | Main columns | Constraints and indexes |
|---|---|---|
| `daily_briefings` | user_id, briefing_date, content (the figures and lists of that morning), wording and model (empty until the model answers) | unique (user_id, briefing_date) |
| `notification_logs` | user_id, kind (`BRIEFING`), channel (`EMAIL`), day, recipient, status (`SENDING`, `SENT`, `FAILED`, `UNCERTAIN`), attempts, error (a code), sent_at | unique (user_id, kind, channel, day), so a day gets one email |
| `alerts` **added** | user_id, kind (`URGENT`, `DEADLINE`), email_id or task_id, due_at, dedupe_key, shown_at. No text. | unique (user_id, dedupe_key); partial index where not shown. Deleted with the email or task. |

### Assistant, processing and audit

| Table | Main columns | Constraints and indexes |
|---|---|---|
| `chat_sessions` **added** | user_id, title | (user_id) |
| `chat_messages` **added** | chat_session_id, role (`USER`, `ASSISTANT`), content, reply_to, sources (mail the answer is based on), approval_id | unique `reply_to`, so a question gets one answer; (chat_session_id, created_at) |
| `approvals` **added** | user_id, action_type, payload, payload_sha256, status (`PENDING`, `APPROVED`, `REJECTED`, `EXPIRED`, `EXECUTED`, `FAILED`), graph_thread_id, expires_at, decided_at, executed_at | partial index where `PENDING` |
| `jobs` **added** | user_id, kind, payload, dedupe_key, status (`QUEUED`, `RUNNING`, `DONE`, `DEAD`), priority (questions first, then briefings, then fetching mail, then reading it with the model, then drafts that nobody asked for), run_at, attempts, max_attempts, locked_by, locked_until, last_error | unique (kind, dedupe_key); partial index on run_at where `QUEUED` |
| `processing_logs` | job_id, step, outcome, duration_ms, model, prompt_version, input_tokens, output_tokens, error_code | (job_id); (created_at) |
| `audit_logs` **added** | user_id, actor, action, entity_type, entity_id, detail, ip_address | (user_id, created_at desc). A trigger rejects updates, deletes and truncation. |

## Tables Alembic does not manage

LangGraph's PostgreSQL checkpointer creates its own tables. They live in a `langgraph` schema and are created by the library's `setup()`, through `python -m app.cli setup-checkpointer`. Alembic is configured to ignore that schema.

## Migrations

| Migration | Adds |
|---|---|
| 0001 | `vector` extension, `users` |
| 0002 | `jobs`, `processing_logs`, `approvals`, `audit_logs` |
| 0003 | `user_sessions`, `connected_accounts`, `oauth_tokens`, `contacts`, `email_addresses`, `emails`, `email_summaries` |
| 0004 | `tasks`, `memory_records`, `chat_sessions`, `chat_messages`, `daily_briefings` |
| 0005 | More than one mailbox |
| 0006, 0008 | Tables for WhatsApp, and their removal. 0008 leaves them alone if they hold anything. |
| 0007 | Lowers the priority of stored promotions |
| 0009 | `notification_logs`, the send permission, briefing by email, the limit for stored mail |
| 0010 | The owner's own priority for an email |
| 0011 | `sign_ins`, instead of one sign-in inside `user_sessions` |
| 0012 | Rules for senders, `reply_drafts`, `alerts` |

## What is deleted, and when

| Data | Deleted |
|---|---|
| Emails, their summaries, drafts and alerts, briefings | When older than the owner's limit. Without a limit, never. |
| Tasks, notes, conversations | When the owner deletes them. Conversations cannot be deleted yet. |
| Tokens and mail passwords | On disconnecting. The send token also when the briefing email is turned off. |
| Sign-ins at Google and Microsoft | At the next sign-in, when they expired more than a day ago |
| Saved state of a workflow | When it finishes |
| Audit log | Never |
