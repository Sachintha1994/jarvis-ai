# Architecture

As built. Facts about outside services were read on 2026-12-22, sources are at the end. Why it is this way, and where it differs from the plan, is in [technical-decisions.md](technical-decisions.md).

Jarvis is an assistant for one owner. It reads their mailboxes, turns mail into summaries, tasks and one briefing at 07:00 Asia/Colombo, and answers questions. Three requirements shape the design more than the rest:

- Everything it reads was written by strangers, so mail is untrusted input to a language model.
- Nothing is sent or deleted without the owner's approval.
- Syncs, analyses and briefings must survive restarts and must not run twice.

## 1. Overview

```mermaid
flowchart TB
    Browser[React dashboard] --> Web[Nginx, HTTPS<br/>on a server only]
    Web --> API[FastAPI<br/>login, validation, thin routes, screens]
    API --> SVC[Services]
    SVC --> DB[(PostgreSQL<br/>app data, jobs, checkpoints)]
    DB -->|claim jobs| Worker
    subgraph Worker[Worker process]
        SCH[Minute check<br/>enqueues only]
        RUN[Job runner]
        LG[LangGraph workflows]
        RUN --> LG
    end
    RUN -->|read-only| Mail[Gmail, Outlook, IMAP]
    LG --> Model[Local model<br/>or Gemini API]
    RUN -->|briefing to the owner,<br/>separate permission| Send[Gmail send]
    Backup[Backup, daily, encrypted] --> DB
    Ops[Operations, on a server only] -.->|checks| API
```

The API and the worker are the same Docker image started with different commands. The API accepts requests, writes rows and enqueues jobs. The worker does everything slow or retryable.

- Messages do not flow from the API straight into LangGraph. They are stored first and then processed from the queue, so a crash or an outage of the model loses nothing.
- The email and briefing "agents" are fixed pipelines with no tools. Only the assistant chooses its own steps, and its changes need approval. This is the main defence against prompt injection.
- PostgreSQL is shared storage used at every step, not the last stage.

### Layers

```
api → services → repositories → models
          ↓
   agents / graph → LLM port
          ↓
   integrations (gmail, outlook, imap, llm)
```

- **api**: parse, authenticate, call one service, return a schema.
- **services**: business rules and transactions. The only layer that commits.
- **repositories**: SQLAlchemy queries, always filtered by `user_id`.
- **agents**: one LangGraph workflow per folder. **graph**: shared state, nodes and routing helpers.
- **integrations**: external clients behind small `Protocol` interfaces, so tests use fakes.
- Dependencies are passed by constructor and wired with FastAPI `Depends`. No container library.

| Component | Does |
|---|---|
| `api` | Answers the browser, serves the screens, writes rows and enqueues jobs |
| `worker` | Fetches mail, runs the model, writes and emails briefings, deletes what is past its limit |
| `postgres` | All data, the job queue and the state of workflows |
| `llm` | The local model. No published port. |
| `backup` | One encrypted backup a day. Optional on a computer, always on a server. |
| `web`, `certbot`, `operations` | Server only: HTTPS and limits, certificates, checks and copies of backups |

## 2. Core flows

**Mail sync.** Each mailbox has its own job, so one that fails does not hold up the others. Outlook uses delta links for each folder, and IMAP uses UID and UIDVALIDITY. For Gmail, every 10 minutes the worker calls `history.list` from the stored history ID, fetches new messages and upserts on Gmail's message ID. History is typically kept for at least a week; a 404 means the ID is too old, and the worker falls back to a full sync of a bounded recent period. Polling is enough for a daily briefing, and it avoids Pub/Sub and its watch renewal at least every 7 days.

**Daily briefing.** Once a minute the worker looks whether it is past the owner's time and today's briefing is missing, and enqueues one job for that day. Figures come from SQL and are saved first, then the model adds words. If the computer was off at 07:00, the briefing is written when it is on again.

**Jobs.** Workers claim rows with `FOR UPDATE SKIP LOCKED`, hold a time-limited lease and retry with exponential backoff up to 5 attempts, after which the job is marked `DEAD` and shown in the dashboard.

**Emailing the briefing.** Only when the owner turned it on. It waits up to an hour for the model's words. A row for that day is marked `SENDING` before the call, and a database rule allows one row a day. What surely did not leave is tried again, up to 8 times. If the answer is unclear or the process stopped, the row becomes `UNCERTAIN` and nothing is sent again.

**Alerts.** Once a minute the worker notes new urgent mail and deadlines that come close, each once. An open Jarvis page asks for them once a minute and shows them as notifications of the operating system. Whether each still matters is checked at that moment.

**Deleting old mail.** Only with a limit chosen by the owner, 500 emails a minute, recorded in the audit log.

## 3. Technology

Exact versions are in `requirements.txt` and `package-lock.json`.

| Area | Choice | Note |
|---|---|---|
| Language | Python 3.13 | The plan asks for 3.12 or later. |
| API | FastAPI 0.168, Pydantic 2.14, Uvicorn 0.58 | |
| Database | PostgreSQL 17 with pgvector | |
| Data access | SQLAlchemy 2.1 async, Alembic 1.20, **psycopg 3** | LangGraph's checkpointer needs psycopg 3, so one driver serves both. |
| Agents | LangGraph 1.3, langgraph-checkpoint-postgres 3.3 | LangChain only for its Gemini integration (langchain-google-genai 4.6). |
| Text model | Gemma 4 E4B on llama.cpp | `gemini-3.8-flash` with `LLM_PROVIDER=gemini` |
| Embeddings | None | Search by meaning would need a second model in memory. The few notes all fit into the prompt, and mail is searched by words. |
| Scheduler | The worker's own minute check | |
| Logging | structlog, JSON | Never logs message bodies or tokens. |
| Frontend | React 19, TypeScript, Vite 8, Tailwind 4, TanStack Query 5 | Built files are committed. |
| Tests | Pytest, with a real PostgreSQL | SQLite cannot test pgvector or `SKIP LOCKED`. |

## 4. Server

**Not deployed yet.** The owner chose Oracle Cloud Always Free on 2026-12-22. One Ampere A1 instance runs `docker-compose.yml` with `docker-compose.prod.yml`. Only ports 80 and 443 are open, and SSH only to the owner. The steps are in [deployment.md](deployment.md).

Nothing depends on Oracle: it is plain Docker Compose on Linux, so it can move to any server.

What Oracle's pages say (read 2026-12-22):

| Fact | What it means here |
|---|---|
| Free A1 total: 2 OCPUs and 12 GB memory, 200 GB of disk, 20 GB of Object Storage, 10 TB outbound a month | The model needs about 7 GB of it. Its speed there is not measured. |
| A1 is ARM | Images must be built for `linux/arm64`. Every pinned Python package has an ARM build. The image itself has not been built or run on ARM yet. |
| An Always Free instance may be reclaimed when CPU, network and memory all stay under 20% for 7 days | A quiet assistant can fall under this. The model's memory should keep it above. Copy backups elsewhere, and use the outside monitoring. |
| Free instances exist only in the home region, which can be out of capacity | Choose the home region with care at sign-up. |
| The card is not charged unless the account is upgraded | Do not upgrade without a budget alert. |

## 5. Sources

- Google: [Manage App Audience](https://support.google.com/cloud/answer/15549945), [restricted scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification), [Gmail sync](https://developers.google.com/workspace/gmail/api/guides/sync), [Gmail push](https://developers.google.com/workspace/gmail/api/guides/push)
- Forum, unresolved: [Publish app disabled](https://discuss.google.dev/t/google-auth-platform-publish-app-disabled-for-external-testing-personal-use-oauth-app/402925)
- Gemini: [model deprecations](https://aistudio.google.com/docs/deprecations), [API terms](https://ai.google.dev/gemini-api/terms)
- Oracle: [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm), [Free Tier](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm)
- LangGraph: [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
