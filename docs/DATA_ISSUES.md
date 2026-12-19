# Data Quality and Integrity Issues

This document lists all data issues found in `data/`. **No data files were changed.**  
Each issue separates **Confirmed Facts** (directly observed in `data/`) from **Potential Engineering Implications** (how tools could fail if unhandled). Open decisions are grouped in Section 4.

---

## 1. Duplicate and Missing Records

### 1.1 Duplicate Session Record (`S057`)
- **Affected file and records:** `data/sessions.json` (indices `56` and `68`).
- **Confirmed Fact:** `session_id: "S057"` (`ST012`, `M04`, `2026-12-14T18:30:00+05:30`, `completed`) appears two times with identical fields. The file has 69 records but 68 unique `session_id` values.
- **Potential Engineering Implication:**
  - `list_sessions` can return duplicate rows for `ST012` unless the loader removes duplicates.
  - Session lookups (such as `reschedule_session`) can become ambiguous or update only the first copy while leaving the second copy stale.
- **Safe Handling Proposal (Without Modifying `data/`):** On data load in memory, deduplicate exact duplicate `session_id` records (keeping one copy) and log a startup warning, while leaving `data/sessions.json` unchanged.

### 1.2 Student Without Roadmap and Progress Logs (`ST015`)
- **Affected files and records:** `data/students.json` (`ST015`, Neil Banerjee, `status: "active"`, `joined_on: "2026-12-14"`), `data/roadmaps.json` (absent), `data/progress_logs.json` (0 records).
- **Confirmed Fact:** `ST015` is an `active` student with 1 scheduled session (`S068`), but has no record in `roadmaps.json` and 0 records in `progress_logs.json`.
- **Potential Engineering Implication:** This is a **data absence, not an authorization failure**. When an authorized caller requests `ST015`'s roadmap, `get_roadmap` must not return `forbidden` or crash; it must return `not_found` (or an empty state, to be decided in Phase 02). `get_progress` must return `entries: []`.

---

## 2. Referential Integrity and ID Format Issues

### 2.1 Lowercase `student_id` in Progress Logs (`L010`)
- **Affected file and record:** `data/progress_logs.json`, `log_id: "L010"` (`student_id: "st003"`).
- **Confirmed Fact:** All other 56 progress logs and all 15 student records use uppercase `ST###` (for example, `ST003`).
- **Potential Engineering Implication:** Case-sensitive matching (`entry["student_id"] == "ST003"`) will silently miss `L010` for `ST003`.

### 2.2 No Standalone `mentors.json` File
- **Affected file:** `data/sessions.json`.
- **Confirmed Fact:** `mentor_id` (`M01` to `M05`) and `mentor_name` appear only inside `sessions.json`. No separate mentor file exists.
- **Potential Engineering Implication:** Any mentor availability or conflict check during `reschedule_session` can only inspect existing `sessions.json` records.

---

## 3. Unexpected Values, Formats, and Ordering

### 3.1 Mixed Date Formats and Unsorted Dates in `progress_logs.json`
- **Affected file and records:** `data/progress_logs.json` (`L006`: `"17/12/2026"`, `L023`: `"07/12/2026"`, `L042`: `"09/11/2026"`).
- **Confirmed Fact:** 54 records use `YYYY-MM-DD`, while 3 records use `DD/MM/YYYY`. Records are not sorted by date globally or per student.
- **Potential Engineering Implication:** Lexicographical string filtering (`from`/`to`) and string sorting in `get_progress` will fail unless dates are parsed into `date` objects first.

### 3.2 Mixed Timezone Formats and Unsorted Starts in `sessions.json`
- **Affected file and records:** `data/sessions.json` (`S007`: `"2026-12-21T06:00:00Z"`, `S008`: `"2026-12-20T12:30:00Z"`).
- **Confirmed Fact:** 67 sessions use `+05:30` (`Asia/Kolkata`), while 2 sessions use UTC `Z`. Sessions are not sorted by `start`.
- **Potential Engineering Implication:** Comparing raw strings against `meta.now` (`2026-12-21T10:00:00+05:30`) misclassifies `S007` (`06:00:00Z` is earlier as a string than `10:00:00+05:30`, even though `11:30 IST` is in the future). Timezone-aware `datetime` parsing is required.

### 3.3 Past Session Marked `scheduled` (`S006`)
- **Affected file and record:** `data/sessions.json`, `session_id: "S006"` (`ST002`, `start: "2026-12-15T17:00:00+05:30"`, `status: "scheduled"`).
- **Confirmed Fact:** `S006` is 6 days before `meta.now`, and `internal_note` says `"Session happened; status not updated in sheet."`.
- **Potential Engineering Implication:** `list_sessions` cannot classify `upcoming` vs `past` using `status` alone, and `reschedule_session` must check `start` against `meta.now` so past sessions cannot be moved.

### 3.4 `null` vs Empty String `""` in Session Notes (`S011`)
- **Affected file and record:** `data/sessions.json`, `session_id: "S011"` (`internal_note: null`, `summary_for_family: null`).
- **Confirmed Fact:** All other 68 sessions use `""` or non-empty strings.
- **Potential Engineering Implication:** Projection code must handle both `null` and `""` safely when mapping `summary_for_family` to `summary`.

### 3.5 Cancelled Future Session (`S009`)
- **Affected file and record:** `data/sessions.json`, `session_id: "S009"` (`ST004`, `start: "2026-12-23T18:00:00+05:30"`, `status: "cancelled"`).
- **Confirmed Fact:** `S009` is in the future relative to `meta.now`, with `status: "cancelled"`.
- **Potential Engineering Implication:** `reschedule_session` should reject cancelled sessions, and `list_sessions` needs a clear rule for whether cancelled sessions appear under `upcoming`.

### 3.6 Paused Student (`ST013`)
- **Affected file and record:** `data/students.json`, `student_id: "ST013"` (`status: "paused"`).
- **Confirmed Fact:** `ST013` has `status: "paused"`, 3 completed sessions, a roadmap, and progress logs.
- **Potential Engineering Implication:** Tools may need to restrict or allow actions differently for `paused` students depending on Phase 02 rules.

### 3.7 Conflicting FAQ Entries (`F002`/`F017` and `F003`/`F018`)
- **Affected file and records:** `data/faqs.json` (`F002` `2025-08-10` vs `F017` `2026-09-01`; `F003` `2025-06-01` vs `F018` `2026-07-15`).
- **Confirmed Fact:** Two pairs of FAQs have identical questions with different `updated_at` dates and policy text.
- **Potential Engineering Implication:** `search_faqs` must rank newer `updated_at` entries ahead of superseded ones.

### 3.8 Internal-Only FAQs (`F020`, `F021`)
- **Affected file and records:** `data/faqs.json`, `F020` and `F021` (`category: "internal"`, `audience: "internal"`).
- **Confirmed Fact:** `F020` and `F021` are marked `audience: "internal"`.
- **Potential Engineering Implication:** `search_faqs` must hide `audience: "internal"` entries from `teen` and `parent` callers.

---

## 4. Decisions Required in Phase 02

1. **Reschedule policy (`reschedule_session`)**: Decide whether to enforce the 12-hour notice window and 3-per-month limit from `F017` (note: `S007` is 1.5 hours after `meta.now`).
2. **Session status filtering (`list_sessions`)**: Decide whether `S009` (`cancelled`, future) appears in `upcoming` and whether `S006` (`scheduled`, past) appears in `past`.
3. **Missing roadmap (`ST015`)**: Decide whether `get_roadmap` for `ST015` returns `not_found` or an empty goals object.
4. **Paused student (`ST013`)**: Decide whether `paused` status restricts read or write tools.
5. **Duplicate `S057`**: Confirm in-memory deduplication on load.
6. **Escalation reasons (`escalate_to_coach`)**: Decide whether `reason` is a fixed enum or free text.
7. **Internal FAQs (`search_faqs`)**: Decide whether `coach` callers can see `audience: "internal"` entries.
8. **New datetime validation (`reschedule_session`)**: Decide whether `new_datetime` must be in the future relative to `meta.now` and free of mentor/student conflicts.

See [DATA_MODEL.md](DATA_MODEL.md) for schemas and [PROJECT_PLAN.md](PROJECT_PLAN.md) for phase status.
