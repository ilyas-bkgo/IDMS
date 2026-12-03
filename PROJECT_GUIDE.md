# IDMS project guide

IDMS is an on-premises document library for a small Moroccan law firm. It uses plain JavaScript in the browser, FastAPI in Python, PostgreSQL with pgvector, and a local Ollama instance. The interface supports French, English, and Arabic.

## Start here

1. Read [README.md](README.md) for setup and the main user workflows.
2. Read [backend/BACKEND_GUIDE.md](backend/BACKEND_GUIDE.md) before modifying backend code. It describes roles, document visibility, and confidential data handling.
3. Read [evaluation/README.md](evaluation/README.md) for test setup and the fictional demo. Use fictional documents and accounts when testing.
4. Check the working tree before editing and preserve changes already present.

## Follow a browser request

[backend/main.py](backend/main.py) serves [frontend/index.html](frontend/index.html) at `/` and serves frontend assets from `/static`. The HTML loads [frontend/app.js](frontend/app.js) as a browser module. That entry point registers feature controls and calls `GET /api/me` to restore a session. There is no frontend build step.

Each feature module documents its API calls with their HTTP method, URL, and Python handler.

| Frontend module | Responsibility |
| --- | --- |
| [api.js](frontend/api.js) | Shared fetch and JSON helpers, HTTP errors, and expired-session handling |
| [auth.js](frontend/auth.js) | Login, logout, account display, and workspace reset |
| [account.js](frontend/account.js) | Password changes and active sessions |
| [library.js](frontend/library.js) | Document list, filters, uploads, indexing, and document actions |
| [pdf-preview.js](frontend/pdf-preview.js) | Original PDF links, page images, and preview controls |
| [assistant.js](frontend/assistant.js) | Search, Q&A, sources, and document or dossier scope |
| [dossiers.js](frontend/dossiers.js) | Case list, details, documents, status, and membership |
| [admin.js](frontend/admin.js) | Users, departments, restricted document access, and audit activity |
| [workspace.js](frontend/workspace.js) | Navigation and workspace views |
| [appearance.js](frontend/appearance.js) and [i18n.js](frontend/i18n.js) | Theme, language, translation, and right-to-left layout |
| [ui.js](frontend/ui.js) and [state.js](frontend/state.js) | Shared UI helpers and state used across features |

To trace an action, find its control in `index.html`, locate the event handler in its feature module, and follow the method and URL in the API comment to the Python route decorator. FastAPI registers account routes from [auth.py](backend/auth.py), admin routes from [admin.py](backend/admin.py), and dossier routes from [dossiers.py](backend/dossiers.py). Document, search, and question endpoints live in [main.py](backend/main.py).

The `security_headers` HTTP middleware in `main.py` adds headers to responses. Route dependencies in `auth.py` and `admin.py` enforce session and role requirements. Document visibility is enforced in backend queries using [permissions.py](backend/permissions.py).

## Find backend logic

- [storage.py](backend/storage.py) owns database queries and coordinates document storage. [models.py](backend/models.py) defines the database models. Schema changes live in [backend/migrations/versions](backend/migrations/versions).
- [documents.py](backend/documents.py) handles PDF text extraction, OCR, and page previews. [ollama_client.py](backend/ollama_client.py) talks to the local models. Trace the route in `main.py` before changing indexing, retrieval, or question behavior.
- [docker-compose.yml](docker-compose.yml) defines the local app and PostgreSQL services. For setup, use the database settings and migration commands in the README. The tests create isolated databases.

## Make and verify changes

- Keep each browser feature in its own module, and keep API comments aligned with their Python routes. Register new DOM event handlers before session restoration.
- Keep requests same-origin so the browser can send the IDMS session cookie. Preserve the local-only deployment and avoid external services or assets.
- Keep role and document access checks on the backend. Protect real client documents and keep secrets out of source control.
- For frontend edits, run `node --check` on changed scripts if Node is available. Run the frontend markup tests with `backend/.venv/bin/python -m pytest -q evaluation/test_frontend_markup.py` after installing the test dependencies.
- For browser behavior changes, start the app using the README and exercise the affected workflows with fictional data. Use the relevant tests in `evaluation/` for backend changes.
