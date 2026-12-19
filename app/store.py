"""In-memory DataStore for read-only JSON datasets, normalization, indexes, and action logs."""

from collections import defaultdict
from datetime import date, datetime
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BASE_DIR / "data"
DEFAULT_ACTIONS_LOG = BASE_DIR / "actions_log.jsonl"

REQUIRED_FILES = (
    "students.json",
    "parents.json",
    "coaches.json",
    "roadmaps.json",
    "sessions.json",
    "progress_logs.json",
    "faqs.json",
    "meta.json",
)


def parse_flexible_date(raw: str) -> date:
    """Parse YYYY-MM-DD or DD/MM/YYYY date strings into a date object."""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format: {raw!r}")


def parse_aware_datetime(raw: str) -> datetime:
    """Parse an ISO-8601 datetime string and require an explicit timezone."""
    dt = datetime.fromisoformat(raw.strip())
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"Timezone-naive datetime is not allowed: {raw!r}")
    return dt


class DataStore:
    """Holds normalized in-memory datasets, relationship indexes, and action counters."""

    def __init__(
        self,
        data_dir: Path = DEFAULT_DATA_DIR,
        actions_log_path: Path = DEFAULT_ACTIONS_LOG,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.actions_log_path = Path(actions_log_path)

        self.meta: dict[str, Any] = {}
        self.now: datetime = datetime.min
        self.students_by_id: dict[str, dict[str, Any]] = {}
        self.parents_by_id: dict[str, dict[str, Any]] = {}
        self.coaches_by_id: dict[str, dict[str, Any]] = {}
        self.parent_to_students: dict[str, set[str]] = {}
        self.coach_to_students: dict[str, set[str]] = {}
        self.roadmaps_by_student: dict[str, dict[str, Any]] = {}
        self.sessions_by_id: dict[str, dict[str, Any]] = {}
        self.sessions_by_student: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.conflicting_session_ids: set[str] = set()
        self.progress_logs_by_student: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.faqs: list[dict[str, Any]] = []

        self.task_counter: int = 0
        self.feedback_counter: int = 0
        self.reschedule_counts: dict[tuple[str, str], int] = defaultdict(int)

        self.load()

    def _read_json(self, filename: str) -> Any:
        path = self.data_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Required dataset file is missing: {path}")
        try:
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Malformed JSON in {path}: {exc}") from exc

    def load(self) -> None:
        """Load and normalize all required JSON datasets into memory."""
        raw = {name: self._read_json(name) for name in REQUIRED_FILES}

        meta = raw["meta.json"]
        if not isinstance(meta, dict) or "now" not in meta:
            raise ValueError("meta.json must be an object containing 'now'")
        self.meta = dict(meta)
        self.now = parse_aware_datetime(meta["now"])

        self.students_by_id = {s["student_id"]: dict(s) for s in raw["students.json"]}
        self.parents_by_id = {p["parent_id"]: dict(p) for p in raw["parents.json"]}
        self.coaches_by_id = {c["coach_id"]: dict(c) for c in raw["coaches.json"]}

        # Build relationship indexes from both directions
        self.parent_to_students = {pid: set(p.get("student_ids", [])) for pid, p in self.parents_by_id.items()}
        for sid, s in self.students_by_id.items():
            for pid in s.get("parent_ids", []):
                if pid in self.parent_to_students:
                    self.parent_to_students[pid].add(sid)

        self.coach_to_students = {cid: set(c.get("student_ids", [])) for cid, c in self.coaches_by_id.items()}
        for sid, s in self.students_by_id.items():
            cid = s.get("coach_id")
            if cid and cid in self.coach_to_students:
                self.coach_to_students[cid].add(sid)

        self.roadmaps_by_student = {r["student_id"]: dict(r) for r in raw["roadmaps.json"]}

        # Normalize and deduplicate sessions (DEC-005)
        self.sessions_by_id = {}
        self.sessions_by_student = defaultdict(list)
        self.conflicting_session_ids = set()

        for item in raw["sessions.json"]:
            rec = dict(item)
            sid = rec["session_id"]
            start_dt = parse_aware_datetime(rec["start"])
            rec["_start_dt"] = start_dt

            if sid in self.sessions_by_id:
                existing = {k: v for k, v in self.sessions_by_id[sid].items() if k != "_start_dt"}
                incoming = {k: v for k, v in rec.items() if k != "_start_dt"}
                if existing == incoming:
                    logger.warning("Duplicate identical session_id %s deduplicated in memory.", sid)
                    continue
                logger.warning("Conflicting duplicate session_id %s detected.", sid)
                self.conflicting_session_ids.add(sid)
                self.sessions_by_student[rec["student_id"]].append(rec)
                continue

            self.sessions_by_id[sid] = rec
            self.sessions_by_student[rec["student_id"]].append(rec)

        # Normalize progress logs (uppercase student_id, YYYY-MM-DD date)
        self.progress_logs_by_student = defaultdict(list)
        for item in raw["progress_logs.json"]:
            rec = dict(item)
            norm_sid = rec["student_id"].strip().upper()
            parsed_d = parse_flexible_date(rec["date"])
            rec["student_id"] = norm_sid
            rec["date"] = parsed_d.isoformat()
            rec["_date_obj"] = parsed_d
            self.progress_logs_by_student[norm_sid].append(rec)

        self.faqs = [dict(f) for f in raw["faqs.json"]]

        # Seed monthly reschedule counts from actions_log.jsonl without replaying state
        self.reschedule_counts = defaultdict(int)
        if self.actions_log_path.is_file():
            for line in self.actions_log_path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    entry = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                if entry.get("tool") == "reschedule_session":
                    sid = entry.get("result", {}).get("student_id")
                    ts = entry.get("timestamp", "")
                    if sid and len(ts) >= 7:
                        self.reschedule_counts[(sid, ts[:7])] += 1

    def next_task_id(self) -> str:
        self.task_counter += 1
        return f"T-{self.task_counter:04d}"

    def next_feedback_id(self) -> str:
        self.feedback_counter += 1
        return f"FB-{self.feedback_counter:04d}"

    def append_action(self, entry: dict[str, Any]) -> None:
        """Write and flush one JSON line to actions_log.jsonl."""
        line = json.dumps(entry, ensure_ascii=False)
        with self.actions_log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()

    def reset(self) -> None:
        """Restore initial datasets, rebuild indexes, reset counters, and clear actions_log.jsonl."""
        self.load()
        self.task_counter = 0
        self.feedback_counter = 0
        self.reschedule_counts = defaultdict(int)
        if self.actions_log_path.exists():
            self.actions_log_path.write_text("", encoding="utf-8")
