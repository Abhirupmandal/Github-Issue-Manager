# Skill evidence: IssueAgent

Use this note to check each resume skill against the code. Do not claim a
skill marked "Cannot support".

## Proven by this project

| Skill | Proof |
|---|---|
| LLMs | `backend/routes/api.py:589` `analyze_issue`, `backend/routes/api.py:880` `chat_command`, `backend/services/pr_service.py:103` call Gemini with `client.models.generate_content` |
| Embeddings | `backend/services/vector_service.py:44` `get_embedding` uses `models/gemini-embedding-001`. Vectors are 768-dimension and ranked by NumPy cosine similarity in `find_similar_issues` |
| Python | `backend/` Flask app, `eval/run_eval.py`, `alembic` migrations. Proof command: `python -m pytest backend/tests -q` (64 passed) |
| Git | `git log --oneline` shows the commit history. `.github/workflows/ci.yml` runs on every push and pull request |
| Prompt Engineering | `backend/services/issue_analysis.py:8` fixed prompt with a JSON-only answer. Chat prompt at `backend/routes/api.py:920` with three agent personalities and an action schema. `eval/run_eval.py` scores that same prompt |
| Orchestration (hand-written) | `backend/routes/api.py:880` `chat_command`: read issues, build a prompt with issue context, parse JSON, run label/comment/close actions, write the audit log |
| SDLC | `.github/workflows/ci.yml`: lint, `bandit`, `pip-audit`, OpenAPI check, tests, `alembic check`, Docker build, frontend build. Schema changes go through `backend/migrations/versions/` |

## Partly proven

| Skill | Proof | Limit |
|---|---|---|
| Machine Learning | Embedding similarity search in `backend/services/vector_service.py`; precision/recall in `eval/metrics.py` | No model is trained and no classifier is fitted. Say "LLM integration and embedding similarity", not "model training" |
| Agile | No proof | No sprints, boards or ceremonies in the repo. Only the certification is behind this skill |

## Cannot support with this project

Do not claim these on the strength of IssueAgent.

| Skill | Why not |
|---|---|
| LangChain | Not in `backend/requirements.txt`. No import in the code |
| LangGraph | Same as above |
| Scikit-learn | No import. `eval/metrics.py` computes precision and recall by hand |
| Transformers | No local model is loaded |
| Hugging Face | No package and no model download |
| OpenAI API | The app uses the Google Gemini API (`google-genai`), not OpenAI |

## Safe resume lines

- Built a Flask service that uses Gemini for issue triage and chat commands, with a human approval step.
- Added embedding-based similar-issue search with local cosine similarity in SQLite.
- Wrote an evaluation harness with 50 hand-labeled issues and measured 0.96 micro precision and recall.
- Set up CI that blocks a merge on lint, security scan, test, OpenAPI or migration failure.

Keep this file out of a public portfolio repo if you do not want it seen.
