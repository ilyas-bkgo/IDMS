# PFE demo and release checks

## Personal work questions

In **Interroger l’IA**, select **Tous les documents accessibles** and try these with a demo account that has one open dossier, assigned today, with one accessible PDF.

| Question | Expected result |
| --- | --- |
| did i have anything affected today for me to work on | One dossier assigned today, with its reference and title |
| combien de dosiers jai à traiter ? | One assigned dossier |
| شنو تعيّن ليا اليوم؟ | One dossier assigned today, answered in Arabic |
| شحال من دوصي عندي؟ | One assigned dossier, answered in Arabic |
| كم عدد الوثائق التي علي العمل عليها؟ | One accessible document in open assigned dossiers, with an explanation about document tasks |

With Ollama and PostgreSQL running, run the same examples through the authenticated API using fictional data in an isolated test database.

```bash
IDMS_TEST_LIVE_OLLAMA=1 backend/.venv/bin/python -m pytest -q evaluation/test_dossier_answers.py -k flexible
```

For greetings and work briefs, try « salut, cava », « Faites-moi un point sur mes affectations du week-end » or « Give me a quick summary of my work today ». Briefs report current assignments and accessible uploads for the requested period. The weekend brief shows its date range.

```bash
IDMS_TEST_LIVE_OLLAMA=1 backend/.venv/bin/python -m pytest -q evaluation/test_dossier_answers.py -k greetings_and_period
```

See the [local PFE verification report](../docs/pfe/verification-locale.md) for the latest recorded check of the Docker setup, backup and restore, and model evaluation.

The report also includes a [15-question legal page retrieval benchmark](../docs/pfe/verification-locale.md#recherche-sur-un-extrait-numérisé-de-la-constitution-marocaine) with the public Arabic PDF, reproduction commands, and all observed page ranks.

After the [local setup](../README.md), generate a fictional two-page contract:

```bash
backend/.venv/bin/python evaluation/make_demo_pdf.py /tmp/IDMS-demo-contract.pdf
```

1. Sign in as an admin and create a demo department if needed. Create a dossier such as **QA-ATLAS** and upload the demo PDF to it. Wait until the document is **Ready**.
2. From the document’s assistant, ask **Quel est le délai de préavis obligatoire pour résilier le contrat ?** and **ما مدة الإشعار المسبق اللازمة لإنهاء العقد؟**. Expect **37 calendar days** in the question’s language, with page 2 cited. Open the citation and compare it with Article 6.
3. Ask **Quel montant de pénalité est prévu en cas de retard de paiement ?**. The PDF contains no penalty amount, so expect no answer and no citations.
4. Sign in separately as a demo employee who hasn’t been assigned to the dossier. It should be absent from the list, and the PDF URL copied from the admin session should return 404. Assign the employee to the dossier, reload, and verify that the PDF opens.
5. Run the regression suite before recording the demo. This suite uses isolated PostgreSQL databases and mocked Ollama responses for integration tests.

```bash
backend/.venv/bin/python -m pip install -r evaluation/requirements-test.txt
backend/.venv/bin/python -m pytest -q
```

## Worksheet evaluation baseline

Run the evaluation with your two original PDFs and, optionally, a one-page scan of the first Merise page. With the local PostgreSQL service running and `IDMS_DB_PASSWORD` set, the runner creates and migrates a uniquely named test database and uses a temporary PDF directory. It creates a temporary admin, signs in through `POST /api/login`, and uses that session cookie for uploads, search, and Q&A. The HTTP client runs the app in-process, so Uvicorn can stay stopped. The runner drops the test database on completion or error and leaves your regular library intact.

```bash
backend/.venv/bin/python -m pip install -r evaluation/requirements-test.txt
backend/.venv/bin/python evaluation/run.py --quick
backend/.venv/bin/python evaluation/run.py
backend/.venv/bin/python evaluation/run.py --quick --scan /path/to/merise-scan.pdf
PYTHONPATH=backend backend/.venv/bin/python -m unittest discover -s evaluation
```

Keep Ollama running. The quick run embeds text and executes the deterministic worksheet count. The full run also calls Qwen and may take several minutes on CPU. To make the optional scan, rasterize Merise page 1 with `pdftoppm -f 1 -l 1 -r 200 -png -singlefile ~/Downloads/ex_analyse_mersie.pdf /tmp/merise-page-1` and export the resulting PNG as a one-page PDF. Confirm that the scanned PDF starts with no selectable text and that Tesseract is available.

| Case | Expected result | What to inspect |
|---|---|---|
| Semantic search | Merise page 1 in the top three for a paraphrased English query | The passage identifies Tifawin and its argan oil production. |
| Worksheet count | 12 numbered prompts on SQL pages 2–3 | Count 7 explicit Q labels plus 5 numbered exercise lines with a question mark. Count one prompt per numbered entry. |
| Library overview | Two indexed PDFs, SQL with 12 numbered prompts and Merise with 16 numbered tasks | Check both topic outlines and the citations for each count. This case was added after the recorded baseline. |
| OCR search | The image-only Merise page is flagged as OCR and appears in search | The OCR passage preserves “Tifawin” and the argan oil context. |
| Direct lookup | SSMS, SQL page 1 | The source identifies the tool used in the exercise. |
| Cross-page Q&A | LEFT JOIN and ROLLBACK, SQL pages 2–3 | The cited text explains both facts. |
| Summary and count | SQL joins and transactions, plus 12 numbered prompts and citations to pages 2–3 | Check the summary and the number independently. |
| Unsupported question | No answer and no citations for the mass of Neptune | The app abstains even when it retrieves weak matches. |

The runner emits JSON lines with timing, answer text, and source passages. A nonzero exit means a check failed or the app could not complete a case. The answer checks use keywords and a count pattern, so review the cited passages manually before marking an answer as supported. Save the exact query, expected pages, observed pages, answer verdict, and elapsed time when you compare future versions.

The full run checks for SSMS in `direct_lookup`. In the recorded baseline, the first passage mentioning SSMS ranked fourth and only three passages reached Qwen. Hybrid search now combines cosine and keyword ranks and returns up to eight passages in search. The hybrid Q&A path sends up to five of those passages within a 6,000-byte evidence budget.

### Access-control tests

From the project root with PostgreSQL running:

```bash
backend/.venv/bin/python -m pip install -r evaluation/requirements-test.txt
backend/.venv/bin/python -m pytest -q
```

The access-control tests sign in through the API and use a fresh PostgreSQL database per test. Fixed embeddings make the search order predictable, and a fake Ollama response records which passages reach Q&A. Ollama can stay stopped.

## Observed before the evaluation

The combined summary-and-count question in the browser returned a relevant summary but gave **15** numbered questions. The worksheet's counting convention gives **12**. Record this as a count failure even if the summary passes. The standalone counting question returned **12** with links to pages 2 and 3.

This case gives us a concrete comparison for the next Q&A change. Preserve the same prompt and count convention when checking whether a new approach improves the answer.

## Recorded run

The run on November 28, 2026 used the two PDFs and an image-only copy of Merise page 1. Ollama ran EmbeddingGemma and Qwen3 4B Instruct locally. Times below measure each query after indexing.

| Case | Result | Seconds | Observation |
|---|---|---:|---|
| Semantic search | Pass | 0.04 | Retrieved Merise page 1 with “Tifawin” and “argan”. |
| Worksheet count | Pass | 0.02 | Returned 12 and cited SQL pages 2 and 3. |
| OCR search | Pass | 0.04 | OCR indexed 5 passages. A retrieved passage contained both expected terms. |
| Direct lookup | Fail | 45.73 | The library-wide English question about the SQL tool returned no answer. |
| Cross-page Q&A | Pass | 84.35 | Returned LEFT JOIN and ROLLBACK with SQL pages 2 and 3. |
| Summary and count | Fail | 115.58 | The summary addressed joins and transactions and cited both expected pages. The model gave 5 as the count. |
| Unsupported question | Pass | 25.11 | Returned no answer or citations. |

The first fixes to evaluate are using the worksheet count alongside the generated summary and inspecting the top three passages for the library-wide tool question. Repeat both cases after each change so the baseline can show which change helped.
