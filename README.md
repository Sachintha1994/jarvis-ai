# Jarvis AI

A personal assistant that reads your email, picks out what matters, tracks tasks and deadlines, and writes you one briefing at 7:00 AM (Asia/Colombo).

**Status: built, and runs on your own computer. The files for a server are ready, but nothing is on the internet.** See [implementation status](docs/implementation-status.md).

## What it does

- Summarises and prioritises email, and flags what needs a reply
- Reads the mailboxes you add: Gmail, Outlook, Yahoo, company mail
- Keeps your rules for senders, such as "always Normal"
- Writes reply drafts for you to check and copy
- Shows a notification for urgent email and close deadlines while it is open in the browser
- Extracts tasks and deadlines, and reminds you inside Jarvis
- Remembers what you tell it to remember
- Shows a daily briefing, and emails it to you if you turn that on
- Answers questions about all of this in a chat

## What it does not do

- Send or delete anything without your approval. The only email it can send is the briefing to your own address, after you turn it on.
- Change your mailboxes. It only reads them.
- Read WhatsApp or any other messages

## Stack

Python 3.13, FastAPI, LangGraph, a local model on llama.cpp or Google Gemini, PostgreSQL with pgvector, React, TypeScript, Tailwind CSS, Docker, Nginx, Oracle Cloud (Always Free).

## Run it

You need Docker with Compose.

1. Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD`. Any long random value works.
2. Choose the language model in the same file. The default is a free one that runs on your computer. It needs about 7 GB of free memory and downloads about 5 GB the first time. With less memory, set `LLM_PROVIDER=sample` and leave `COMPOSE_PROFILES` empty to try everything else.
3. Start everything:

   ```
   docker compose up --build --wait
   ```

4. Create your account. It asks for a password.

   ```
   docker compose exec api python -m app.cli create-owner --email you@example.com
   ```

5. Open http://localhost:8000 and log in. The API documentation is at http://localhost:8000/docs.

Stop it with `docker compose down`. The database is kept. Adding `-v` also deletes the database.

If port 5432 or 8000 is already used, change `POSTGRES_PORT` or `API_PORT` in `.env`. Changing `POSTGRES_PASSWORD` after the first start does not change the existing database's password.

## Connect your email

Follow [docs/email-setup.md](docs/email-setup.md). Start with your main Gmail, then add others under Integrations. Each mailbox gets its own summary. New mail is fetched every 10 minutes, or at once with "Check for new mail" on the overview.

Mail is stored and read on your own computer. With `LLM_PROVIDER=gemini` it is sent to Google for analysis, and only after you set `GEMINI_PAID_TIER=true`.

Other commands, each after `docker compose exec api python -m app.cli`:

- `change-password` also logs out every browser.
- `disconnect-mail` stops reading every mailbox and deletes the saved tokens and passwords.

## Email the briefing to yourself

It is off until you turn it on: **Settings**, then **Turn it on at Google** under "Briefing by email". Google asks for a permission of its own to send mail, because the reading permission cannot. Jarvis uses it only for the briefing, to your own address. Settings lists the last emails, and **Stop sending it** turns it off. See [email setup](docs/email-setup.md#email-the-briefing).

## Rules, reply drafts and notifications

- **Sender rules.** Open an email and choose its priority. Jarvis then asks whether all mail from that address should have it. Settings lists the rules. A choice for a single email wins over a rule.
- **Reply drafts.** On the page of an email, say what the reply should say, or leave it empty, and press "Write a draft". New mail that needs a reply gets one by itself, after all other mail has been read. That can be turned off in Settings. You copy the text into your mail program. Jarvis cannot send it.
- **Notifications.** Turn them on under **Settings**, and allow them when the browser asks. Jarvis must stay open in a tab, also minimised.

## Keep mail for a limited time

Under **Settings**, "Keep mail for" is set to Always. With 3 months, 6 months or 1 year, Jarvis deletes older emails, summaries and briefings of its own copy. Your mailbox and your tasks stay as they are.

## Back up

One encrypted backup a day in the folder `backups`, 14 are kept. Set these in `.env`, then start again:

```
COMPOSE_PROFILES=local-llm,backup
BACKUP_PASSPHRASE=a long passphrase of at least 16 characters
```

Keep the passphrase and `TOKEN_ENCRYPTION_KEYS` somewhere else too. Without the passphrase a backup cannot be opened. How to check and restore one is in [deployment](docs/deployment.md#backups).

## Measure the model

To measure how well the model classifies mail, run `docker compose exec worker python -m app.cli evaluate-emails`. It uses 28 made-up emails.

## What works without an AI model

With `LLM_PROVIDER=sample` you can read and search mail, and keep tasks, contacts and notes. Priorities, summaries, tasks from mail, answers in the chat and the words of the briefing need a model. On an ordinary computer the free model takes half a minute or more for each email and each question. It understands Sinhala written in English letters, but answers it in Sinhala letters or in English.

### Make the free model faster

It works on the processor, so it needs as many processor threads as you can spare. On Windows, Docker gets them from the file `.wslconfig` in your user folder. For a computer with 12 logical processors and 24 GB of memory:

```
[wsl2]
memory=10GB
processors=10
```

Then run `wsl --shutdown` and start Docker Desktop again. The model takes all but two of them, unless `LLM_THREADS` in `.env` says otherwise. Offers and newsletters that Gmail files under Promotions are read last.

## Try the engine

This sends a made-up urgent message through the whole engine:

```
docker compose exec worker python -m app.cli engine-check
```

The model classifies it, and the engine proposes an action and stops. Open http://localhost:8000/docs, use `GET /approvals` to see what is waiting, then `POST /approvals/{approval_id}/decision` with `{"decision": "APPROVED"}`. A few seconds later the approval shows `EXECUTED`. The action only writes an audit entry. Add `--sample routine` for a message that needs no approval.

## Develop and test

You need Python 3.13 and the Compose database running. On Windows, use WSL for this part, because the PostgreSQL driver does not support the default Windows event loop.

```
cd backend
python -m venv .venv
source .venv/bin/activate
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
pytest
```

Tests create and delete their own databases, so your data is not touched. `pytest -m "not integration"` runs the tests that need no database.

## Documents

- [Implementation plan](JARVIS_AI_IMPLEMENTATION_PLAN.md), the owner's
- [Implementation status](docs/implementation-status.md), with the evidence for each phase
- [Technical decisions](docs/technical-decisions.md), and where they differ from the plan
- [Known issues](docs/known-issues.md)
- [Email setup](docs/email-setup.md)
- [Deployment](docs/deployment.md), backups and monitoring
- [Architecture](docs/architecture.md)
- [Database schema](docs/database-schema.md)
- [LangGraph workflows](docs/langgraph-workflows.md)
- [API contracts](docs/api-documentation.md)
- [Security](docs/security.md)
- [CLAUDE.md](CLAUDE.md), the working rules for Claude Code
