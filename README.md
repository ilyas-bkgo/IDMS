# Intelligent Document Management System

A local document library for a small law firm, built as a PFE project. Users can organize PDFs into dossiers, find passages by meaning or keywords, and ask questions with page citations. FastAPI serves the interface, PostgreSQL 17 with pgvector stores the library and search index, and Ollama runs the models locally.

## Interface

![IDMS tour showing light and dark sign-in, the document library, a dossier, assistant history, and a PDF citation](docs/demo/idms-demo.gif)

[Watch the 40-second IDMS tour (MP4)](docs/demo/idms-demo.mp4)

The tour uses fictional accounts and documents. It shows the redesigned sign-in screen, document search, dossier membership, assistant history, and a citation opening page 2 of the fictional contract. The answer comes from local Ollama. Its waiting time is shortened in the recording. The tour ends with the administration and settings views.

### Interface preferences

The interface opens in French by default. Open **Paramètres** in the sidebar to choose French, English, or Arabic and switch between light and dark mode. Both preferences are saved in the current browser and can also be changed on the sign-in screen. Use the button next to the IDMS logo to switch between full navigation labels and an icon-only sidebar. The browser also remembers that choice.

### Ask AI workspace

Open the **Library assistant** for questions across visible documents. Use **Ask this dossier** or **Ask this document** to narrow the scope. Select a citation to open its page alongside the workspace on desktop or in a preview dialog on smaller screens.

### Dossier workspace

Use the dossier list to find a case by title, reference, or department. The selected dossier shows its PDFs and their page counts. **Interroger l’IA** next to a PDF opens the assistant with that file selected. Users who can manage the dossier can upload PDFs and use the **Membres** tab to manage assignments.

## Run locally

**Windows:** Follow the [Windows installation guide for Ubuntu on WSL 2](docs/windows-install.md). If you want a coding agent to do the setup, point it to the [Windows installation checklist for agents](docs/windows-agent-install.md).

See the [Neovim command runbook](docs/nvim-runbook.md) for daily commands on Fedora and a fresh installation on another machine.

Use the steps below to run FastAPI directly with Uvicorn, or jump to [Run the app in Docker](#run-the-app-in-docker) to run both IDMS services with Compose.

Use Python 3.11 or newer and Docker Compose. From the project root, install the Python dependencies:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
```

For the first setup, copy `.env.example` to `.env` and set `IDMS_DB_PASSWORD` to a nonempty password. The `.env` file is git-ignored, and Docker Compose and Alembic read the same setting. PostgreSQL uses it when initializing the data volume. Keep the same password for an existing volume unless you rotate the database credential separately.

Start PostgreSQL and check readiness:

```bash
docker compose up -d db
docker compose exec -T db pg_isready -h 127.0.0.1 -U idms -d idms
```

**Never expose the database to the network.** Keep the published port bound to `127.0.0.1` as configured in [docker-compose.yml](docker-compose.yml).

If host port 5432 is occupied, set `IDMS_DB_PORT` in `.env` to a free port. Compose and the backend use the same setting. PostgreSQL still listens on port 5432 inside the container.

Once PostgreSQL reports that it is accepting connections, create or update the schema:

```bash
backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
```

For a fresh database, create the first admin before signing in. Run this once and enter your password at the prompts:

```bash
backend/.venv/bin/python backend/manage.py create-admin --email admin@example.com --name "Library Admin"
```

If Ollama isn’t already running locally, start it in a separate terminal with `ollama serve`. Download the default models once, then start FastAPI from the project root:

```bash
ollama pull embeddinggemma:latest
ollama pull qwen3:4b-instruct
ollama list
backend/.venv/bin/python -m uvicorn --app-dir backend main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open the [document library](http://127.0.0.1:8000) and sign in. The [interactive API docs](http://127.0.0.1:8000/docs) are also available. Install Poppler locally to enable inline PDF previews. On Fedora the package is `poppler-utils`, also included in the Docker app image. Run the [fictional demo and acceptance checks](evaluation/README.md#pfe-demo-and-release-checks) after setup.

The API docs serve Swagger assets locally. Links to `/redoc` open the same local documentation at `/docs`.

If you are switching from the Docker app container to the local Uvicorn command above, run `docker compose stop app` to free port 8000 and `docker compose up -d --wait db` to keep PostgreSQL available. Then run the migration command and start Uvicorn from the project root.

### Run the app in Docker

Docker Compose runs two services:

| Service | What it runs |
| --- | --- |
| `app` | FastAPI and the frontend files. FastAPI serves both the website and the API at `127.0.0.1:8000`. The browser runs the frontend JavaScript. |
| `db` | PostgreSQL 17 with pgvector. Database records persist in the `postgres_data` Docker volume. The host port is set by `IDMS_DB_PORT` in `.env`, and the default is 5432. |

Ollama runs separately on the host at `127.0.0.1:11434` by default. Start it for search, Q&A, and document indexing.

With `.env` configured, stop any local Uvicorn process using port 8000. From the project root, build and start the app:

```bash
mkdir -p data
docker compose up -d --build app
docker compose ps
```

Compose starts `db` and waits for it to become healthy before starting `app`. The app applies database migrations on startup. Uploaded PDFs are stored in the host's `data/pdfs/` directory. On Docker Desktop, enable host networking first. If your data directory is owned by a UID or GID other than 1000, set `IDMS_UID` and `IDMS_GID` in `.env` to match. [Docker host networking](https://docs.docker.com/engine/network/drivers/host/)

For a fresh database, create the first admin from a second terminal with `docker compose exec app python backend/manage.py create-admin --email admin@example.com --name "Local Admin"`.

To stop both services and keep your data, run `docker compose stop`. After a reboot, make sure Docker is running, then run `docker compose up -d app` from the project root. Use `docker compose up -d --build app` after changing the code. Once the app starts, open the [document library](http://127.0.0.1:8000/).

### Session cleanup

Login attempts delete expired sessions automatically. To clean them up manually, run `backend/.venv/bin/python backend/manage.py purge-sessions`, or `docker compose exec app python backend/manage.py purge-sessions` for the containerized app.

### OCR language packs

For scanned PDFs on Fedora, install Poppler and Tesseract with the English and French language packs:

```bash
sudo dnf install poppler-utils tesseract tesseract-langpack-eng tesseract-langpack-fra
tesseract --list-langs
```

PDFs with selectable text can be indexed before installing the OCR tools.

For Arabic and mixed Arabic–French scans, install the Arabic language pack as well.

```bash
sudo dnf install tesseract-langpack-ara
tesseract --list-langs
```

Once `ara` appears in the list, add `IDMS_OCR_LANG=ara+fra+eng` to `.env` and restart FastAPI. Upload a fresh scan to try the new setting. PDFs indexed earlier keep their existing passages until they are indexed again.

### Back up the library

Stop FastAPI first so uploads cannot change the database and PDF files while you back them up. Keep PostgreSQL running. From the project root, back up both the index and the original files:

```bash
umask 077
backup_dir=$(mktemp -d "$HOME/idms-backup.XXXXXX")
docker compose exec -T db pg_dump -U idms -d idms -Fc > "$backup_dir/library.dump" &&
  tar -czf "$backup_dir/pdfs.tar.gz" -C "${IDMS_DATA_DIR:-data}" pdfs &&
  docker compose exec -T db pg_restore --list < "$backup_dir/library.dump" &&
  printf 'Backup saved in %s\n' "$backup_dir"
```

Keep the dump and PDF archive together and restrict access to both. The dump contains searchable passages, vectors, account records, password and session hashes, and audit history. The archive contains the originals needed to open citations. `pg_restore --list` checks that the dump's archive catalog can be read. [PostgreSQL 17 backup and restore tools](https://www.postgresql.org/docs/17/app-pgdump.html)

### Rehearse a restore

Restore into a fresh database and file directory while PostgreSQL stays up. These commands use the backup directory created above and a new database name. Stop if database creation fails.

```bash
restore_dir=$(mktemp -d /tmp/idms-restore.XXXXXX)
restore_db="idms_restore_$(date +%s)"
docker compose exec -T db createdb -U idms "$restore_db" &&
  docker compose exec -T db pg_restore -U idms --exit-on-error -d "$restore_db" < "$backup_dir/library.dump" &&
  tar -xzf "$backup_dir/pdfs.tar.gz" -C "$restore_dir" &&
  IDMS_DB_NAME="$restore_db" backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head &&
  IDMS_DB_NAME="$restore_db" IDMS_DATA_DIR="$restore_dir" \
    backend/.venv/bin/python -m uvicorn --app-dir backend main:app --host 127.0.0.1 --port 8001 --no-proxy-headers
```

Sign in on port 8001 and confirm that a document opens, search retrieves a passage, and an answer links to the original page. The rehearsal restores account and session records from the dump, so use a fresh browser context and keep the restored instance on loopback. Use a fictional library when preparing a demo.

## Access control

A role determines what a user can do. A document's confidentiality level determines who can read it.

| Role | What the user can do |
| --- | --- |
| Admin | Read and manage all documents, create and disable accounts, change roles, create departments, and assign users to departments. |
| Manager | Read documents under the rules below. Upload to their own departments and change confidentiality or delete documents they can read in those departments. |
| Employee | List, open, search, and ask about documents they can read. |

| Confidentiality | Who can read it |
| --- | --- |
| `company` | Any signed-in user. |
| `department` | Members of the document's department and admins. |
| `restricted` | Users explicitly named in `restricted_access` and admins. Department membership alone grants no access. |

Uploads default to `restricted`. The upload API accepts `department_id` and `confidentiality` as query parameters. Managers supply a department they belong to. Admins can omit it for company or restricted documents. For a standalone restricted PDF, admins can open **Manage access** to grant or revoke named access. PDFs inside a dossier follow its membership rules. Only admins and members of that dossier can read them. Admins manage any dossier, and managers manage dossiers in their own departments.

During the original access-control migration, existing documents were placed in **Legacy (admin only)** with an empty named-access list.

### Sign in and manage the library

Use the email and password from the admin CLI to sign in at the [document library](http://127.0.0.1:8000). In **Administration**, an admin can register users, create departments, assign memberships, change roles, and disable accounts. Employees sign in with an account their admin created.

Managers and admins can choose a department and confidentiality level when uploading. Use **Manage document** for a PDF you can change or delete. The same session cookie works with the [API docs](http://127.0.0.1:8000/docs) when both pages use the same host and port.

Passwords are stored as Argon2id hashes. The browser keeps a random token in an `HttpOnly`, `SameSite=Lax` cookie, and PostgreSQL keeps only its hash. New sessions expire after 30 minutes of inactivity or 10 hours from sign-in, whichever comes first. IDMS warns five minutes before the first deadline. Continuing after an inactivity warning renews the inactivity timer only. After expiration, the same account can recover an unsent assistant draft by signing in again on the same open tab. Logging out or disabling the account invalidates the session. Five failed attempts within 15 minutes lock the email or IP for 15 minutes. A successful sign-in resets the account’s email counter.

Admins can filter activity by user, action, or date. The activity table shows the time, user, action, and related document or dossier. New search and question events store only audit metadata. The admin activity API returns an empty `detail` field for those actions, including older events. Previously stored excerpts stay in the database until removed separately.

### Filter before rank

PostgreSQL applies `visible_documents(user)` and the indexing status inside the search query before either ranking branch runs. Both cosine and keyword ranks use only ready passages from documents that the user can read.

The same visibility rule covers listings, downloads, short-document Q&A, worksheet counts, and library summaries. The search scope **All visible documents** covers the signed-in user’s ready documents. Requests for inaccessible document IDs return `404`.

PostgreSQL row-level security is future hardening. The current policy is enforced by application queries.

## Architecture diagrams

- [Docker services and storage](docs/architecture/docker.md)
- [Frontend and FastAPI requests](docs/architecture/frontend-backend.md)
- [Backend and PostgreSQL](docs/architecture/backend-postgres.md)

## Read the code in this order

| File | What to trace |
| --- | --- |
| [backend/inspect_pdf.py](backend/inspect_pdf.py) | Start with the original extraction exercise. Find `chunk_page()`, which splits one page into passages of up to 150 words. |
| [backend/documents.py](backend/documents.py) | Watch `extract_passages()` return one-based page numbers and text. An image page with no extracted text goes through `ocr_page()`. |
| [backend/main.py](backend/main.py) | Follow `upload()` from multipart form data to a saved PDF and a PostgreSQL transaction. Then see how `search()` and `ask()` share `retrieve()`. |
| [backend/ollama_client.py](backend/ollama_client.py) | Read the two HTTP payloads. EmbeddingGemma produces vectors. Qwen receives a question and the retrieved text with numbered source IDs. |
| [backend/models.py](backend/models.py) and [backend/storage.py](backend/storage.py) | Read the document and passage models, then follow how `rank_passages()` combines vector and keyword ranks. |
| [frontend/app.js](frontend/app.js) | Starts the frontend modules and restores the browser session. See [PROJECT_GUIDE.md](PROJECT_GUIDE.md) for the module map. |
| [frontend/api.js](frontend/api.js) | Shared `fetch()`, JSON requests, and session error handling. |
| [frontend/i18n.js](frontend/i18n.js) | French and Arabic translations, the language selector, and right-to-left support. |

### Indexing an upload

```text
Upload PDF → save original and mark processing → return to the browser
Background task → extract text or run OCR → split and embed passages → mark ready
```

A passage stays within one PDF page so the app can cite that page directly. The page number is its position in the PDF viewer, starting at 1. Word-based splitting is easy to inspect, but it can cut sentences in half and collapse table formatting. Each passage stores the document ID, page number, text, and vector. The database also records which embedding model produced the vectors.

The original PDFs live in `data/pdfs/` under generated IDs. The library and dossier views refresh while indexing is in progress. The OCR subprocesses share a two-minute deadline per PDF. If an Arabic PDF already has an unreadable text layer, a user with document management access can choose **Re-index with Arabic OCR** from the document actions. This replaces the indexed text using Arabic OCR and keeps the PDF and its page numbers. If indexing fails, the app keeps the original and shows the error. Search and Q&A use ready documents only.

### Searching and asking

```text
Question → filter to permitted, ready passages → cosine and keyword rankings
         → combine ranks → up to 8 search results or up to 5 passages for Qwen
```

Search combines pgvector cosine distance and PostgreSQL full-text search using Reciprocal Rank Fusion. Keyword search uses French stemming with the `simple` fallback. The displayed similarity score remains cosine similarity (`1 - distance`), rounded to four decimal places.

Q&A uses the search results as evidence when searching across the library or when a selected document exceeds the evidence budget. Qwen returns a passage ID and a quotation for each citation. The backend checks that the quotation occurs in the cited passage, and the UI shows that excerpt beside the original page. Answers to Arabic questions grounded in Arabic text use the verified quotations directly. Check that each excerpt addresses the question when evaluating the system.

For “How many questions are in this PDF?”, select one worksheet in the search dropdown. [question_count.py](backend/question_count.py) scans every page's selectable text for explicit question labels and numbered exercise lines containing a question mark. It cites the pages where those lines appear. The SQL worksheet has 7 labeled questions and 5 other numbered question prompts. A line with multiple questions counts as one prompt. This rule applies to worksheets with recognizable question labels and selectable text.

For other questions about a selected short PDF, Qwen receives all indexed passages in page order. This supports questions that need evidence from several sections and works with previously indexed scanned pages as well. The app uses an 8,000-byte evidence budget (including a per-passage allowance) as an estimate for the model's context window. Reading a full PDF takes longer on CPU because the model must process more text. Longer documents and library-wide questions use the hybrid ranking and send up to five passages within a 6,000-byte evidence budget. Page-count and confidentiality questions for a selected PDF use PostgreSQL metadata and can answer in English, French, or Arabic.

An inventory question such as “How many documents are in the system, what are they about, and how many questions do they have?” uses PostgreSQL for the number of indexed documents and evaluates each PDF individually. Recognizable worksheet headings supply a cited outline, and explicit numbering supplies a count. The Merise worksheet has 16 numbered tasks across four exercises. The SQL worksheet has 12 numbered question prompts. For PDFs without recognizable headings, a short indexed PDF can get a model-generated summary. Unsupported counts are reported as unavailable.

## PFE report material

- [Problématique and objectives (French)](docs/pfe/problematique.md)
- [UML diagrams (French)](docs/pfe/uml.md)
- [Backup and restore rehearsal (French)](docs/pfe/sauvegarde-restauration.md)
- [Local verification results (French)](docs/pfe/verification-locale.md)
- [Live bilingual demo with public Moroccan legal PDFs (French)](docs/pfe/demo-droit-marocain.md)

## Reproduce the PFE demo

Use the [PFE evaluation baseline](evaluation/README.md) to rerun the same queries, compare source pages and answer checks, and record response times. The runner uses a temporary library so it can measure a repeatable corpus independently of your normal uploads.

1. Sign in as an admin and upload `TP_SQL_Jointures_Transactions.pdf` and `ex_analyse_mersie.pdf` from Downloads. Wait for indexing to finish, then check the page and passage counts.
2. Search all documents for “Quel est le nom de la coopérative féminine qui produit de l’huile d’argan ?” Check whether page 1 of `ex_analyse_mersie.pdf` appears in the top three.
3. Ask the same question and verify that the answer names Tifawin and cites the original page. Click the citation.
4. Ask what tool is used in the SQL exercise and check the cited page in the SQL PDF.
5. Ask “Quelle est la masse de Neptune ?” to test how Q&A handles a question outside this collection.
6. Restart the API and repeat a search. For the OCR demo, upload an image-only PDF and check that the library shows the OCR page count and the text can be found.

For the report, record the expected source page, whether it appeared in the top three, and whether the cited passage supported the answer. For scans, compare a few extracted lines with the original image before interpreting retrieval results.

### Recorded demo results

| Check | Observed result |
| --- | --- |
| Upload both original PDFs | SQL exercise yielded 9 passages and Merise yielded 11. Each has 3 pages. |
| Search for the argan cooperative | Merise page 1 ranked first. Qwen answered “Tifawin” and cited page 1. |
| Search for the SQL exercise tool | SQL page 1 ranked first. Qwen answered “SQL Server Management Studio (SSMS)” and cited page 1. |
| Ask about Neptune | Qwen returned no supporting passages and the API returned no answer. |
| Read the library after restarting the app | Both indexed PDFs were still available. |
| Rasterize Merise page 1 and extract it with OCR | Tesseract recovered 5 passages, including the cooperative’s name. The original PDF was used as the text reference. |

The original extraction exercise also runs independently:

```bash
backend/.venv/bin/python backend/inspect_pdf.py "/path/to/document.pdf"
```

## Configuration and scope

| Variable | Default |
| --- | --- |
| `IDMS_DB_PASSWORD` | Required in `.env` or the shell |
| `IDMS_DB_NAME` | `idms` |
| `IDMS_DB_PORT` | `5432` |
| `IDMS_DATA_DIR` | `data/` in the project root |
| `IDMS_OLLAMA_URL` | `http://127.0.0.1:11434` |
| `IDMS_EMBED_MODEL` | `embeddinggemma:latest` |
| `IDMS_CHAT_MODEL` | `qwen3:4b-instruct` |
| `IDMS_OCR_LANG` | `eng+fra` |

Use this version with a small library on localhost. Uploads are capped at 20 MB and 100 pages per PDF. The OCR fallback runs on pages with images and no extracted text. Pages with some embedded text and additional scanned content can therefore produce partial extraction. Results depend on scan quality and document layout. After changing the embedding model, re-upload documents so their passages use the same model as the query. Ollama may pause while switching between embedding and chat models on a machine configured to load one model at a time.

## Known limits

IDMS is designed for direct local access. The IP lockout uses the direct client address. If you put a reverse proxy in front of the app, requests from all users share the proxy’s IP for throttling.

## Legacy SQLite import

This optional tool is for libraries from the original SQLite version. Fresh installs and regular upgrades use PostgreSQL directly.

With FastAPI stopped and the PostgreSQL schema migrated, run this once against an empty PostgreSQL library:

```bash
backend/.venv/bin/python backend/import_sqlite.py
```

The script reads `data/library.sqlite3` by default. Pass `--sqlite /path/to/library.sqlite3` for a different source file. Keep the original PDFs in `data/pdfs/` or the `pdfs/` directory under your configured `IDMS_DATA_DIR`. The importer preserves document IDs, page references, passage order, and embeddings. It leaves the SQLite file intact and refuses to write into a library that already has documents.

## References

- [pypdf text extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)
- [Tesseract command-line usage](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)
- [FastAPI file uploads](https://fastapi.tiangolo.com/tutorial/request-files/)
- [Ollama embedding API](https://docs.ollama.com/api/embed) and [Ollama chat API](https://docs.ollama.com/api/chat)
