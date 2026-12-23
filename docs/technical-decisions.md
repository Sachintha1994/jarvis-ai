# Technical decisions

What was decided, why, and where the project differs from [the plan](../JARVIS_AI_IMPLEMENTATION_PLAN.md). Decisions marked **owner** were the owner's own.

## Where it differs from the plan

| Plan | Here | Why |
|---|---|---|
| Google Gemini | **Owner.** Gemma 4 E4B on llama.cpp, on the owner's own machine | No cost, and mail does not go to an AI company. Google may use what is sent to the unpaid tier, and its terms say not to send personal data there. Gemini is still there: `LLM_PROVIDER=gemini` with a paid key. |
| AWS EC2 or VPS | **Owner.** Oracle Cloud Always Free | No cost. It is plain Docker Compose, so any Linux server works. |
| Gmail only | **Owner.** Gmail, Outlook, Microsoft 365 and IMAP | The owner asked for company mail, Outlook and Yahoo. Google's rules mean each Gmail needs its own project. |
| Semantic retrieval with pgvector "where it provides value" | Not used. The extension is installed. | All notes fit in one question to the model, so nothing has to be searched. Mail is searched by its words. A second model for embeddings would take memory from the first. |
| `scheduler/` folder | A check once a minute in the worker | The database allows one job for each day, so several workers cannot write two briefings. No library or lock is needed. |
| `frontend/Dockerfile` | The API serves the built screens | One address, no cross-site settings, no Node on the server. |
| `agents/memory`, `agents/task` | Part of the email analysis and the assistant | Tasks come out of the analysis in the same step. Nothing is remembered from mail by itself, see below. |
| `graph/edges.py`, `graph/workflow.py` | One small graph in each `agents/` folder, shared steps in `graph/nodes.py` | Each can be tested, retried and changed alone. |
| `pages`, `components`, `hooks`, `services`, `types` | `screens/`, `ui.tsx`, `api.ts` | The frontend is small enough for fewer files. |
| `reminders` table | `tasks.remind_at` | A task has one reminder. |
| `user_preferences` table | Columns on `users` | Five values for one owner. |
| `briefing_sources` table | IDs of the emails and tasks inside the briefing | They are only ever read together with it. |
| `/health` and `/ready` | The same answer at both | Both check the database. `/health/live` only says that the process runs. |
| `/assistant/history` | The same list as `/assistant/chats` | The screens need one conversation at a time. |
| New mail "since the last successful sync" in the briefing | The 24 hours before the briefing | Mail is fetched every 10 minutes, so the last sync would leave almost nothing. |

## Email and approval

- **The email pipeline has no tools.** A message can mislead the model, but the model can only fill in a form that the code checks. Only the assistant proposes changes, and each needs a yes.
- **Memory holds only what the owner wrote or approved.** Otherwise a stranger could plant a "fact" in an email.
- **Sending has its own permission.** The read permission cannot send. When the owner turns on the briefing by email, Google asks for `gmail.send`, and that token is stored apart from the other and deleted when it is turned off. The code can send only to the owner's own address.
- **Each sign-in at Google or Microsoft has its own row** (2026-12-23). Before, a double click or a second window ended the first sign-in, and loading the return page again showed "expired or already used" instead of what had happened. Now the first answer is repeated, for about a day.
- **Reply drafts are text to copy** (2026-12-23). They are not put into the mailbox, because that needs a permission to write there. Nobody has to wait for them: they are written last, or first when the owner asks.
- **What may have left is not sent again.** Gmail has no key that would recognise a repeat. A refused connection or a "try later" is tried again up to 8 times. A timeout after sending is recorded as `UNCERTAIN`, because the briefing is in Jarvis anyway.
- **The figures of a briefing come from SQL.** The model adds words. Without it, the briefing is plain but complete, and the email waits for the words for at most an hour.

## Data

- **The owner's priority for an email is stored beside the model's, not over it** (2026-12-23). So reading the mail again cannot undo it, the owner can go back, and mail that the model has not read can have one. It changes nothing in the mailbox, tasks already made from the mail, or briefings already written.
- **A rule for a sender is stored on the address and applied when mail is read from the database** (2026-12-23). So stored mail follows at once, and removing the rule brings back what the model said. It covers one address, not a whole domain, because a domain can be shared by strangers. It also wins over the model's `SPAM`, because "always" was the owner's word.
- **Mail is kept until the owner sets a limit**, because deleting needs their decision. With a limit, emails, summaries and briefings go. Tasks stay, without the link to the email. The mailbox itself is never changed.
- **Outgoing mail is stored without its text**, only to know what was answered and who matters.
- **LangGraph's tables are in their own schema**, made by its own setup command. State holds IDs, not text, and is deleted when a run ends.

## Screens

- **What needs the owner comes first.** The overview opens with urgent mail and replies. Statistics are at the bottom.
- **The owner's palette** (2026-12-23): steel C9D0D6, slate 6F7780, lime C7FF2E, black 0A0A0A, ivory F7F7F1. The other shades lie between them, in `index.css`. Lime is the primary colour: the main button, where you are, and what waits for you, always with black on it, because lime text on a light page cannot be read. Red is the one colour from outside, only for urgent, overdue and failed.
- **Colour never stands alone.** An icon or a word always goes with it.
- **TASA Orbiter, served by Jarvis itself.** The owner chose the look from a picture. Of 55 free fonts compared with it, this one (OFL) has the closest letters. The name of the font in the picture is not known. The page loads nothing from another site. It has no Sinhala letters, so those come from the system font.
- **Notifications come from the open page** (2026-12-23), which asks Jarvis once a minute. Reaching a closed browser would need the push service of Google, Microsoft or Mozilla. The server hands out each alert once, so several tabs do not repeat it.
- **No icon package.** The icons are in `icons.tsx`.
- **On a phone the daily screens are in a bar at the bottom**, within reach of the thumb. The others are behind "More".

## Server

- **Backups are encrypted with a passphrase** before they touch the disk, and each is read to the end after it is written. A restore keeps the database of before under another name.
- **Going back restores the backup from before the update** together with the old version, because an old version may not understand a newer database.
- **Monitoring is a call to a free outside service.** Something on the server itself could not say that the server is gone.
- **Certificates:** Let's Encrypt through certbot, free, renewed by itself.
