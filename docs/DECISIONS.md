# Engineering and Business Rule Decisions

This document separates confirmed requirements (`Accepted`) and deferred items (`Deferred`).

---

## DEC-001: Reschedule Notice Window and Monthly Limit
- **Context:** `faqs.json` `F017` (`2026-09-01`) states sessions need 12 hours' notice and at most 3 reschedules per month. `sessions.json` has no historical reschedule count, so the monthly limit tracks reschedules in the active run (`actions_log.jsonl`).
- **Decision:** Require `status == "scheduled"`, `session.start > meta.now`, `session.start - meta.now >= 12h` (blocks `S007` at 1.5h), `new_datetime > meta.now` with an explicit timezone offset, and at most 3 reschedules per student per calendar month in the active run. Allow repeated rescheduling of an already-rescheduled session if it still meets all rules.
- **Reasoning:** Enforces the latest FAQ policy (`F017`) while respecting that `sessions.json` has no historical reschedule counters.
- **Consequences:** `S007` is rejected (`invalid_request`), and a 4th reschedule in the same month during an active run is rejected (`invalid_request`).
- **Status:** Accepted

## DEC-002: Classification of Stale (`S006`) and Cancelled (`S009`) Sessions
- **Context:** `S006` is in the past relative to `meta.now` (`2026-12-15` < `2026-12-21`) but has `status: "scheduled"`. `S009` is in the future (`2026-12-23`) but has `status: "cancelled"`.
- **Decision:** `list_sessions(status="upcoming")` returns sessions with `start > meta.now` and `status == "scheduled"`. `list_sessions(status="past")` returns sessions with `start <= meta.now`. Omitted `status` returns all sessions for the student.
- **Reasoning:** A cancelled session is not upcoming, and a past session (`S006`) is no longer upcoming even if its status label is stale.
- **Consequences:** `S006` appears under `past` (not `upcoming`), and `S009` appears only when `status` is omitted.
- **Status:** Accepted

## DEC-003: Missing Roadmap for Authorized Student (`ST015`)
- **Context:** `ST015` is an `active` student in `students.json` with no entry in `roadmaps.json`.
- **Decision:** After confirming the caller is authorized for `ST015`, `get_roadmap` returns `not_found` (never `forbidden`).
- **Reasoning:** `ST015` is in the caller's authorized scope, so `forbidden` would be false. `not_found` accurately reports the missing subordinate roadmap record.
- **Consequences:** Authorized callers see `not_found`, while unauthorized callers still receive `forbidden` (see `DEC-010`).
- **Status:** Accepted

## DEC-004: Paused Student Access (`ST013`)
- **Context:** `ST013` has `status: "paused"` in `students.json`, with 3 completed sessions, a roadmap, and progress logs.
- **Decision:** Allow authorized read tools (`list_students`, `get_roadmap`, `list_sessions`, `get_progress`) and support tools (`escalate_to_coach`, `log_feedback`) for `ST013`.
- **Reasoning:** `ASSIGNMENT.md` does not restrict `paused` students from reading their records or contacting their coach.
- **Consequences:** Paused families keep access to their history and support tools.
- **Status:** Accepted

## DEC-005: Duplicate Session IDs (`S057`)
- **Context:** `sessions.json` contains two identical records with `session_id: "S057"` (`ST012`, `completed`).
- **Decision:**
  - **Identical duplicates:** Deduplicate identical `session_id` records in memory on load (keep one copy, log a warning, never modify `data/sessions.json`).
  - **Conflicting duplicates:** Never silently pick one. Flag conflicting duplicates in memory.
  - **Session listing (`list_sessions`):** Identical duplicates appear once.
  - **Session rescheduling (`reschedule_session`):** Identical duplicates resolve to the single deduplicated record (`S057` is `completed`, so rescheduling returns `invalid_request`). Conflicting duplicates must return `needs_clarification` and refuse mutation.
- **Reasoning:** Prevents duplicate rows in `list_sessions` while preserving `data/` and preventing silent data corruption on conflicting IDs.
- **Consequences:** `ST012` sees `S057` once in `list_sessions`; any conflicting duplicate ID safely triggers `needs_clarification`.
- **Status:** Accepted

## DEC-006: Coach Calling `escalate_to_coach`
- **Context:** `escalate_to_coach` creates a task for the student's assigned coach (`coach_id`).
- **Decision:** Allow `teen` and `parent` callers linked to `student_id`. Deny `coach` callers with `forbidden`.
- **Reasoning:** The tool escalates a student issue *to the student's coach*. A coach cannot escalate to themselves.
- **Consequences:** Only teens and parents can create coach escalation tasks.
- **Status:** Accepted

## DEC-007: Coach Access to Internal FAQs (`F020`, `F021`)
- **Context:** `faqs.json` marks `F020` and `F021` with `audience: "internal"`. `sample_calls.json` notes that `search_faqs` must omit entries the caller should not get.
- **Decision:** Exclude `audience == "internal"` for `teen` and `parent` callers. Allow `audience == "internal"` for `coach` callers.
- **Reasoning:** `F020` (coach retention discount) and `F021` (escalation SLA) are written specifically for coaches.
- **Consequences:** Teens and parents never see internal policies; coaches can search them.
- **Status:** Accepted

## DEC-008: Coach Calling `log_feedback`
- **Context:** `ASSIGNMENT.md` describes `log_feedback` as recording feedback or a complaint.
- **Decision:** Allow `teen`, `parent`, and `coach` callers when linked to `student_id`.
- **Reasoning:** Coaches may record feedback or complaints shared by families during check-ins.
- **Consequences:** All three roles can log feedback for their linked students.
- **Status:** Accepted

## DEC-009: Direct Scheduling Conflicts on `reschedule_session`
- **Context:** `sessions.json` records `student_id`, `mentor_id`, `start`, and `duration_min` (45 min), but no mentor availability calendar exists.
- **Decision:** Do not implement overlap or mentor-availability checks. Never invent mentor working hours.
- **Reasoning:** Neither `ASSIGNMENT.md` nor `faqs.json` defines overlap-rejection rules or mentor calendars.
- **Consequences:** Overlap checks are not enforced.
- **Status:** Deferred

## DEC-010: Privacy-Preserving Authorization (No ID Enumeration)
- **Context:** Returning `not_found` for nonexistent `student_id` (`ST999`) while returning `forbidden` for an existing unrelated `student_id` (`ST002`) lets a caller enumerate which student or session IDs exist.
- **Decision:** Authorize against the caller's own scope first:
  1. Validate caller identity (`caller_id` + `role`) → `forbidden` if invalid.
  2. For `student_id`-scoped tools, check if `args.student_id` is in the caller's authorized student set. If not, **always return `forbidden`**, whether `args.student_id` exists in `students.json` or not.
  3. For `reschedule_session`, check if `args.session_id` belongs to a student in the caller's authorized student set. If not, **always return `forbidden`**, whether `args.session_id` exists in `sessions.json` or not.
  4. Only after authorization passes, check subordinate data (for example, `not_found` when authorized `ST015` has no roadmap).
- **Reasoning:** Prevents callers from probing or enumerating unrelated student IDs or session IDs while keeping data-absence reporting accurate for authorized students.
- **Consequences:** Unrelated IDs and nonexistent target IDs both return `forbidden` to unauthorized callers; `not_found` is returned only when an authorized student lacks a subordinate record (such as `ST015`'s roadmap).
- **Status:** Accepted

## DEC-011: Valid `escalate_to_coach` Reasons
- **Context:** `sample_calls.json` shows `reason: "mentor_change"`, while `ASSIGNMENT.md` does not list an enum.
- **Decision:** Require `reason` to be a non-empty string rather than a fixed enum.
- **Reasoning:** Restricting `reason` to an unconfirmed enum could reject valid test cases.
- **Consequences:** Any non-empty `reason` string is accepted.
- **Status:** Accepted

See [TOOL_CONTRACT.md](TOOL_CONTRACT.md) and [PERMISSIONS.md](PERMISSIONS.md) for full details.
