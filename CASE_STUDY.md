# IssueAgent: System Design Notes

## Problem

Open-source maintainers and engineering teams spend a large part of each week on issue triage. Reading, labeling, prioritizing, and assigning issues is repetitive work. It delays the work that matters: writing and reviewing code.

## Solution

IssueAgent is a maintainer workspace for GitHub issue triage and repository security findings. It connects GitHub repositories to Gemini Flash Lite and keeps a human in control of every change.

The system covers four jobs:

- Summarize an issue and suggest a label, priority, and next action.
- Hold suggestions in a review queue until a person approves them.
- Show open security findings from GitHub with links to the source evidence.
- Record every action in an audit log, with an undo path for closed issues.

## Architecture

```mermaid
graph TD
    User((User)) -->|OAuth login| React[React frontend]
    React -->|Cookie session| Flask[Flask backend]
    Flask -->|Issue context| Gemini[Gemini Flash Lite]
    Gemini -->|Label, priority, rationale| Flask
    Flask -->|Approved action| GitHubAPI[GitHub REST API]
    Flask -->|Persist| SQLite[(SQLite database)]
    GitHubAPI -->|Live data| React
```

- **Frontend**: React 18, Vite, Framer Motion, Tailwind CSS.
- **Backend**: Flask, SQLAlchemy, GitHub OAuth, Flask-SocketIO.
- **AI**: Gemini Flash Lite for analysis and chat. `gemini-embedding-001` for similar-issue search.
- **Storage**: SQLite. Embeddings sit in a local file and are ranked with NumPy cosine similarity.

## Design decisions

**Human review before action.** The model returns a label and a rationale. The backend does not apply the label until a person approves it. Each approval is written to the audit log with the reviewer and the reason.

**Strict JSON from the model.** Every AI response is parsed against a fixed schema. A response that fails the schema returns an error. The backend never executes free text.

**No secrets in the browser.** GitHub tokens stay on the server, encrypted with a Fernet key. The browser holds only an application session cookie, which is `HttpOnly`, `SameSite=Strict`, and `Secure` in production. Writes also require a CSRF token.

**Security findings are read-only.** The Security Center shows Dependabot, code scanning, and secret scanning alerts. It never dismisses an alert. It hides secret values and links to GitHub as the source of truth.

**Separate caches per user.** Analyses and monitored repositories are scoped to one user. Two users can watch the same repository without seeing each other's state.

## Limits

- Only SQLite is tested. `DATABASE_URL` accepts other SQLAlchemy URLs, but nothing else is covered.
- Analysis covers the first 30 open issues returned by the GitHub API.
- Label suggestions are estimates. They are not a measured accuracy result.
- The triage queue reads up to 20 monitored repositories per refresh.
- GitHub alert visibility depends on repository settings and account permissions.

## Operations

- Set `FLASK_ENV=production` so cookies are HTTPS-only and security headers are on.
- Set `TOKEN_ENCRYPTION_KEY` and `SECRET_KEY` from the environment. The app refuses to start in production without them.
- Run `alembic upgrade head` from the repository root after an upgrade that adds a migration.
- Set `ALLOWED_ORIGINS` to the frontend origin. The backend rejects other origins.
