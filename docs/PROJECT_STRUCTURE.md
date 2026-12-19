# Proposed Project Structure

## 1. Directory Tree

```text
sde-intern-take-home/
├── ASSIGNMENT.md
├── README.md
├── requirements.txt
├── actions_log.jsonl          # Created/cleared at runtime by action tools and POST /reset
├── data/                      # Original read-only JSON datasets (never modified)
│   ├── coaches.json
│   ├── faqs.json
│   ├── meta.json
│   ├── parents.json
│   ├── progress_logs.json
│   ├── roadmaps.json
│   ├── sample_calls.json
│   ├── sessions.json
│   └── students.json
├── docs/                      # Phase 01–03 engineering documentation
│   ├── ARCHITECTURE.md
│   ├── DATA_ISSUES.md
│   ├── DATA_MODEL.md
│   ├── DECISIONS.md
│   ├── PERMISSIONS.md
│   ├── PROJECT_PLAN.md
│   ├── PROJECT_STRUCTURE.md
│   └── TOOL_CONTRACT.md
├── app/                       # Backend service package
│   ├── __init__.py
│   ├── main.py                # FastAPI app, routes (GET /tools, POST /tools/{name}, POST /reset), error handlers
│   ├── errors.py              # ToolError class and the 4 allowed error codes
│   ├── schemas.py             # Pydantic request/argument models and GET /tools metadata definitions
│   ├── auth.py                # Centralized AuthContext and DEC-010 scope-first authorization helpers
│   ├── store.py               # DataStore loader, in-memory normalization, actions_log.jsonl writer, reset()
│   └── tools/
│       ├── __init__.py        # Tool registry mapping tool names to handlers and schemas
│       ├── read_tools.py      # list_students, get_roadmap, list_sessions, get_progress, search_faqs
│       └── action_tools.py    # reschedule_session, escalate_to_coach, log_feedback
└── tests/                     # Automated test suite
    ├── conftest.py            # TestClient fixture and isolated temporary actions_log.jsonl
    ├── test_foundation.py     # Startup, normalization, S057 dedup, schemas, error envelopes, reset
    ├── test_sample_calls.py   # Verifies all 8 examples from data/sample_calls.json
    ├── test_permissions.py    # Privacy, role mismatch, ID enumeration (DEC-010), internal FAQ tests
    ├── test_read_tools.py     # Messy data tests (ST015, st003, DD/MM/YYYY, Z timezone, S057, F017/F002)
    ├── test_action_tools.py   # Reschedule rules, S006/S009 refusals, restart limit, T-/FB- IDs, reset
    ├── test_adversarial_security.py # DEC-010 identical errors, arg spoofing, malformed inputs, leakage
    └── test_boundaries.py     # Exact 12h/meta.now boundaries, shared monthly quota, month rollover
```

---

## 2. Architecture-to-File Mapping

| Architectural Component | Target File(s) | Responsibility |
|---|---|---|
| HTTP Entry Point & Routing | `app/main.py` | Registers `GET /tools`, `POST /tools/{tool_name}`, `POST /reset`, and global exception handlers. |
| Request & Arg Validation | `app/schemas.py` | Defines envelope and tool argument schemas; supplies JSON schemas for `GET /tools`. |
| Centralized Authorization | `app/auth.py` | Builds `AuthContext`, checks `DEC-010` scope, and filters internal FAQs (`DEC-007`). |
| Data Store & Action Logger | `app/store.py` | Loads `data/*.json` read-only, normalizes records, writes `actions_log.jsonl`, and resets state. |
| Read Tool Handlers | `app/tools/read_tools.py` | Implements the five read-only tools and response projections. |
| Action Tool Handlers | `app/tools/action_tools.py` | Implements the three action tools with validate-before-mutate guards. |
| Error Handling | `app/errors.py` | Defines `ToolError` restricted to `forbidden`, `not_found`, `invalid_request`, `needs_clarification`. |
| Verification | `tests/*.py` | Covers `sample_calls.json`, privacy/authorization, messy-data edge cases, and reset behavior. |

See [ARCHITECTURE.md](ARCHITECTURE.md) for component interactions and request lifecycles.
