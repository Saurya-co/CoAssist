"""Plan mode: syllabus -> weekly study schedule that adapts to quiz performance.

The schedule is deliberately simple and deterministic: each syllabus topic gets
a learning session in its week plus spaced review slots (day +2, +7, +21).
Weak topics (low mastery in the student profile) get extra remediation slots
and earlier review, so the plan reacts to how the student actually performs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

__all__ = ["parse_syllabus", "build_schedule", "adapt_schedule", "PlanEntry"]

_WEEK = re.compile(r"^\s*(?:week\s*)?(\d{1,2})\s*[\.\)\:\-–—]\s+(.*)$", re.IGNORECASE)
_WEEK_ONLY = re.compile(r"^\s*week\s*(\d{1,2})\s*[:\.\-–—]?\s*(.*)$", re.IGNORECASE)
_BULLET = re.compile(r"^\s*[-*•]\s+(.*)$")
_TOPIC_LABEL = re.compile(r"^\s*(?:topic|chapter|module|unit)\s*[:\-–—]\s*(.+)$", re.IGNORECASE)

REVIEW_OFFSETS = (2, 7, 21)  # days after the learning session
WEAK_REVIEW_OFFSETS = (1, 3, 10)


@dataclass
class PlanEntry:
    week: int
    day_offset: int
    topic: str
    focus: str
    due_date: str
    done: bool = False

    def as_dict(self) -> dict:
        return {
            "week": self.week,
            "day_offset": self.day_offset,
            "topic": self.topic,
            "focus": self.focus,
            "due_date": self.due_date,
            "done": self.done,
        }


def _clean_topic(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" .:-–—")
    return text[:120]


def parse_syllabus(text: str) -> list[dict]:
    """Parse a syllabus into ordered topics.

    Recognizes "Week 3: Topic", "3. Topic", "Chapter 2 - Topic", bullets and
    bare lines. Unnumbered lines keep their order and get sequential weeks.
    When the syllabus has an explicit week structure, unnumbered lines (course
    titles, notes) are treated as headers and skipped; otherwise every line
    becomes a topic.
    """
    topics: list[dict] = []
    current_week = 0
    saw_numbered = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        bullet = _BULLET.match(line)
        if bullet:
            line = bullet.group(1)
        label = _TOPIC_LABEL.match(line)
        if label:
            line = label.group(1)
        week_match = _WEEK_ONLY.match(line)
        if week_match:
            saw_numbered = True
            current_week = int(week_match.group(1))
            rest = week_match.group(2).strip()
            if rest:
                topics.append({"week": current_week, "topic": _clean_topic(rest)})
            continue
        num_match = _WEEK.match(line)
        if num_match:
            saw_numbered = True
            current_week = int(num_match.group(1))
            topics.append({"week": current_week, "topic": _clean_topic(num_match.group(2))})
            continue
        if not _clean_topic(line):
            continue
        current_week += 1
        topics.append(
            {"week": current_week, "topic": _clean_topic(line), "numbered": False}
        )
    if saw_numbered:
        topics = [t for t in topics if t.get("numbered", True)]
    for topic in topics:
        topic.pop("numbered", None)
    return topics


def _week_day(week: int, day_offset: int) -> int:
    return (max(1, int(week)) - 1) * 7 + int(day_offset)


def build_schedule(
    topics: list[dict],
    start: date | None = None,
    weak_topics: list[str] | None = None,
) -> list[PlanEntry]:
    """Build a spaced-repetition schedule from parsed syllabus topics."""
    start = start or date.today()
    weak = {w.strip().lower() for w in (weak_topics or [])}
    entries: list[PlanEntry] = []
    for item in topics:
        topic = _clean_topic(str(item.get("topic", "")))
        if not topic:
            continue
        week = int(item.get("week") or (entries[-1].week + 1 if entries else 1))
        is_weak = topic.lower() in weak
        base_day = _week_day(week, 0)
        entries.append(
            PlanEntry(
                week=week,
                day_offset=0,
                topic=topic,
                focus="learn + verify (quiz after)",
                due_date=(start + timedelta(days=base_day)).isoformat(),
            )
        )
        offsets = WEAK_REVIEW_OFFSETS if is_weak else REVIEW_OFFSETS
        for offset in offsets:
            day = base_day + offset
            entries.append(
                PlanEntry(
                    week=day // 7 + 1,
                    day_offset=day % 7,
                    topic=topic,
                    focus="remediate (weak topic)" if is_weak else "review + self-quiz",
                    due_date=(start + timedelta(days=day)).isoformat(),
                )
            )
    entries.sort(key=lambda e: (e.week, e.day_offset, e.topic))
    return entries


def adapt_schedule(
    entries: list[dict],
    weak_topics: list[str],
    start: date | None = None,
) -> list[PlanEntry]:
    """Re-plan with extra remediation slots for weak topics."""
    start = start or date.today()
    weak = {w.strip().lower() for w in weak_topics or []}
    parsed = [
        {"week": int(e.get("week", 1)), "topic": str(e.get("topic", "")), "focus": str(e.get("focus", ""))}
        for e in entries
    ]
    primary = []
    seen = set()
    for entry in parsed:
        key = (entry["week"], entry["topic"].lower())
        if key in seen:
            continue
        seen.add(key)
        primary.append(entry)
    base = build_schedule(primary, start=start, weak_topics=list(weak))
    for entry in base:
        if entry.topic.lower() in weak and entry.focus.startswith("learn"):
            entry.focus = "learn + remediate (weak topic)"
    return base
