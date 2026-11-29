# IDMS: project brief for the coding agent

## What this is
A local, on-premises document management system with AI search and
cited Q&A, built for a SMALL LAW FIRM (cabinet d'avocats) in Morocco.
Documents are confidential client files protected by professional
secrecy, so everything runs locally: no cloud APIs, no external calls.

Stack: FastAPI, PostgreSQL + pgvector, SQLAlchemy 2.0, Alembic,
Ollama (EmbeddingGemma for embeddings, Qwen3 4B for answers), plain
HTML/CSS/JS frontend. Documents are mostly French, some Arabic.

## Users and roles
- admin: managing partner. Manages users and departments, sees everything.
- manager: lead lawyer of a practice area. Uploads and manages documents
  in their departments.
- employee: associate lawyer, secretary, accountant. Read-only.

## Departments (practice areas)
Litigation, Corporate, Real estate and Family, Administration and
Accounting. Documents belong to one department.

## Confidentiality levels
- company: whole firm
- department: members of that department
- restricted: only named users (used for individual dossiers) and admins
Default for new uploads is "restricted".

## Non-negotiable rules
1. Filter before rank: permissions are applied in the same SQL query
   that ranks passages. Never retrieve first and hide results after.
2. All access rules live in backend/permissions.py. Every path that
   touches a document (list, search, ask, PDF, delete, counts,
   overview) must use visible_documents(user).
3. A document the user cannot see returns 404, never 403.
4. Never send document text to anything outside this machine.
5. Never use real client documents. Demo data is fake and in French.
6. Secrets stay in .env, which is git-ignored.

## Where we are
- Phase 0 (done): PostgreSQL + pgvector migration.
- Phase 1 (done): users, departments, roles, sessions, permission-aware
  retrieval, and tests.
- Known weakness: library-wide question "What tool should students open
  to do the SQL exercise?" fails because the right passage ranks 4th.
  This is a retrieval-quality issue for later; do not fix it unasked.

## Planned (not built yet)
- Phase 2: dossiers (cases). Documents belong to a dossier assigned to
  named lawyers, with "ethical walls" (a lawyer excluded from a dossier
  because of a conflict of interest, even inside their department).
- Phase 3: local AI features: extraction of parties, dates, courts and
  deadlines as structured fields, with page references; dossier summary;
  conflict-of-interest check across all dossiers. The model finds,
  extracts and cites. It never gives legal advice.
- Phase 4: retrieval quality (EmbeddingGemma prompts, chunk overlap,
  hybrid search), with a benchmark and recall@3 / MRR.
- Also later: audit log, background indexing, Docker deployment, UI polish.

## How to work with me
I am a student learning from this project.
- Work in small steps and make one commit per step.
- After each step, stop and explain simply what changed and why.
- Do not change anything outside the stated scope.
- Keep tests and the evaluation passing. Add tests for every rule.
