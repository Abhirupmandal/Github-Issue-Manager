# IssueAgent - AI-Powered GitHub Issue Manager

IssueAgent is a full-stack AI agent that triages, analyzes and manages GitHub issues. It calls Gemini Flash Lite (the `gemini-flash-lite-latest` model alias) for issue analysis and chat-driven commands, and gives you a real-time view of your repositories with an undoable audit trail.

## Features

- **AI Analysis**: Automatic summarization, priority detection and label suggestions with Gemini Flash Lite.
- **Natural Language Commands**: Bulk manage issues by simply typing "Close all stale issues".
- **Agent Modes**: Toggle between Manual (Human-in-the-loop) and Auto (Autonomous) modes.
- **Audit Trail**: Every action is logged, with a best-effort undo for closed issues.
- **Real-time Sync**: Bi-directional integration with the GitHub REST API.
- **Duplicate Detection**: Embedding-based similar-issue search scoped to a repository.
- **Analytics Dashboard**: Repository health, activity heatmap and org-level insights.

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

### 2. Run the Application
From `backend/`:
```bash
python app.py
```

From the repository root:
```bash
npm run dev
```

### 3. Run the Tests
From the repository root (so that `backend` is importable):
```bash
python -m pytest backend/tests
```

## License

MIT License - Copyright (c) 2025 Abhirup Mandal
