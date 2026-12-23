# JARVIS AI -- Personal AI Assistant

## Complete Implementation Plan (Gmail-Only Edition)

**Project type:** Personal AI Assistant\
**Development approach:** Autonomous, phase-by-phase implementation\
**Primary framework:** LangGraph\
**Backend:** Python 3.12+, FastAPI\
**LLM:** Google Gemini API\
**Database:** PostgreSQL + pgvector\
**Primary integration:** Gmail API\
**Frontend:** React + TypeScript\
**Infrastructure:** Docker, Docker Compose, AWS EC2 or VPS

------------------------------------------------------------------------

## 1. Project Overview

Build a secure personal AI assistant that analyzes authorized Gmail
messages, identifies important information, extracts tasks and
deadlines, maintains useful personal context, and generates daily
briefings.

### Main objectives

-   Read and summarize newly received Gmail messages.
-   Identify important and urgent emails.
-   Detect emails that may require a reply.
-   Identify important senders and conversations.
-   Extract tasks, follow-ups, and deadlines from emails.
-   Maintain user preferences and useful long-term context.
-   Generate a consolidated daily briefing.
-   Deliver briefings through a web dashboard and email.
-   Provide a conversational assistant interface.

**Scope decision:** WhatsApp integration is explicitly excluded from
this project. Do not implement WhatsApp, WhatsApp Business Cloud API,
WhatsApp webhooks, WhatsApp agents, or WhatsApp notifications.

------------------------------------------------------------------------

## 2. Technology Stack

### Backend

-   Python 3.12+
-   FastAPI
-   Pydantic
-   SQLAlchemy
-   Alembic

### AI and orchestration

-   LangGraph
-   LangChain integrations where useful
-   Google Gemini API
-   Structured LLM outputs
-   Embeddings for semantic retrieval

### Database

-   PostgreSQL
-   pgvector
-   LangGraph PostgreSQL checkpointer

### Integrations

-   Gmail API
-   Google OAuth 2.0
-   Google Calendar API (future enhancement only; not part of the
    initial MVP)

### Frontend

-   React
-   TypeScript
-   Tailwind CSS

### Infrastructure and quality

-   Docker
-   Docker Compose
-   Nginx
-   AWS EC2 or another VPS
-   HTTPS
-   Pytest
-   Ruff
-   Mypy or Pyright
-   CI pipeline (future enhancement)

------------------------------------------------------------------------

## 3. High-Level Architecture

``` text
                      DATA SOURCE
                           |
                        Gmail API
                           |
                         FastAPI
                           |
                  Gmail Integration Service
                           |
                    LangGraph Engine
                           |
           +---------------+---------------+
           |               |               |
       Email Agent     Task Agent      Memory Agent
           |               |               |
           +---------------+---------------+
                           |
                  Briefing Generator
                           |
                       PostgreSQL
                           |
                  +--------+--------+
                  |                 |
               Dashboard       Email Report
```

### Architectural principles

-   Keep API routes thin; put business logic in services.
-   Separate provider integrations from domain logic.
-   Use dependency injection.
-   Use asynchronous processing for long-running work.
-   Persist processing status and external message identifiers.
-   Make synchronization idempotent.
-   Keep LangGraph state and application domain data conceptually
    separate.
-   Use explicit timeouts, retries, and error handling.
-   Treat email content and attachments as untrusted input.

------------------------------------------------------------------------

## 4. Suggested Repository Structure

``` text
jarvis-ai/
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   │   ├── email/
│   │   │   ├── memory/
│   │   │   ├── task/
│   │   │   └── briefing/
│   │   ├── graph/
│   │   │   ├── state.py
│   │   │   ├── nodes.py
│   │   │   ├── edges.py
│   │   │   └── workflow.py
│   │   ├── integrations/
│   │   │   └── gmail/
│   │   ├── api/
│   │   ├── core/
│   │   ├── database/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── scheduler/
│   │   └── main.py
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/
│   │   └── types/
│   └── Dockerfile
├── infrastructure/
│   ├── docker/
│   └── scripts/
├── docs/
│   ├── architecture.md
│   ├── database-schema.md
│   ├── api-documentation.md
│   ├── implementation-status.md
│   ├── technical-decisions.md
│   └── known-issues.md
├── docker-compose.yml
├── .env.example
├── .gitignore
├── CLAUDE.md
└── README.md
```

Claude Code may adjust this structure when there is a clear technical
reason. Document significant deviations.

------------------------------------------------------------------------

## 5. Implementation Phases

### Phase 1 -- Foundation and Infrastructure

Tasks: - Initialize the repository and Python project. - Configure
Python environment and dependency management. - Create FastAPI
application. - Configure Docker Compose. - Configure PostgreSQL and
pgvector. - Configure SQLAlchemy and Alembic. - Add environment
configuration and validation. - Add structured logging and global
exception handling. - Add health and readiness endpoints. - Add initial
tests and developer documentation.

Acceptance criteria: - Application starts locally. - Docker services
start successfully. - Database connection succeeds. - Migrations run
successfully. - Health endpoint returns HTTP 200. - Tests and lint
checks pass.

Deliverable: Running backend foundation.

### Phase 2 -- LangGraph Core Engine

Tasks: - Configure Gemini through environment-based settings. - Define
typed AgentState. - Create modular graph nodes and conditional edges. -
Implement a minimal workflow with test inputs. - Configure PostgreSQL
checkpointing. - Validate structured LLM outputs with Pydantic. - Add
timeout, retry, and failure handling. - Add workflow tests.

Acceptance criteria: - Graph runs end-to-end. - State and checkpoints
persist. - Conditional routing is tested. - Invalid model output is
handled safely. - Tests pass without requiring live credentials.

Deliverable: Working LangGraph foundation.

### Phase 3 -- Gmail Integration

Tasks: - Document Google Cloud project and Gmail API setup. - Implement
OAuth 2.0 authorization and callback. - Request minimum required scopes;
begin with read-only access. - Store and refresh OAuth tokens
securely. - Fetch recent messages and required metadata. - Parse
plain-text and HTML message bodies safely. - Implement incremental
synchronization. - Store provider message and thread identifiers. -
Prevent duplicate processing. - Classify messages as URGENT, IMPORTANT,
NORMAL, or SPAM. - Generate concise summaries. - Extract suggested
action items and deadlines. - Flag messages that may require a reply. -
Add unit and integration tests using mocks.

Acceptance criteria: - OAuth flow works with a configured test
account. - Messages are fetched and stored. - Repeated sync does not
create duplicates. - Summaries and classifications validate against
schemas. - API quota errors and token expiry are handled. - No
credentials are committed.

Deliverable: Gmail Intelligence Agent.

### Phase 4 -- Personal Memory and Task Management

Tasks: - Create user preference storage. - Create sender and
conversation context storage. - Implement task extraction and
persistence. - Support task status: PENDING, IN_PROGRESS, COMPLETED,
CANCELLED. - Store deadlines and source email references. - Add
short-term conversation context. - Add long-term memory retrieval. - Use
pgvector only where semantic retrieval provides value. - Add memory
update, retention, and deletion rules. - Test retrieval and isolation
between users.

Acceptance criteria: - Tasks persist and can be filtered. - Source email
references are retained. - Memory retrieval returns relevant records. -
User data is isolated. - Memory updates and deletion are tested.

Deliverable: Personal Memory and Task Engine.

### Phase 5 -- Daily Briefing and Automation

Tasks: - Configure scheduler using Asia/Colombo timezone. - Default
briefing time: 7:00 AM. - Fetch new emails since the last successful
sync. - Retrieve pending tasks and upcoming deadlines. - Identify urgent
and important emails. - Generate a concise prioritized briefing. - Store
each briefing and its source email references. - Deliver through
dashboard and email. - Track delivery attempts and outcomes. - Add
retries with idempotency and duplicate-report prevention. - Ensure only
one scheduler instance performs each scheduled job, or use a distributed
lock.

Daily briefing should include: - Total new emails. - Important emails. -
Urgent emails. - Emails requiring replies. - Key sender and conversation
summaries. - Extracted tasks. - Upcoming deadlines. - Recommended
priorities.

Acceptance criteria: - Briefing can be generated on demand. - Scheduled
execution uses the configured timezone. - Duplicate briefings are
prevented. - Email delivery failures are logged and retried safely. -
Briefing generation works when there are no new emails.

Deliverable: Automated Daily Assistant.

### Phase 6 -- Frontend Dashboard

Pages: - Overview - Daily Briefing - Email Intelligence - Tasks and
Reminders - Contacts / Senders - AI Assistant Chat - Gmail Integration -
Settings

Features: - Summary cards and recent activity. - Search, filters, and
pagination. - Email detail and summary views. - Task status
management. - Gmail connection status. - Loading, empty, and error
states. - Responsive desktop and mobile layouts. - Light and dark
themes.

Acceptance criteria: - Frontend communicates with backend APIs. -
Protected pages require authentication. - Data and error states display
correctly. - Responsive behavior is tested.

Deliverable: Personal Assistant Dashboard.

### Phase 7 -- Testing, Hardening, and Deployment

Tasks: - Complete unit, integration, and API tests. - Test OAuth refresh
and revocation scenarios. - Test scheduler retries and duplicate
prevention. - Review authentication and authorization. - Configure
production Docker images. - Configure Nginx and HTTPS. - Deploy to AWS
EC2 or a selected VPS. - Configure secrets outside source control. -
Configure database backup and restore procedures. - Configure
monitoring, health checks, and log rotation. - Document deployment and
rollback procedures.

Acceptance criteria: - Production deployment is healthy. - HTTPS is
enabled. - Secrets are not exposed in images or logs. - Backups and
restore procedures are verified. - Monitoring and error reporting
work. - Critical tests pass.

Deliverable: Production-ready application.

------------------------------------------------------------------------

## 6. Initial Database Entities

Design and document relationships before implementation. Suggested
entities:

-   users
-   connected_accounts
-   oauth_tokens
-   emails
-   email_summaries
-   tasks
-   reminders
-   daily_briefings
-   briefing_sources
-   user_preferences
-   memory_records
-   notification_logs
-   processing_logs

Use UUID primary keys where appropriate, UTC timestamps in storage, and
timezone-aware conversion for user-facing schedules. Add indexes and
uniqueness constraints for provider identifiers and idempotency keys.
Encrypt sensitive tokens at rest.

------------------------------------------------------------------------

## 7. API Contract Outline

### Health

-   `GET /api/v1/health`
-   `GET /api/v1/ready`

### Gmail

-   `GET /api/v1/gmail/auth`
-   `GET /api/v1/gmail/callback`
-   `GET /api/v1/gmail/emails`
-   `GET /api/v1/gmail/summaries`
-   `POST /api/v1/gmail/sync`

### Tasks

-   `GET /api/v1/tasks`
-   `POST /api/v1/tasks`
-   `PATCH /api/v1/tasks/{task_id}`
-   `DELETE /api/v1/tasks/{task_id}`

### Briefings

-   `GET /api/v1/briefings`
-   `GET /api/v1/briefings/latest`
-   `POST /api/v1/briefings/generate`

### Assistant

-   `POST /api/v1/assistant/chat`
-   `GET /api/v1/assistant/history`

All private endpoints must be protected by authentication and
authorization. Validate request and response schemas.

------------------------------------------------------------------------

## 8. Security and Privacy Requirements

-   Use OAuth 2.0 and minimum required Gmail scopes.
-   Start with Gmail read-only permissions.
-   Encrypt refresh tokens and other credentials at rest.
-   Never commit secrets or include them in logs.
-   Authenticate and authorize private API endpoints.
-   Apply rate limits and request size limits.
-   Validate and sanitize email content and attachments.
-   Defend against prompt injection: email content must never override
    system instructions.
-   Do not execute shell commands, code, or arbitrary tools based on
    email content.
-   Require explicit user approval before sending emails, deleting data,
    or performing sensitive/irreversible actions.
-   Maintain audit logs for sensitive operations.
-   Define retention and deletion behavior for stored emails and
    summaries.
-   Isolate user data and connected accounts.
-   Use secure backups and verify restore procedures.

------------------------------------------------------------------------

## 9. Operational Requirements

-   Use bounded retries with exponential backoff and jitter.
-   Set explicit timeouts for external API calls.
-   Make synchronization and scheduled jobs idempotent.
-   Track last successful synchronization.
-   Store processing status and error details without leaking sensitive
    content.
-   Use background workers for long-running tasks.
-   Avoid running duplicate schedulers in multiple application replicas.
-   Add health and readiness checks.
-   Monitor Gmail API quotas and failures.
-   Provide a safe local development mode with mock integrations.

------------------------------------------------------------------------

## 10. Definition of Done

A phase is complete only when: - Its acceptance criteria are met. -
Relevant automated tests pass. - Lint and type checks pass. - No known
critical security issue remains. - Documentation and implementation
status are updated. - External dependencies and manual setup steps are
clearly listed. - The implementation has been verified rather than
assumed.

------------------------------------------------------------------------

## 11. Future Enhancements

-   Google Calendar integration.
-   Voice-enabled assistant.
-   Meeting preparation and follow-up suggestions.
-   Personal finance tracking.
-   Advanced sender intelligence.
-   Multi-agent collaboration.
-   Mobile application.
-   Advanced productivity analytics.

WhatsApp integration is not in scope unless the project owner explicitly
changes this decision in a future requirement.

------------------------------------------------------------------------

## 12. Final Goal

Deliver a secure, reliable, maintainable personal AI assistant that
understands authorized Gmail communications, identifies important
information, extracts and tracks tasks, remembers useful context, and
proactively helps organize work and personal activities.
