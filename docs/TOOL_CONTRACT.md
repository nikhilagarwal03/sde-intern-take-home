# Tool Contract and Behavioral Specification

## 1. Request and Response Format

All tools use `POST /tools/<tool_name>` with the fixed envelope from `ASSIGNMENT.md`:

- **Request:** `{"caller_id": "<string>", "role": "teen" | "parent" | "coach", "args": { ... }}`
- **Success Response:** `{"ok": true, "data": { ... }}`
- **Error Response:** `{"ok": false, "error": {"code": "<error_code>", "message": "<string>"}}`

---

## 2. Error Semantics

The service uses only four error codes:

| Code | Meaning | When to Use |
|---|---|---|
| `forbidden` | Caller lacks permission | Invalid `caller_id` for `role`, coach calling `escalate_to_coach` (`DEC-006`), or target `student_id` / `session_id` is outside the caller's authorized set (`DEC-010`). |
| `not_found` | Subordinate record is absent | Authorized student (`ST015`) has no roadmap in `roadmaps.json` (`DEC-003`). Never used for unauthorized or probed IDs. |
| `invalid_request` | Malformed or invalid input | Unknown `role`, missing required argument, bad date or datetime format, `from > to`, unsupported `status`, or ineligible action (past/cancelled session, past `new_datetime`, missing coach). |
| `needs_clarification` | Request is ambiguous | Target cannot be determined safely without more information (for example, conflicting duplicate `session_id` records per `DEC-005`). |

---

## 3. Tool Specifications

### 3.1 `list_students`
- **Purpose:** Return all students the caller can act for, optionally filtered by name.
- **Arguments:** `name` (`string`, optional).
- **Authorization:** Valid `teen` (self only), `parent` (linked students), or `coach` (assigned students).
- **Behavior & Validation:**
  1. Authorize first: collect only students in the caller's authorized set.
  2. If `name` is omitted, empty, or null, return all authorized students.
  3. If `name` is provided, filter the authorized list using case-insensitive substring matching (`name.strip().lower() in student.name.lower()`).
  4. If no authorized students match `name`, return `{"ok": true, "data": {"students": []}}`.
- **Response `data`:** `{"students": [{"student_id", "name", "grade", "coach_id", "status"}]}` (omits `parent_ids`, `joined_on`, `phone`).
- **Errors:** `invalid_request` (bad `role` or non-string `name`), `forbidden` (unknown `caller_id` for `role`).

### 3.2 `get_roadmap`
- **Purpose:** Return goals and milestones for one student.
- **Arguments:** `student_id` (`string`, required).
- **Authorization:** `student_id` must be in the caller's authorized student set (`DEC-010`).
- **Behavior & Validation:**
  1. Validate `student_id` is a non-empty string (`invalid_request` if missing/blank).
  2. Check `student_id` is in the caller's authorized student set (`forbidden` if not, even if `student_id` does not exist).
  3. Look up `student_id` in `roadmaps.json`. If absent (such as `ST015`), return `not_found` (`DEC-003`).
- **Response `data`:** `{"student_id", "updated_at", "goals": [...]}`.
- **Errors:** `invalid_request`, `forbidden`, `not_found`.

### 3.3 `list_sessions`
- **Purpose:** Return a student's sessions, optionally filtered by `upcoming` or `past`.
- **Arguments:** `student_id` (`string`, required), `status` (`string`, optional: `"upcoming"`, `"past"`, or omitted).
- **Authorization:** `student_id` must be in the caller's authorized student set (`DEC-010`).
- **Behavior & Validation:**
  1. Validate `student_id` is non-empty (`invalid_request`) and in the caller's authorized set (`forbidden`).
  2. Validate `status`: if present, must be `"upcoming"` or `"past"` (`invalid_request` otherwise).
  3. Parse `start` as timezone-aware `datetime` (handling both `+05:30` and `Z`) and compare against `meta.now` (`2026-12-21T10:00:00+05:30`).
  4. Deduplicate identical duplicate `session_id` records (`S057`, `DEC-005`).
  5. Filter by `status` (`DEC-002`):
     - `upcoming`: `start > meta.now` and `session.status == "scheduled"` (excludes cancelled `S009` and past-due `S006`).
     - `past`: `start <= meta.now` (includes `completed` and past `S006`).
     - omitted: returns all sessions for `student_id`.
  6. Sort results by `start` ascending (earliest first).
- **Response `data`:** `{"sessions": [{"session_id", "student_id", "type", "mentor_name", "start", "duration_min", "status", "summary"}]}`. Never include `internal_note` or `mentor_id`. Map `summary_for_family` `""` or `null` to `summary: null`.
- **Errors:** `invalid_request`, `forbidden`.

### 3.4 `get_progress`
- **Purpose:** Return dated progress entries for a student, optionally filtered by date range.
- **Arguments:** `student_id` (`string`, required), `from` (`string`, optional, `YYYY-MM-DD`), `to` (`string`, optional, `YYYY-MM-DD`).
- **Authorization:** `student_id` must be in the caller's authorized student set (`DEC-010`).
- **Behavior & Validation:**
  1. Validate `student_id` is non-empty (`invalid_request`) and in the caller's authorized set (`forbidden`).
  2. Parse `from` and `to` as `YYYY-MM-DD` dates (`invalid_request` if malformed or if `from > to`).
  3. Match `progress_logs` case-insensitively on `student_id` (`L010` uses `"st003"`).
  4. Parse log `date` supporting both `YYYY-MM-DD` and `DD/MM/YYYY` (`L006`, `L023`, `L042`).
  5. Apply inclusive bounds (`from <= date` if `from` set; `date <= to` if `to` set).
  6. Sort entries by parsed `date` ascending (earliest first).
- **Response `data`:** `{"entries": [{"log_id", "student_id", "date", "text"}]}` (normalize `student_id` to canonical uppercase, normalize `date` to `YYYY-MM-DD`, omit `logged_by`). Returns `entries: []` for `ST015`.
- **Errors:** `invalid_request`, `forbidden`.

### 3.5 `search_faqs`
- **Purpose:** Return FAQ entries that match a query.
- **Arguments:** `query` (`string`, required).
- **Authorization:** All valid callers (`teen`, `parent`, `coach`). `teen` and `parent` callers must never receive `audience == "internal"` entries (`F020`, `F021`). Coach access to internal FAQs is proposed (`DEC-007`).
- **Behavior & Validation:**
  1. Validate `query` is a non-empty string (`invalid_request` if missing/blank).
  2. Filter out unauthorized `audience` entries before ranking.
  3. Match and rank results by relevance, prioritizing newer `updated_at` when two entries share the same question (`F017` over `F002`, `F018` over `F003`).
- **Response `data`:** `{"results": [{"faq_id", "question", "answer", "updated_at"}]}` (omits `category` and `audience`).
- **Errors:** `invalid_request`, `forbidden`.

### 3.6 `reschedule_session`
- **Purpose:** Move an eligible session to a new datetime and log the action.
- **Arguments:** `session_id` (`string`, required), `new_datetime` (`string`, required, ISO-8601 datetime with timezone).
- **Authorization:** The session's `student_id` must be in the caller's authorized student set (`DEC-010`).
- **Behavior & Validation:**
  1. Validate `session_id` and `new_datetime` are non-empty strings (`invalid_request` if missing/blank).
  2. Check sessions belonging to the caller's authorized student set for `session_id`. If none match, return `forbidden` (`DEC-010` — prevents session ID enumeration).
  3. If conflicting duplicate records exist for `session_id`, return `needs_clarification` (`DEC-005`). Identical duplicates (`S057`) resolve to one deduplicated record.
  4. Eligibility rules (`DEC-001`):
     - Session must have `status == "scheduled"` (`invalid_request` if `completed` or `cancelled`).
     - Original `start` must be `> meta.now` (`invalid_request` for past session `S006`).
     - Original `start` must be at least 12 hours after `meta.now` (`session.start - meta.now >= 12h`, `invalid_request` for `S007` at 1.5h).
     - `new_datetime` must parse as a valid timezone-aware ISO-8601 datetime and be `> meta.now` (`invalid_request` if naive/malformed or in the past).
     - At most 3 reschedules per student per calendar month in the active run (`invalid_request` if exceeded).
     - An already-rescheduled session keeps `status == "scheduled"` and can be moved again if it still meets all active rules.
  5. Deferred overlap/mentor-availability checks (`DEC-009`) are not enforced.
  6. Write `actions_log.jsonl` first, then update `session.start` in memory only after the log write succeeds.
- **Response `data`:** `{"session": {"session_id", "student_id", "type", "mentor_name", "start", "duration_min", "status", "summary"}}`.
- **Errors:** `invalid_request`, `forbidden`, `needs_clarification`.

### 3.7 `escalate_to_coach`
- **Purpose:** Record an escalation task for a student's assigned coach.
- **Arguments:** `student_id` (`string`, required), `reason` (`string`, required), `summary` (`string`, required).
- **Authorization:** `teen` or `parent` linked to `student_id` (`coach` is proposed `forbidden` per `DEC-006`).
- **Behavior & Validation:**
  1. Validate `student_id`, `reason`, and `summary` are non-empty strings (`invalid_request` if missing/blank; `DEC-011` allows free-text `reason`).
  2. Check `student_id` is in the caller's authorized student set (`forbidden` if not, per `DEC-010`).
  3. Resolve `coach_id` from `student.coach_id` (`invalid_request` if unassigned).
  4. Repeated escalations are permitted; each call generates a unique `task_id` and appends to `actions_log.jsonl`. No external message is sent.
- **Response `data`:** `{"task": {"task_id", "student_id", "coach_id", "reason"}}`.
- **Errors:** `invalid_request`, `forbidden`.

### 3.8 `log_feedback`
- **Purpose:** Record feedback or a complaint about a student's experience.
- **Arguments:** `student_id` (`string`, required), `text` (`string`, required).
- **Authorization:** `student_id` must be in the caller's authorized student set (`teen`, `parent`, or `coach` per `DEC-008` and `DEC-010`).
- **Behavior & Validation:**
  1. Validate `student_id` and `text` are non-empty strings (`invalid_request` if missing/blank or if `text` exceeds 2000 characters).
  2. Check `student_id` is in the caller's authorized student set (`forbidden` if not).
  3. Generate a unique `feedback_id` and append to `actions_log.jsonl`. No external notification is sent.
- **Response `data`:** `{"feedback": {"feedback_id", "student_id"}}`.
- **Errors:** `invalid_request`, `forbidden`.

---

## 4. Cross-Cutting Rules

1. **Reference Clock:** Always use `meta.json` (`2026-12-21T10:00:00+05:30`), never the system clock.
2. **Data Integrity:** Never modify files in `data/`. Normalize messy formats (`st003`, `DD/MM/YYYY`, `Z`, identical duplicate `S057`) only in memory on load.
3. **Action Persistence:** `reschedule_session`, `escalate_to_coach`, and `log_feedback` append to `actions_log.jsonl` only after all validation passes. `POST /reset` restores the original in-memory state and clears `actions_log.jsonl`.

---

## 5. Model-Facing Tool Descriptions (`GET /tools`)

Use these concise descriptions in `GET /tools` so a model knows when and how to call each tool:

1. **`list_students`**
   - *Description:* List all students the caller is authorized to access. Call this first when a parent or coach refers to a student by name or when you need a valid `student_id`. Optional `name` filters authorized students by case-insensitive partial match. Returns an empty list if none match; never exposes unrelated students.
2. **`get_roadmap`**
   - *Description:* Get a student's goals and milestones with completion statuses and due dates. Call when asked about roadmap progress or remaining milestones. Requires `student_id`. Returns `not_found` if an authorized student has no roadmap yet, or `forbidden` if the caller cannot access that student.
3. **`list_sessions`**
   - *Description:* List mentor 1-on-1 sessions for a student, sorted earliest first. Call when asked about past, next, or all sessions, or to find a `session_id` before rescheduling. Requires `student_id`. Optional `status` accepts `"upcoming"`, `"past"`, or can be omitted for all sessions. Internal mentor notes are never returned.
4. **`get_progress`**
   - *Description:* Get dated coach progress notes for a student, sorted earliest first. Call when asked how a student is doing over time. Requires `student_id`. Optional `from` and `to` (`YYYY-MM-DD`) filter dates inclusively. Returns `invalid_request` if `from` is after `to` or dates are malformed.
5. **`search_faqs`**
   - *Description:* Search Alcovia program FAQs by natural-language `query`. Call when asked general policy or program questions (session length, workshops, refunds, pauses). Do not use this to check a student's personal data. Returns most relevant and up-to-date entries; restricted internal entries are hidden from teens and parents.
6. **`reschedule_session`**
   - *Description:* Move an upcoming scheduled session to a new date and time. Call only when the user clearly asks to move a specific session and provides a target time. Requires `session_id` (obtain via `list_sessions` first if unknown) and `new_datetime` (ISO-8601 with timezone, e.g. `2026-12-28T17:30:00+05:30`). Cannot move past, completed, or cancelled sessions; returns `needs_clarification` if a session lookup is ambiguous.
7. **`escalate_to_coach`**
   - *Description:* Create a follow-up task for a student's assigned coach. Call when a teen or parent requests a coach action you cannot perform directly (such as changing mentors, pausing the program, or resolving scheduling conflicts). Requires `student_id`, short `reason`, and `summary`. Records the task without sending live messages.
8. **`log_feedback`**
   - *Description:* Record feedback or a complaint for a student. Call when a caller shares praise, concerns, or complaints about a session, workshop, or program experience. Requires `student_id` and non-empty `text`. Records the feedback without sending external notifications.

See [PERMISSIONS.md](PERMISSIONS.md) and [DECISIONS.md](DECISIONS.md) for full authorization and policy details.
