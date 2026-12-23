# Implementation status

Phases, acceptance criteria and evidence for [the plan](../JARVIS_AI_IMPLEMENTATION_PLAN.md) (Gmail-only edition, 2026-12-23). Last updated 2026-12-23.

| Phase | State | What is still open |
|---|---|---|
| 1. Foundation | Complete | |
| 2. LangGraph engine | Complete, with a local model | |
| 3. Gmail | Built, and running on the owner's computer since 2026-12-22 | The owner's judgement of the summaries. Access beyond 7 days, to be seen on 2026-12-29. |
| 4. Memory and tasks | Complete | |
| 5. Daily briefing | Built. Email is off. | The first real email, which only the owner can allow |
| 6. Dashboard | Complete | Automated browser tests |
| 7. Hardening and deployment | Prepared and tried on a local copy | A server, a domain and the owner's approval |

"Tested" below means with made-up mail and imitations of the outside services, unless it says otherwise. The names in brackets are test files in `backend/tests`.

## Phase 1: Foundation and infrastructure

| Criterion | Evidence |
|---|---|
| Application and Docker services start | `docker compose up --build --wait` reports every container healthy, also on the owner's computer |
| Database connection | `/health` reports it, and gives 503 when the database is down (test_health, test_database) |
| Migrations run | Forward, back and forward again, and the models match them (test_database) |
| Health returns 200 | test_health. `/ready` gives the same answer. |
| Tests and lint pass | See "Last full check" below |

## Phase 2: LangGraph core engine

| Criterion | Evidence |
|---|---|
| Graph runs end to end | `engine-check` in Docker, and test_engine |
| State and checkpoints persist | A run finishes after a worker restart in the middle (test_engine) |
| Conditional routing | Urgent, routine, rejected, expired and failed paths (test_graph, test_engine) |
| Invalid model output | One repair, then a clean failure (test_engine) |
| No live credentials needed | All outside services are imitations (fakes.py) |

The Gemini client was tested against an imitation of its API only. No call to the real service has been made, because the owner chose the free local model.

## Phase 3: Gmail integration

| Criterion | Evidence |
|---|---|
| OAuth works with a configured account | The owner connected their real Gmail on 2026-12-22 |
| Messages are fetched and stored | The owner's real mail arrived. Sync paths in test_gmail. |
| Repeated sync adds no duplicates | Repeated, full and simultaneous syncs (test_gmail) |
| Summaries and classes fit a schema | test_email_analysis, test_gmail |
| Quota errors and token expiry | Rate limit, expired, withdrawn and early-ended tokens (test_gmail) |
| No credentials committed | `.env` is ignored. The database holds only ciphertext (test_gmail). |

Quality of the chosen model on 28 made-up emails: 27 right. An email counts only if its priority, reply and deadline are all right, and the instructions were tuned on some of these emails, so real mail will score lower. On 26 of them, Qwen3.5 4B got 22 and Gemma 4 E2B 15, and the latter followed instructions hidden in emails.

Beyond the plan: Outlook, Microsoft 365 and IMAP mailboxes. Outlook was tested with an imitation, IMAP also against a real Dovecot server, neither with a real account.

## Phase 4: Personal memory and task management

| Criterion | Evidence |
|---|---|
| Tasks persist and can be filtered | test_everyday |
| Source email references | Kept on each task, one task for each action item (test_everyday) |
| Memory retrieval | Every question to the assistant comes with all notes (test_everyday). See [why not pgvector](technical-decisions.md). |
| User data is isolated | Records of someone else are not found (test_everyday, test_gmail) |
| Memory updates and deletion | test_everyday, test_delivery |

Retention: Settings has "Keep mail for". It is off until the owner chooses 3 months, 6 months or 1 year.

## Phase 5: Daily briefing and automation

| Criterion | Evidence |
|---|---|
| On demand | "Write it again" on the briefing screen (test_everyday) |
| Configured timezone | 07:00 Asia/Colombo by default, tested around the hour (test_everyday) |
| No duplicate briefings | One row a day by a database rule, one job by a second (test_everyday, test_jobs) |
| Email failures are logged and retried safely | What did not leave is tried again, what may have left is not (test_delivery) |
| Works with no new mail | test_everyday |

## Phase 6: Frontend dashboard

| Criterion | Evidence |
|---|---|
| Talks to the backend | Used by the owner. New screens driven in Chromium against an imitation of the API on 2026-12-23. |
| Protected pages need a login | Every private address gives 401 without one (test_everyday, test_dashboard) |
| Data and error states | Checked by hand in Chromium |
| Responsive | Widths from 320 to 1536, light and dark, in Chromium with made-up mail: nothing overflows |
| Accessible | axe-core, WCAG 2.2 AA rules, on every screen in 10 sizes and themes on 2026-12-23: no findings. Not tried with a screen reader. |

All eight pages of the plan are there. The Gmail page is called Integrations, because it covers every mailbox.

## Beyond the plan: sender rules, reply drafts, notifications

Added on 2026-12-23, at the owner's request.

| What | Evidence |
|---|---|
| A rule for a sender covers old and new mail, and the owner's choice for one email wins | test_rules_drafts_alerts. Offered, set and shown in Chromium. |
| Drafts are only written for mail that needs one, after all mail has been read | test_rules_drafts_alerts |
| Nothing is sent, and a hostile email gets no notes or links into a draft | test_rules_drafts_alerts |
| A draft from the button to the copied text | In Chromium with a worker and Gemma 4 E4B, on made-up mail. A wish in romanized Sinhala was followed. |
| Drafts do not invent answers | Six made-up cases tried by hand with Gemma 4 E4B, which left gaps. The instructions were tuned on them. |
| Each notification is shown once, and none for what the owner already knows | test_rules_drafts_alerts, test_alerts |
| Notifications in the browser | Chromium with an imitation of the system's popup. **A real Windows popup has not been seen.** |

## Phase 7: Testing, hardening and deployment

Tried on 2026-12-23 on a local copy of the server, with a made-up domain and an own certificate authority:

| Criterion | State |
|---|---|
| Production deployment is healthy | **Not deployed.** All containers were healthy on the local copy. |
| HTTPS | Worked on the copy: redirect, HSTS, TLS 1.1 refused, unknown names refused. **Let's Encrypt not tried**, because it needs a real domain. |
| Secrets not in images or logs | The image has no `.env`. A leak was found and fixed: the web server's default log had Google's sign-in code in it. |
| Backup and restore | Verified: encrypted backup, restore with all data, a tampered file and a wrong passphrase refused, 14 kept |
| Monitoring | A broken certificate was reported, and its repair. Log files are limited to 50 MB for each container. |
| Update and going back | Both scripts worked |
| Critical tests pass | See below |

What is needed from the owner, in this order: approval to deploy, an Oracle Cloud account, a domain name, and Google's permission for the new address. The steps are in [deployment.md](deployment.md). Two-factor login should come first, see [known-issues.md](known-issues.md).

## Last full check

2026-12-23:

- `pytest`: 321 passed, on PostgreSQL 17
- `ruff check`, `ruff format --check`, `mypy` (strict, 188 files): clean
- `npm run build` gives exactly the committed screens
- `pip-audit`: no known vulnerabilities
- A database of the version before, with an account, a token and an email in it, was upgraded with nothing lost. Migration 0012 came after that, and was run forward, back and forward again.

## Out of scope

WhatsApp, by the owner's decision of 2026-12-23. The code that existed was removed. Its tables are dropped by the migration only if they are empty.
