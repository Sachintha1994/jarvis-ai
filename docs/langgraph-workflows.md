# LangGraph workflows

As built. There are small separate graphs rather than one large one, so each can be tested, retried and changed alone. All are fixed pipelines except the assistant, which chooses its own steps.

## Shared rules

- State holds IDs and results, never message bodies. Nodes load content from the database when needed. This keeps private text out of checkpoints.
- Every LLM call returns a Pydantic model. Invalid output gets one repair attempt, then fails.
- Network nodes have a LangGraph retry policy for timeouts, 429 and 5xx. Longer outages are handled by job retries. While the local model is loading or switched off, a job waits 30 seconds and looks again, which uses up no attempt.
- Message content is passed inside a labelled untrusted block. Pipelines that read it have no tools.
- Prompts are versioned files, and the version is saved with each result.
- `thread_id` is `<workflow>:<record id>`, so a retried job resumes its own run. A database lock stops two workers from advancing the same run.
- Saved state is deleted when a run finishes.

```python
class AgentState(TypedDict, total=False):
    user_id: str
    subject_id: str                 # email, briefing or chat session
    attempts: int
    result: dict | None             # validated output
    model: str                      # which model gave it
    error: AgentError | None
    action: ProposedAction | None   # type and exact payload
    approval_id: str | None
    decision: str | None
```

Each workflow extends this with its own fields. The job ID is passed to each run separately, because a retry has its own.

## 0. Engine check

```mermaid
flowchart LR
    S([start]) --> A[analyse<br/>LLM, no tools]
    A -->|invalid, first time| A
    A -->|routine, or invalid again| E([end])
    A -->|urgent| O[propose_action]
    O --> P[create_approval]
    P --> W[wait_for_decision<br/>interrupt]
    W -->|approved| X[execute_action]
    W -->|rejected or expired| E
    X --> E
```

A self-check on made-up messages that uses every shared part. The approved action only writes an audit entry. It is the pattern to copy for the workflows below.

## 1. Email analysis

```mermaid
flowchart LR
    S([start]) --> A[analyse<br/>LLM, no tools]
    A -->|invalid, first time| A
    A -->|valid| W[save]
    A -->|invalid again| F[mark_failed]
    W --> E([end])
    F --> E
```

`analyse` reads the email from the database each time, so its text is never in the state. One job per email makes a separate check for "already analysed" unnecessary, and `save` can run twice without harm.

Output: priority, summary, requires_reply, action_items, deadline and the exact text the deadline came from. The code then checks it:

- A deadline is kept only if the quoted text is in the email and the date is plausible. A date without a time means the end of that day in the owner's timezone.
- `SPAM` never gets action items, a deadline or a reply flag, because spam often makes demands. Neither does an offer, which is what the model calls kind `OFFER` and Gmail a promotion, and an offer is never more than `NORMAL`.
- When there is something to do, a deadline today or tomorrow makes the priority `URGENT`, and a later one at least `IMPORTANT`. Small models find the date but often still say `NORMAL`.
- A priority the owner chose, for the email or as a rule for its sender, is stored apart and wins over all of this, also when the mail is read again. If the owner called it `SPAM` before the model came to it, it makes no tasks.
- Answers that are too long are cut.

Before the model sees the text, each link is cut to its site and repeated lines go, because tracking links can be most of a mail. Of a Gmail promotion only the first 1,500 characters are read, after all other mail.

The received date and the sender's importance are known facts and go into the instructions. Everything the sender wrote, their name included, stays in the untrusted part. A sender is `HIGH` when the owner wrote to them at least three times in 90 days.

With Gemini, real mail is held back until `GEMINI_PAID_TIER=true`. The jobs wait without failing. The local model has no such limit.

`python -m app.cli evaluate-emails` measures the prompt with a real model on made-up emails.

## 2. Tasks and memory

No graph of their own. Saving an email's analysis also adds one task for each action item, in the same transaction, unless the mail is spam. Nothing is learned from messages: memory holds only what the owner writes or approves.

## 3. Daily briefing

```mermaid
flowchart LR
    S([start]) --> G[collect<br/>SQL only, saved at once]
    G --> C[word<br/>LLM, no tools]
    C -->|valid| P[add_wording]
    C -->|invalid, first time| C
    C -->|invalid again| E([end])
    P --> E
```

Counts, lists and a top three by rules are saved before the model is asked, so the briefing exists even when the model is away. With several mailboxes, each one has its own figures and mail, and the model adds a sentence or two for each. The model adds two to four sentences overall and may reorder the top three, by number, from the choices the code gives it. A made-up number is ignored. Emailing the briefing is an ordinary job, not part of the graph.

## 4. Assistant chat

```mermaid
flowchart LR
    S([start]) --> A[think<br/>LLM, no tools]
    A -->|wants a search, twice at most| N[note_search]
    N --> A
    A -->|answer| C[choose_action]
    C -->|nothing to change| V[save]
    C -->|a change| P[create_approval]
    P --> V
    V -->|no change| E([end])
    V -->|a change| W[wait_for_decision<br/>interrupt]
    W -->|approved| X[execute_action]
    W -->|rejected or expired| E
    X --> E
```

- The model gets the open tasks, the notes, the latest mail, and mail that contains the words of the question. It returns one JSON answer. The code runs the searches and builds the exact change.
- Changes it can propose: add a task, finish a task, remember a note. Each needs approval, and the text beside the card comes from the code, because models like to say that something is already done.
- Mail named as a source must exist, or it is dropped.

### How approval works

1. `propose_action` chooses the action and an approval ID, and that is saved. `create_approval` then stores the exact payload and its hash under that ID, so a crash between the two cannot create a second approval.
2. `wait_for_decision` calls `interrupt()`. The state is saved in PostgreSQL and the run stops, possibly for hours.
3. The owner decides in the dashboard. The API records it and enqueues a resume job.
4. The worker resumes the same thread with `Command(resume=...)`.
5. `execute_action` checks the approval and the hash in the database and runs the stored payload in the same transaction that marks it used, so it runs once.

On resume, LangGraph runs the interrupted node again from its start. That is why creating the approval, waiting and executing are three separate nodes.

## 5. Reply draft

```mermaid
flowchart LR
    S([start]) --> A[write<br/>LLM, no tools]
    A -->|invalid, first time| A
    A -->|valid| W[save]
    A -->|invalid again| F[mark_failed]
    W --> E([end])
    F --> E
```

The run belongs to a request, not to the email, so asking again starts a new one and the older result is dropped. The model sees this one email and what the owner wants to say. It does not get notes, tasks or other mail, because a hostile email could ask for them in the answer. The owner's wish is an instruction, the email never is. Links in the answer are replaced by `[link]` in code.

The model names the sender's questions first. Without a wish from the owner, it leaves a gap in square brackets for each answer instead of inventing one. With a wish, it first says in English what the owner wants, because a wish in romanized Sinhala was lost without that step.

A draft that the owner asked for goes before everything else. Saving an analysis plans one for mail of the last 2 days that needs a reply, which waits until all mail has been read, and is dropped if the owner has answered by then.

## Tests for each graph

A fake LLM returns scripted output. Each graph is tested for the normal path, invalid output, an LLM outage, and a restart in the middle. The email graph also runs against a set of injection attempts. A small labelled set of synthetic emails measures classification quality when a model or prompt changes.
