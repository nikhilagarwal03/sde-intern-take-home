# System Architecture

## 1. Architecture Overview

The service is a small, deterministic Python HTTP API built with FastAPI. It loads the nine JSON files from `data/` into memory at startup, enforces centralized privacy and business rules, and records write actions to `actions_log.jsonl`.

### Component Responsibilities

| Component | Responsibility | Boundary |
|---|---|---|
| **HTTP Entry Point & Routing** | Exposes `GET /tools`, `POST /tools/{tool_name}`, and `POST /reset`. | Handles HTTP transport only; holds no business rules. |
| **Request & Argument Validation** | Validates the request envelope (`caller_id`, `role`, `args`) and tool-specific arguments. | Checks types and formats; does not check caller permissions. |
| **Centralized Authorization** | Validates `caller_id` + `role`, builds `authorized_student_ids`, and enforces `DEC-010` and FAQ `audience` rules. | Single source of truth for access control; never trusts `args` for identity. |
| **Tool Handlers** | Runs read logic (`list_students`, `get_roadmap`, `list_sessions`, `get_progress`, `search_faqs`) and action logic (`reschedule_session`, `escalate_to_coach`, `log_feedback`). | Orchestrates validation, auth, and `DataStore` reads/writes. |
| **Data Store & JSON Loader** | Loads `data/*.json` read-only, normalizes messy values in memory, deduplicates `S057` (`DEC-005`), and holds `meta.now`. | Never modifies files inside `data/`. |
| **Action Logger** | Appends validated actions to `actions_log.jsonl` and clears the log on `POST /reset`. | Writes only after all validation and in-memory checks pass. |
| **Error Handler** | Converts `ToolError` and validation errors into the fixed `{"ok": false, "error": {...}}` envelope. | Allows only the four permitted error codes. |

```mermaid
flowchart TB
    Client["Test Script / AI Model"] --> API["HTTP Router<br/>GET /tools, POST /tools/{name}, POST /reset"]
    API --> Validator["Request & Arg Validator<br/>(Pydantic)"]
    Validator --> Auth["Centralized Auth Guard<br/>(DEC-010 Scope-First)"]
    API --> ErrorHandler["Standard Error Handler<br/>(4 Error Codes)"]
    Auth --> ReadTools["Read Tool Handlers (5)"]
    Auth --> ActionTools["Action Tool Handlers (3)"]
    ReadTools --> Store["In-Memory DataStore<br/>(Normalized JSON + meta.now)"]
    ActionTools --> Store
    ActionTools --> Log["Action Logger<br/>(actions_log.jsonl)"]
    API -- "POST /reset" --> Store
    API -- "POST /reset" --> Log
```

---

## 2. Request Lifecycle

### Read vs. Action Differences
- **Read tools** (`list_students`, `get_roadmap`, `list_sessions`, `get_progress`, `search_faqs`) query the in-memory `DataStore`, project only safe fields, and return data without mutating state or writing `actions_log.jsonl`.
- **Action tools** (`reschedule_session`, `escalate_to_coach`, `log_feedback`) run pre-mutation eligibility rules against `meta.now` and `DataStore`. Only if all checks pass do they update memory (for `reschedule_session`) and append one JSON line to `actions_log.jsonl`.

```mermaid
sequenceDiagram
    participant C as Caller
    participant R as HTTP Router
    participant V as Request Validator
    participant A as Auth Guard (DEC-010)
    participant T as Tool Handler
    participant S as DataStore & Action Log

    C->>R: POST /tools/{tool_name}
    R->>V: Validate envelope (caller_id, role, args)
    alt Invalid envelope or unknown tool
        V-->>R: ToolError(invalid_request / not_found)
        R-->>C: {"ok": false, "error": {...}}
    end
    V->>A: Resolve caller_id + role
    alt Invalid caller_id for role
        A-->>R: ToolError(forbidden)
        R-->>C: {"ok": false, "error": {...}}
    end
    A->>T: Pass AuthContext + validated args
    T->>A: Check target student_id / session_id in authorized set
    alt Target outside authorized set
        A-->>R: ToolError(forbidden)
        R-->>C: {"ok": false, "error": {...}}
    end
    T->>S: Run tool logic & business rules
    alt Missing subordinate data (e.g. ST015 roadmap)
        S-->>R: ToolError(not_found)
    else Conflicting duplicate or invalid rule
        S-->>R: ToolError(needs_clarification / invalid_request)
    else Valid read or action
        Note over S: Actions mutate memory & append actions_log.jsonl
        S-->>R: Projected data payload
        R-->>C: {"ok": true, "data": {...}}
    end
```

---

## 3. Data Management Strategy

An **in-memory `DataStore` loaded from `data/*.json` plus append-only `actions_log.jsonl`** is sufficient for this assignment:
- The entire dataset is ~80 KB across 9 files. Loading takes milliseconds, and no database server or migration layer is needed.
- **Startup failure behavior:** If any required `data/*.json` file is missing or contains invalid JSON, startup fails fast with a clear error message.
- **Read-only source files:** `DataStore.load()` reads `data/*.json` into memory and never writes back to `data/`.
- **In-memory normalization:** On load, the loader normalizes `progress_logs.student_id` to uppercase (`st003` → `ST003`), parses `DD/MM/YYYY` and `YYYY-MM-DD` dates, parses `+05:30` and `Z` datetimes into timezone-aware `datetime` objects, and loads `meta.now` (`2026-12-21T10:00:00+05:30`) as the sole clock.
- **Duplicate `session_id` handling (`DEC-005`):** Identical duplicates (`S057`) are deduplicated in memory with a startup warning. Any conflicting duplicates (same `session_id`, different fields) are flagged in memory so `reschedule_session` returns `needs_clarification` instead of guessing.
- **Relationships:** Bidirectional links (`students` ↔ `parents`, `students` ↔ `coaches`) are indexed in memory at load time.

---

## 4. Action Handling, Persistence, and IDs

1. **Persistence guarantees (in-memory vs. restart):**
   - *Active process:* `reschedule_session` updates `DataStore` in memory (single-process), so subsequent `list_sessions` calls in the same process immediately see the new time.
   - *After restart:* The service uses **in-memory-only state** rather than replaying session mutations or writing separate snapshot files. Restarting the application restores the original dataset state from `data/*.json`, while `DataStore.load()` reconstructs per-student monthly reschedule counts (`reschedule_counts`) from successful `reschedule_session` entries in `actions_log.jsonl` so the 3-per-month limit (`DEC-001`) holds across restarts.
2. **Safe execution ordering (write-before-mutate):**
   - Every action tool validates authorization, input format, and business rules first.
   - Next, it writes and flushes the new entry to `actions_log.jsonl`.
   - Only after the file write succeeds does it update in-memory state (`session.start` or ID counters). If writing `actions_log.jsonl` fails, memory remains untouched and no partial update occurs.
3. **Generated IDs (`escalate_to_coach`, `log_feedback`):**
   - `escalate_to_coach` uses `T-0001`, `T-0002`, ...; `log_feedback` uses `FB-0001`, `FB-0002`, ... (matching `sample_calls.json`).
   - Uniqueness uses per-type monotonic integer counters in `DataStore`, requiring zero external dependencies.
   - `POST /reset` resets both counters to `0`, making IDs deterministic across test runs.
4. **`actions_log.jsonl` format:** Each successful action appends one JSON line containing `timestamp` (from `meta.now`), `tool`, `caller_id`, `role`, `args`, and `result`. No external notifications are sent.
5. **Reset (`POST /reset`) and security note:** `POST /reset` reloads `data/*.json`, resets ID counters, and clears `actions_log.jsonl` without authentication to match `ASSIGNMENT.md`. Because it is a destructive test operation, a real production deployment must disable it or require admin authentication.

---

## 5. Authorization Architecture

Authorization lives in one module (`app/auth.py`) and builds an `AuthContext` per request:
- `AuthContext` holds `caller_id`, `role`, and `authorized_student_ids: set[str]`.
- **Teen:** `authorized_student_ids = {caller_id}` if `caller_id` exists in `students.json`.
- **Parent:** `authorized_student_ids` = linked `student_ids` from `parents.json`.
- **Coach:** `authorized_student_ids` = assigned `student_ids` from `coaches.json`.
- **Enumeration-safe checks (`DEC-010`):** Helper methods `authorize_student(ctx, student_id)` and `authorize_session(ctx, session_id)` check whether the target belongs to `ctx.authorized_student_ids`. If not, both raise `ToolError("forbidden", ...)` whether the ID exists elsewhere or not.
- **Subordinate data absence:** Only after `authorize_student` passes does `get_roadmap` check `roadmaps.json` and raise `ToolError("not_found", ...)` for `ST015`.
- **Internal FAQs (`DEC-007`):** `filter_faqs_for_role(ctx, faqs)` excludes `audience == "internal"` for `teen` and `parent`.

---

## 6. Error Handling and Timestamp Validation

- A single `ToolError(code: str, message: str)` exception enforces the four permitted codes: `forbidden`, `not_found`, `invalid_request`, `needs_clarification`.
- FastAPI registers exception handlers for `ToolError` and `RequestValidationError` (converting Pydantic errors into `invalid_request`).
- **Timezone-naive timestamps:** `reschedule_session` rejects timezone-naive `new_datetime` inputs with `invalid_request` (an explicit offset or `Z` is required).
- **HTTP status code strategy:** All tool responses return HTTP `200` with `{"ok": true, "data": {...}}` or `{"ok": false, "error": {"code": "...", "message": "..."}}` so callers always parse the consistent JSON envelope.

---

## 7. Minimal Technology Stack and Test Alignment

| Layer | Choice | Reasoning |
|---|---|---|
| Language | Python 3.11 (`3.11.9` verified) | Installed in the environment; clean JSON and `datetime`/`zoneinfo` support. |
| Web Framework | FastAPI + Uvicorn | Minimal boilerplate, native JSON schema generation for `GET /tools`, single-command startup. |
| Validation | Pydantic v2 | Included with FastAPI; validates request envelopes and tool arguments cleanly. |
| Testing | `pytest` + `httpx` | FastAPI `TestClient` tests all endpoints in-process without external servers. |

- **Test alignment (`DEC-001`–`DEC-011`):** Tests enforce **Accepted** rules (`DEC-005`, `DEC-010`, `DEC-011`) as mandatory. Tests for **Proposed** rules (`DEC-001`–`DEC-004`, `DEC-006`–`DEC-008`) follow their confirmed Phase 02 status and do not assert unresolved policies as assignment requirements. **Deferred** rules (`DEC-009`) are not enforced unless enabled.
- **Test isolation:** `tests/conftest.py` calls `POST /reset` between tests via `TestClient` and never writes to `data/`.

No database, ORM, agent framework, or LLM SDK is used.

See [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) for the folder layout and [TOOL_CONTRACT.md](TOOL_CONTRACT.md) for tool contracts.
