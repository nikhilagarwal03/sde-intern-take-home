# Alcovia AI Assistant Tool Layer

A deterministic HTTP tool layer for the Alcovia teen ambition-building program. It exposes eight tools over HTTP with centralized role-based access control (`teen`, `parent`, `coach`), strict input validation, and append-only action logging.

## Technology Stack

- **Python** (verified on `3.11.9`)
- **FastAPI** + **Uvicorn** (HTTP service and OpenAPI/JSON schemas)
- **Pydantic v2** (request and argument validation)
- **Pytest** + **HTTPX** (automated test suite)

## Setup and Startup

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## API Endpoints

- `GET /tools` — Returns the eight tool definitions, model-facing descriptions, and JSON argument schemas.
- `POST /tools/{tool_name}` — Executes a tool with `{"caller_id", "role", "args"}` and returns `{"ok": true, "data": {...}}` or `{"ok": false, "error": {"code": "...", "message": "..."}}`.
- `POST /reset` — Test-only endpoint that reloads `data/*.json`, resets ID counters, and clears `actions_log.jsonl`.
- Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` while the server is running.

### Example Request & Response
```json
// POST /tools/list_students
{ "caller_id": "P001", "role": "parent", "args": {} }

// Response
{
  "ok": true,
  "data": {
    "students": [
      { "student_id": "ST001", "name": "Ishaan Verma", "grade": 8, "coach_id": "C01", "status": "active" }
    ]
  }
}
```

## Supported Tools

| Tool | Purpose |
|---|---|
| `list_students` | List students within the caller's authorized scope (optional `name` filter). |
| `get_roadmap` | Return goals and milestones for an authorized student (`not_found` if absent, e.g. `ST015`). |
| `list_sessions` | Return `upcoming`, `past`, or all sessions sorted by start time, omitting `internal_note`. |
| `get_progress` | Return dated progress entries in an inclusive `from`/`to` range, sorted earliest first. |
| `search_faqs` | Search program FAQs by relevance and `updated_at`; hides `internal` FAQs from teens/parents. |
| `reschedule_session` | Move an eligible future `scheduled` session (12h notice, max 3/month per student). |
| `escalate_to_coach` | Create a follow-up task (`T-0001`) for a student's assigned coach (`teen`/`parent` only). |
| `log_feedback` | Record feedback or a complaint (`FB-0001`) for an authorized student (`teen`/`parent`/`coach`). |

## Data Findings, Security, and Design Notes

- **Messy data handled in memory:** Original `data/*.json` files remain read-only. On load, `DataStore` deduplicates identical session `S057`, normalizes `st003` → `ST003`, parses `DD/MM/YYYY` and `YYYY-MM-DD` dates, and parses `+05:30` and UTC `Z` timestamps.
- **Authorization (`DEC-010`):** Scope-first and enumeration-safe. Unauthorized callers receive identical `forbidden` errors for both nonexistent and unrelated student/session IDs.
- **Time & persistence:** Uses `meta.json` (`now`) instead of the system clock. Actions write and flush to `actions_log.jsonl` before mutating memory. On restart, original `data/*.json` reloads (no state replay), while monthly reschedule counts reconstruct from `actions_log.jsonl`. Designed for single-process execution; `POST /reset` is a test endpoint only.
- **Error codes:** Restricted to `forbidden`, `not_found`, `invalid_request`, and `needs_clarification`. Direct session overlap checks (`DEC-009`) are deferred.

## Running Tests

```powershell
pytest -v
```
