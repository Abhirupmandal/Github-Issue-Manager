# IssueAgent - AI-Powered GitHub Issue Manager

IssueAgent is a maintainer workspace for GitHub issue triage and repository security findings. It uses Gemini Flash Lite (the `gemini-flash-lite-latest` model alias) for issue analysis and chat-driven commands, and presents GitHub security alerts with source evidence and human-controlled workflows.

## Features

- **AI Analysis**: Automatic summarization, priority detection and label suggestions with Gemini Flash Lite.
- **Human-reviewed triage inbox**: Analyze open issues, review label suggestions with rationale and confidence, then approve labels individually or in batches. Approved labels are logged; skipped items stay in the current browser.
- **Security Center and cases**: Review GitHub Dependabot, code-scanning, and secret-scanning alerts across monitored repositories. Promote a verified open finding to an investigation case and track its status. Results link to GitHub evidence and never expose secret values.
- **Security case to issue/PR linking**: Get explainable, same-repository suggestions based on matching terms in open GitHub issues and pull requests. Review the matching terms, then explicitly confirm the link; IssueAgent verifies the item is still open on GitHub and records the decision. Suggestions are heuristic and may miss relevant work or include false matches.
- **Natural Language Commands**: Bulk manage issues by simply typing "Close all stale issues".
- **Agent Modes**: Toggle between Manual (Human-in-the-loop) and Auto (Autonomous) modes.
- **Audit Trail**: Every action is logged, with a best-effort undo for closed issues.
- **Real-time Sync**: Bi-directional integration with the GitHub REST API.
- **Duplicate Detection**: Embedding-based similar-issue search scoped to a repository.
- **Analytics Dashboard**: Repository health, activity heatmap and org-level insights.

## Triage Inbox

The triage inbox works across the first 30 open issues returned by the API. Analyze one issue or the current queue, inspect its AI summary, rationale, priority and confidence estimate, then apply the suggested GitHub label only after review. Batch approval reports how many changes succeeded and failed. Applied and skipped decisions are stored per GitHub username in that browser; edits to an issue title or body return it to review. Decisions are not synced across devices.

AI suggestions are estimates. Review the issue and proposed label before applying a change.

## Label accuracy

`eval/issues.jsonl` holds 50 hand-labeled issues. Each issue has one label from a fixed set: `bug`, `enhancement`, `documentation`, `question`, and `security`. The script `eval/run_eval.py` sends the same prompt that the app uses and compares the returned label with the hand label.

<!-- EVAL:START -->
Measured on 2026-12-11 with `gemini-3.5-flash-lite` on 50 hand-labeled issues.

| Label | Support | Precision | Recall |
|---|---|---|---|
| bug | 16 | 1.00 | 1.00 |
| enhancement | 13 | 1.00 | 1.00 |
| documentation | 9 | 0.90 | 1.00 |
| question | 8 | 1.00 | 0.75 |
| security | 4 | 0.80 | 1.00 |
| **Micro average** | 50 | 0.96 | 0.96 |
| **Macro average** | | 0.94 | 0.95 |

Accuracy: 0.96.
<!-- EVAL:END -->

Run this from the repository root:

```bash
export GEMINI_API_KEY=...
python eval/run_eval.py --update-readme
```

The result depends on the model version. Run the script again after you change the prompt or the model. A single label per issue makes micro precision and recall equal to accuracy. Read the per-label rows and the macro average for the useful picture.

## Security Center

The Security Center reads open Dependabot, code-scanning, and secret-scanning alerts from up to 20 monitored repositories per source refresh and shows up to 100 alerts per repository. It displays GitHub-provided severity, advisory identifiers, affected package/version information, code locations, and patch guidance when available. Secret scanning results intentionally exclude the secret value. Alert details link back to GitHub as the source of truth. IssueAgent reports when results are permission-limited or paginated; it does not dismiss alerts or apply fixes.

An open finding can be promoted to a persistent security case after the backend verifies it is still open in GitHub. Cases are scoped to the signed-in user and can be marked new, investigating, accepted, or resolved. Status changes are recorded in the Activity Log; resolving a case is an analyst decision and does not dismiss the GitHub alert.

For each case, IssueAgent can inspect up to 100 recently updated open issues and pull requests in the same monitored repository and suggest possible links from title-term overlap. Matching terms are shown as evidence, but suggestions are not proof. A human must confirm a link, and the backend rechecks the selected item with GitHub before saving it. If you already have a database from an earlier version, run `alembic upgrade head` from the repository root to add the optional linked-work-item fields before using this feature.

GitHub alert visibility depends on repository configuration and account access. The OAuth authorization requests `security_events`; if GitHub reports that access is missing, reconnect the account after updating the OAuth app authorization. Repositories where alerts are unavailable are reported individually rather than presented as clean.

GitHub sign-in validates OAuth state and returns an IssueAgent session in the URL fragment; the GitHub access token is not returned to the frontend as the application bearer token. Application session tokens are stored hashed on the backend, expire after 30 days, and are revoked when signing out. After upgrading an existing installation, sign in with GitHub again to receive a new application session and the requested security-alert scope.

See [SECURITY_ROADMAP.md](SECURITY_ROADMAP.md) for the planned security operations and enterprise SSO direction. Planned capabilities are marked separately from implemented features.

## Architecture

The application follows a full-stack architecture:

- **Frontend**: React 18, Vite, Framer Motion, Tailwind CSS.
- **Backend**: Python Flask, SQLAlchemy, GitHub OAuth, Flask-SocketIO.
- **AI**: Gemini Flash Lite (`gemini-flash-lite-latest`) for analysis and chat, plus `gemini-embedding-001` for similar-issue embeddings.
- **Database**: SQLite through SQLAlchemy. `DATABASE_URL` can point at another SQLAlchemy database, but only SQLite is tested.
- **Vector search**: 768-dimension embeddings stored as BLOBs in a local SQLite file and ranked by NumPy cosine similarity. No external vector database is used.

## Setup Instructions

### Prerequisites
- Python 3.10+
- Node.js 18+
- GitHub OAuth App (for Client ID/Secret)
- Gemini API Key

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/Abhirupmandal/Github-Issue-Manager.git
cd Github-Issue-Manager

npm install

cd backend
pip install -r requirements.txt
```

### Environment Variables

Copy `.env.example` to `.env` and fill in the values. Key backend variables:

- `SECRET_KEY`: A long random string for sessions.
- `TOKEN_ENCRYPTION_KEY`: Key that encrypts GitHub tokens before they are stored, so a copied database file holds no usable credentials. Generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Keep it secret and do not change it: stored tokens cannot be read without it, and users must sign in with GitHub again. GitHub sign-in and new sign-ups fail while it is unset.
- `GEMINI_API_KEY`: Google AI API key.
- `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`: GitHub OAuth app credentials.
- `FRONTEND_URL`: Frontend origin used for CORS. Defaults to `http://localhost:5173`.
- `ALLOWED_ORIGINS`: Comma-separated CORS origins. Defaults to `FRONTEND_URL`. CORS no longer allows all origins by default.
- `FLASK_DEBUG`: Set to `1`/`true` to enable debug mode. Defaults to off.
- `FLASK_HOST`: Bind host. Defaults to `127.0.0.1`.
- `FLASK_PORT`: Bind port. Defaults to `5000`.
- `TRUST_PROXY`: Set to `1`/`true` when one reverse proxy sits in front of the backend. The login limit then uses the client address from `X-Forwarded-For` instead of the proxy address. Leave it off when clients reach the backend directly, or a client can fake its address.
- `FLASK_ENV`: Set to `production` to enable secure (HTTPS-only) cookies. If it is unset or not `production`, the `ia_token` cookie is **not** Secure and can travel over HTTP. Use a non-production value only for local development, and always set `FLASK_ENV=production` on a deployed server.

### 2. Prepare the Database
Run this from the repository root. It creates the schema, or upgrades one from an earlier version:
```bash
alembic upgrade head
```

Run it again after you pull a release that adds a migration. `DATABASE_URL` is read from the environment, so the command uses the same database as the app.

### 3. Run the Application
From `backend/`:
```bash
python app.py
```

From the repository root:
```bash
npm run dev
```

### 4. Run the Tests
From the repository root (so that `backend` is importable):
```bash
python -m pytest backend/tests
```

## License

MIT License - Copyright (c) 2025 Abhirup Mandal
