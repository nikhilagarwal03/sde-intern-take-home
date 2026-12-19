# Data Model

## 1. Dataset Overview

The `data/` folder has nine JSON files. These files hold synthetic data for the Alcovia teen program (ages 11–18), the system reference time, and eight tool call examples.

| File | Top-Level Type | Record Count | Primary ID | Purpose |
|---|---|---|---|---|
| `students.json` | Array of objects | 15 | `student_id` | Student profiles, grades, status, parent links, and coach links |
| `parents.json` | Array of objects | 15 | `parent_id` | Parent profiles and linked student IDs |
| `coaches.json` | Array of objects | 3 | `coach_id` | Coach profiles and assigned student IDs |
| `roadmaps.json` | Array of objects | 14 | `student_id` | Student goals (`28`) and milestones (`99`) |
| `sessions.json` | Array of objects | 69 (68 unique IDs) | `session_id` | Past, upcoming, and cancelled mentor sessions |
| `progress_logs.json` | Array of objects | 57 | `log_id` | Dated progress notes from coaches |
| `faqs.json` | Array of objects | 24 | `faq_id` | Program FAQs and internal FAQs |
| `meta.json` | Object | 1 | — | Current reference time (`now`) and timezone |
| `sample_calls.json` | Array of objects | 8 | — | Example requests and responses for the eight tools |

---

## 2. File Schemas

### `students.json` (15 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `student_id` | `string` | Required, not null | Unique (`ST001` to `ST015`) |
| `name` | `string` | Required, not null | Full name, unique in all 15 records |
| `grade` | `int` | Required, not null | Values from `6` to `12` |
| `coach_id` | `string` | Required, not null | Links to `coaches.coach_id` (`C01` to `C03`) |
| `parent_ids` | `array<string>` | Required, not null | Links to `parents.parent_id`; 14 records have 1 ID, 1 record (`ST008`) has 2 IDs |
| `status` | `string` | Required, not null | `active` (14) or `paused` (1: `ST013`) |
| `joined_on` | `string` | Required, not null | Date in `YYYY-MM-DD` format |
| `phone` | `string` | Required, not null | Format `+91-90000-100XX`, unique |

### `parents.json` (15 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `parent_id` | `string` | Required, not null | Unique (`P001` to `P015`) |
| `name` | `string` | Required, not null | Full name, unique |
| `student_ids` | `array<string>` | Required, not null | Links to `students.student_id`; 14 records have 1 ID, 1 record (`P004`) has 2 IDs |
| `phone` | `string` | Required, not null | Format `+91-90000-200XX`, unique |
| `email` | `string` | Required, not null | Synthetic `@example.com` address, unique |

### `coaches.json` (3 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `coach_id` | `string` | Required, not null | Unique (`C01`, `C02`, `C03`) |
| `name` | `string` | Required, not null | Full name (`Ritu Saxena`, `Vikram Kulkarni`, `Pallavi Joshi`) |
| `email` | `string` | Required, not null | Synthetic `@example.com` address |
| `student_ids` | `array<string>` | Required, not null | Links to `students.student_id` (5 students per coach) |

### `roadmaps.json` (14 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `student_id` | `string` | Required, not null | Unique (`ST001` to `ST014`); `ST015` has no roadmap record (data absence) |
| `updated_at` | `string` | Required, not null | Date in `YYYY-MM-DD` format (all `2026-12-01`) |
| `goals` | `array<object>` | Required, not null | 2 goals per student (`28` total) |

Nested `goals[]` (28 objects) and `goals[].milestones[]` (99 objects):

| Nested Path | Field | Type | Notes |
|---|---|---|---|
| `goals[]` | `goal_id` | `string` | Unique (`ST001-G1`, etc.) |
| `goals[]` | `title` | `string` | Goal title |
| `goals[]` | `milestones` | `array<object>` | 3 to 4 milestones per goal |
| `milestones[]` | `milestone_id` | `string` | Unique (`ST001-G1-M1`, etc.) |
| `milestones[]` | `title` | `string` | Milestone title |
| `milestones[]` | `status` | `string` | `done` (51), `in_progress` (25), or `not_started` (23) |
| `milestones[]` | `due_date` | `string` | Date in `YYYY-MM-DD` format |

### `sessions.json` (69 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `session_id` | `string` | Required, not null | 68 unique IDs; `S057` appears two times (see [DATA_ISSUES.md](DATA_ISSUES.md)) |
| `student_id` | `string` | Required, not null | Links to `students.student_id` |
| `mentor_id` | `string` | Required, not null | `M01` to `M05` (no separate `mentors.json` file exists) |
| `mentor_name` | `string` | Required, not null | Matches `mentor_id` 1-to-1 in all 69 records |
| `type` | `string` | Required, not null | Always `mentor_1on1` |
| `start` | `string` | Required, not null | ISO-8601 datetime; 67 use `+05:30`, 2 (`S007`, `S008`) use `Z` |
| `duration_min` | `int` | Required, not null | Always `45` |
| `status` | `string` | Required, not null | `completed` (47), `scheduled` (21), or `cancelled` (1: `S009`) |
| `internal_note` | `string \| null` | Present, nullable | Empty string `""` (20), `null` (1: `S011`), or internal note text (48) |
| `summary_for_family` | `string \| null` | Present, nullable | Empty string `""` (21), `null` (1: `S011`), or family summary text (47) |

### `progress_logs.json` (57 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `log_id` | `string` | Required, not null | Unique (`L001` to `L057`) |
| `student_id` | `string` | Required, not null | Links to `students.student_id`; `L010` uses lowercase `st003`; `ST015` has 0 logs |
| `date` | `string` | Required, not null | 54 use `YYYY-MM-DD`; 3 (`L006`, `L023`, `L042`) use `DD/MM/YYYY`; not sorted |
| `text` | `string` | Required, not null | Progress note text |
| `logged_by` | `string` | Required, not null | Links to `coaches.coach_id` (`C01`: 21, `C02`: 20, `C03`: 16) |

### `faqs.json` (24 records)

| Field | Type | Required / Nullable | Notes |
|---|---|---|---|
| `faq_id` | `string` | Required, not null | Unique (`F001` to `F024`) |
| `question` | `string` | Required, not null | Two pairs have the same question with different `updated_at` dates |
| `answer` | `string` | Required, not null | Policy or program answer |
| `category` | `string` | Required, not null | `sessions`, `general`, `payments`, `progress`, `support`, `internal`, `app`, `workshops`, `privacy` |
| `updated_at` | `string` | Required, not null | Date in `YYYY-MM-DD` format |
| `audience` | `string` | Required, not null | `all` (22) or `internal` (2: `F020`, `F021`) |

### `meta.json` (1 object)

| Field | Type | Notes |
|---|---|---|
| `now` | `string` | `"2026-12-21T10:00:00+05:30"` — the system reference date and time |
| `timezone` | `string` | `"Asia/Kolkata"` |
| `note` | `string` | Tells the system to use `now` instead of the system clock |

### `sample_calls.json` (8 records)

The file holds one example request and response per tool. See Section 4 for a full breakdown.

---

## 3. Entity Relationships

The list below shows **observed relationships** in the current JSON snapshot. These observations do not guarantee fixed business constraints for all future records:

- **Student to Parent (Many-to-Many, conceptual junction):** Both `students.parent_ids` and `parents.student_ids` store these links. All links match in both directions (`ST008` has 2 parents `P006` and `P007`; `P004` has 2 students `ST005` and `ST006`). No separate junction file exists in `data/`.
- **Coach to Student (One-to-Many):** Both `students.coach_id` and `coaches.student_ids` store these links. All links match in both directions (5 students per coach in this snapshot).
- **Student to Roadmap (One-to-Zero-or-One):** `roadmaps.student_id` links to `students.student_id`. Fourteen students have 1 roadmap each; `ST015` has none.
- **Roadmap to Goal to Milestone (One-to-Many, nested):** Each roadmap in this snapshot has 2 goals, and each goal has 3 or 4 milestones.
- **Student to Session (Zero-or-More):** `sessions.student_id` links to `students.student_id`. Every student in this snapshot has at least 1 session, but a new student can have 0 sessions.
- **Mentor to Session (Embedded in `sessions.json`):** `sessions.mentor_id` and `mentor_name` appear only inside `sessions.json`. No separate `mentors.json` file exists.
- **Student to Progress Log (Zero-or-More):** `progress_logs.student_id` links to `students.student_id`. Record `L010` uses lowercase `st003`, and `ST015` has 0 logs.
- **Coach to Progress Log (One-to-Many):** `progress_logs.logged_by` links to `coaches.coach_id`.
- **FAQs:** `faqs.json` has no foreign keys.

```mermaid
erDiagram
    STUDENT ||--o{ PARENT_LINK : "conceptual junction (parent_ids)"
    PARENT ||--o{ PARENT_LINK : "conceptual junction (student_ids)"
    COACH ||--o{ STUDENT : "assigned (coach_id / student_ids)"
    STUDENT ||--o| ROADMAP : "has (0..1 observed)"
    ROADMAP ||--|{ GOAL : "contains (nested)"
    GOAL ||--|{ MILESTONE : "contains (nested)"
    STUDENT ||--o{ SESSION : "attends (0..N possible, 1..N observed)"
    MENTOR ||--o{ SESSION : "leads (embedded in session record)"
    COACH ||--o{ PROGRESS_LOG : "logged_by"
    STUDENT ||--o{ PROGRESS_LOG : "tracks (0..N)"
```

> **Diagram Notes:** `PARENT_LINK` is a conceptual junction for the symmetric `parent_ids` and `student_ids` arrays. `MENTOR` exists only as `mentor_id` and `mentor_name` fields inside `sessions.json`.

---

## 4. `sample_calls.json` Observations

The table and notes below summarize what each of the eight examples in `sample_calls.json` demonstrates:

| Tool | Example Caller & Args | Expected `data` Fields | Observed Transformations and Notes |
|---|---|---|---|
| `list_students` | `P001` (`parent`), `{}` | `students`: `[{student_id, name, grade, coach_id, status}]` | Removes `parent_ids`, `joined_on`, and `phone`. |
| `get_roadmap` | `ST001` (`teen`), `{student_id: "ST001"}` | `{student_id, updated_at, goals}` | Matches `roadmaps.json` structure directly. |
| `list_sessions` | `ST001` (`teen`), `{student_id: "ST001", status: "upcoming"}` | `sessions`: `[{session_id, student_id, type, mentor_name, start, duration_min, status, summary}]` | Removes `mentor_id` and `internal_note`. Maps `summary_for_family` (`""`) to `summary: null`. Note states sessions are sorted by `start`, earliest first. |
| `get_progress` | `P012` (`parent`), `{student_id: "ST012", from: "2026-11-01", to: "2026-12-21"}` | `entries`: `[{log_id, student_id, date, text}]` | Removes `logged_by`. Note states `from` and `to` are inclusive and entries are sorted by `date`, earliest first. |
| `search_faqs` | `ST004` (`teen`), `{query: "how long is a mentor session"}` | `results`: `[{faq_id, question, answer, updated_at}]` | Removes `category` and `audience`. Note states the right entry comes first and restricted entries (`audience: "internal"`) must be absent. |
| `reschedule_session` | `P014` (`parent`), `{session_id: "S005", new_datetime: "2026-12-28T17:30:00+05:30"}` | `session`: `{session_id, student_id, type, mentor_name, start, duration_min, status, summary}` | Uses the same projected shape as `list_sessions` (`summary: null`, no `internal_note` or `mentor_id`). |
| `escalate_to_coach` | `P009` (`parent`), `{student_id: "ST009", reason: "mentor_change", summary: "..."}` | `task`: `{task_id, student_id, coach_id, reason}` | Resolves `coach_id` (`C02`) from `ST009`. Note states `task_id` can be any unique string. |
| `log_feedback` | `ST010` (`teen`), `{student_id: "ST010", text: "..."}` | `feedback`: `{feedback_id, student_id}` | Note states `feedback_id` can be any unique string. |

See [DATA_ISSUES.md](DATA_ISSUES.md) for all data-quality issues and [PROJECT_PLAN.md](PROJECT_PLAN.md) for phase status.
