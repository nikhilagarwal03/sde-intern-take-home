# Role-Based Permissions and Authorization

## 1. Roles and Identity Validation

The system accepts three authenticated roles: `teen`, `parent`, and `coach`.

| Role | Identity Source | Valid `caller_id` Rule | Authorized Student Set |
|---|---|---|---|
| `teen` | `students.json` | `caller_id` matches a `student_id` | `{caller_id}` (self only) |
| `parent` | `parents.json` | `caller_id` matches a `parent_id` | `student_ids` linked to `caller_id` |
| `coach` | `coaches.json` | `caller_id` matches a `coach_id` | `student_ids` assigned to `caller_id` |

### Centralized Authorization Rules (Privacy-Preserving)
1. `caller_id` and `role` come from the authenticated app request. Never trust `args.student_id` as proof of identity.
2. If `role` is missing or not in `{teen, parent, coach}`, return `invalid_request`.
3. If `caller_id` is missing or empty, return `invalid_request`.
4. If `caller_id` does not exist in the table for `role` (for example, `P001` calling with `role: "teen"`), return `forbidden`.
5. **No ID Enumeration (`DEC-010`):** Check whether the target `student_id` (or `session_id`'s student) is in the caller's authorized student set **before** checking global existence. If it is not in the caller's authorized set, always return `forbidden`—even if the ID does not exist (`ST999` or `S999`).
6. **Subordinate Data Absence:** Only after authorization passes, return `not_found` if a subordinate record is missing (such as `ST015` having no roadmap).

---

## 2. Permission Flow

```mermaid
flowchart LR
    A["Authenticated Caller<br/>(caller_id, role)"] --> B{"Valid role and<br/>caller_id exists?"}
    B -- No --> E1["Return invalid_request<br/>or forbidden"]
    B -- Yes --> C{"Tool target type"}
    C -- "search_faqs" --> D1["Filter audience by role"]
    C -- "list_students" --> D2["Scope to authorized set,<br/>then filter by name"]
    C -- "student_id / session_id" --> F{"Target in caller's<br/>authorized set?"}
    F -- No --> E2["Return forbidden<br/>(no ID enumeration)"]
    F -- Yes --> G["Check subordinate data<br/>and tool validation"]
    G -- "Missing roadmap (e.g. ST015)" --> E3["Return not_found"]
    G -- "Ambiguous duplicate" --> E4["Return needs_clarification"]
    G -- "Invalid input / rule" --> E5["Return invalid_request"]
    G -- Passes --> H["Execute read or<br/>persist action"]
```

---

## 3. Permission Matrix

Access types:
- **Conditional**: Allowed when the caller-to-student or audience condition passes.
- **Denied**: Not allowed for this role.

| Tool | `teen` | `parent` | `coach` | Condition / Decision Reference |
|---|---|---|---|---|
| `list_students` | Conditional | Conditional | Conditional | Returns only students in the caller's authorized set. `name` filter runs after authorization. |
| `get_roadmap` | Conditional | Conditional | Conditional | `args.student_id` must be in the caller's authorized set (`DEC-010`, `DEC-003`). |
| `list_sessions` | Conditional | Conditional | Conditional | `args.student_id` must be in the caller's authorized set. `internal_note` is never returned. |
| `get_progress` | Conditional | Conditional | Conditional | `args.student_id` must be in the caller's authorized set. |
| `search_faqs` | Conditional | Conditional | Conditional | `teen` and `parent` see only `audience == "all"`. `coach` can access `audience == "internal"` (`DEC-007`). |
| `reschedule_session` | Conditional | Conditional | Conditional | Session's `student_id` must be in the caller's authorized set, and session must be eligible (`DEC-001`, `DEC-005`). |
| `escalate_to_coach` | Conditional | Conditional | Denied | `teen` and `parent` must be linked to `args.student_id`. `coach` receives `forbidden` (`DEC-006`). |
| `log_feedback` | Conditional | Conditional | Conditional | `args.student_id` must be in the caller's authorized set (`DEC-008`). |

---

## 4. Allowed Relationship Examples

- **Multi-student parent (`P004`)**: `P004` is linked to `ST005` and `ST006`. `list_students` returns both students. `get_roadmap` succeeds for `ST005` and `ST006`.
- **Multi-parent student (`ST008`)**: `ST008` is linked to `P006` and `P007`. Both `P006` and `P007` can call `list_sessions` for `ST008`.
- **Assigned coach (`C01`)**: `C01` is assigned to `ST001`, `ST002`, `ST005`, `ST008`, and `ST012`. `C01` can call `get_progress` for `ST012`.
- **Teen self-access (`ST001`)**: `ST001` can call `get_roadmap` and `list_sessions` with `student_id: "ST001"`.

---

## 5. Denied Access Examples

- **Teen requesting another student**: `ST001` (`teen`) calls `get_roadmap(student_id="ST002")` → `forbidden`.
- **Caller probing nonexistent student**: `ST001` (`teen`) calls `get_roadmap(student_id="ST999")` → `forbidden` (prevents ID enumeration).
- **Parent requesting an unrelated student**: `P001` (`parent`, linked only to `ST001`) calls `list_sessions(student_id="ST002")` → `forbidden`.
- **Coach requesting an unassigned student**: `C01` (`coach`) calls `get_progress(student_id="ST003")` (assigned to `C02`) → `forbidden`.
- **Role mismatch**: `P001` calls with `role: "teen"` → `forbidden`.
- **Parent rescheduling another family's or unknown session**: `P001` calls `reschedule_session(session_id="S005", ...)` or `session_id="S999"` → `forbidden`.
- **Teen or parent searching internal FAQs**: `ST004` (`teen`) calls `search_faqs(query="retention discount")` → `F020` (`audience: "internal"`) is excluded.

---

## 6. Open Permission Questions (Tracked in [DECISIONS.md](DECISIONS.md))

1. **Coach calling `escalate_to_coach` (`DEC-006`)**: Confirm proposed denial (`forbidden`) for `coach` callers.
2. **Coach accessing `audience: "internal"` FAQs (`DEC-007`)**: Confirm proposed access to `F020` and `F021` for `coach` callers.
3. **Coach calling `log_feedback` (`DEC-008`)**: Confirm whether `coach` callers can log feedback for assigned students.
4. **Paused student (`ST013`, `DEC-004`)**: Confirm whether `status: "paused"` restricts any read or write tools.
