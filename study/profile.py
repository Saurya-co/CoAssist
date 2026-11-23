"""Student profile: topic mastery, quiz item scheduling (SM-2), study plan.

Lives in the same SQLite file as the study index (`data/study.db`) so the
whole student profile travels with the library. Mastery is an exponentially
weighted correctness score per topic; weak topics drive quiz targeting and
schedule adaptation.
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["StudentProfile", "QuizItem", "PlanEntry", "sm2_update"]

MASTERY_ALPHA = 0.3  # weight of the newest attempt


def sm2_update(
    ease: float, interval_days: float, repetitions: int, quality: int
) -> tuple[float, float, int]:
    """SuperMemo-2 update. quality: 0..5 (<3 = failed, resets repetitions)."""
    q = max(0, min(5, int(quality)))
    e = float(ease)
    if q >= 3:
        if repetitions == 0:
            interval = 1.0
        elif repetitions == 1:
            interval = 6.0
        else:
            interval = round(float(interval_days) * e, 4)
        reps = int(repetitions) + 1
    else:
        interval = 1.0
        reps = 0
    e = e + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    e = max(1.3, round(e, 4))
    return e, max(1.0, float(interval)), reps


@dataclass
class QuizItem:
    id: int
    topic: str
    question: str
    choices: list[str]
    answer_index: int
    answer: str
    explanation: str = ""
    citation: str = ""
    ease: float = 2.5
    interval_days: float = 0.0
    repetitions: int = 0
    due: float = 0.0
    source: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def answer_letter(self) -> str:
        return chr(ord("A") + self.answer_index) if 0 <= self.answer_index < 26 else "?"


@dataclass
class PlanEntry:
    week: int
    day_offset: int
    topic: str
    focus: str
    due_date: str
    done: bool = False


class StudentProfile:
    def __init__(self, db_path: Path):
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS topics (
                topic TEXT PRIMARY KEY,
                mastery REAL NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                correct INTEGER NOT NULL DEFAULT 0,
                last_seen REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS quiz_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                question TEXT NOT NULL,
                choices TEXT NOT NULL,
                answer_index INTEGER NOT NULL,
                answer TEXT NOT NULL,
                explanation TEXT NOT NULL DEFAULT '',
                citation TEXT NOT NULL DEFAULT '',
                ease REAL NOT NULL DEFAULT 2.5,
                interval_days REAL NOT NULL DEFAULT 0,
                repetitions INTEGER NOT NULL DEFAULT 0,
                due REAL NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                topic TEXT NOT NULL,
                correct INTEGER NOT NULL,
                quality INTEGER NOT NULL,
                answered_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS plan_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                week INTEGER NOT NULL,
                day_offset INTEGER NOT NULL,
                topic TEXT NOT NULL,
                focus TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL DEFAULT '',
                done INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );
            """
        )
        self._conn.commit()

    # ---------------------------------------------------------------- topics

    def record_attempt(self, topic: str, correct: bool, now: float | None = None) -> float:
        """Update topic mastery with the newest attempt; returns new mastery."""
        topic = topic.strip() or "general"
        now = now if now is not None else time.time()
        row = self._conn.execute(
            "SELECT mastery, attempts, correct FROM topics WHERE topic=?", (topic,)
        ).fetchone()
        mastery = float(row["mastery"]) if row else 0.0
        attempts = int(row["attempts"]) if row else 0
        new_mastery = (1 - MASTERY_ALPHA) * mastery + MASTERY_ALPHA * (1.0 if correct else 0.0)
        self._conn.execute(
            "INSERT INTO topics(topic, mastery, attempts, correct, last_seen) VALUES(?,?,?,?,?) "
            "ON CONFLICT(topic) DO UPDATE SET mastery=excluded.mastery, "
            "attempts=excluded.attempts, correct=excluded.correct, last_seen=excluded.last_seen",
            (topic, round(new_mastery, 6), attempts + 1, (int(row["correct"]) if row else 0) + int(correct), now),
        )
        self._conn.commit()
        return round(new_mastery, 6)

    def topics(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT topic, mastery, attempts, correct, last_seen FROM topics "
            "ORDER BY mastery ASC, attempts DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def mastery(self, topic: str) -> float:
        row = self._conn.execute(
            "SELECT mastery FROM topics WHERE topic=?", (topic,)
        ).fetchone()
        return float(row["mastery"]) if row else 0.0

    def weak_topics(self, limit: int = 5, threshold: float = 0.5) -> list[dict]:
        rows = [
            t
            for t in self.topics()
            if t["attempts"] > 0 and t["mastery"] < threshold
        ]
        return rows[:limit]

    # ------------------------------------------------------------ quiz items

    def add_quiz_item(
        self,
        *,
        topic: str,
        question: str,
        choices: list[str],
        answer_index: int,
        answer: str,
        explanation: str = "",
        citation: str = "",
        source: str = "",
        now: float | None = None,
    ) -> int:
        now = now if now is not None else time.time()
        cur = self._conn.execute(
            "INSERT INTO quiz_items(topic, question, choices, answer_index, answer, explanation,"
            " citation, ease, interval_days, repetitions, due, source, created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                topic,
                question,
                json.dumps(choices),
                int(answer_index),
                answer,
                explanation,
                citation,
                2.5,
                0.0,
                0,
                now,  # due immediately
                source,
                now,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def quiz_items(self, topic: str | None = None) -> list[QuizItem]:
        if topic:
            rows = self._conn.execute(
                "SELECT * FROM quiz_items WHERE topic=? ORDER BY id", (topic,)
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM quiz_items ORDER BY id").fetchall()
        return [self._row_to_item(r) for r in rows]

    def due_items(self, limit: int = 10, now: float | None = None, topic: str | None = None) -> list[QuizItem]:
        now = now if now is not None else time.time()
        if topic:
            rows = self._conn.execute(
                "SELECT * FROM quiz_items WHERE due<=? AND topic=? ORDER BY due LIMIT ?",
                (now, topic, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM quiz_items WHERE due<=? ORDER BY due LIMIT ?", (now, limit)
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def update_schedule(self, item_id: int, quality: int, now: float | None = None) -> QuizItem:
        now = now if now is not None else time.time()
        item = self.get_item(item_id)
        if item is None:
            raise ValueError(f"quiz item {item_id} not found")
        ease, interval, reps = sm2_update(item.ease, item.interval_days, item.repetitions, quality)
        due = now + interval * 86400
        self._conn.execute(
            "UPDATE quiz_items SET ease=?, interval_days=?, repetitions=?, due=? WHERE id=?",
            (ease, interval, reps, due, item_id),
        )
        self._conn.commit()
        updated = self.get_item(item_id)
        assert updated is not None
        return updated

    def record_quiz_attempt(
        self, item_id: int, correct: bool, quality: int, now: float | None = None
    ) -> QuizItem:
        now = now if now is not None else time.time()
        item = self.get_item(item_id)
        if item is None:
            raise ValueError(f"quiz item {item_id} not found")
        self._conn.execute(
            "INSERT INTO quiz_attempts(item_id, topic, correct, quality, answered_at) VALUES(?,?,?,?,?)",
            (item_id, item.topic, int(correct), int(quality), now),
        )
        self._conn.commit()
        self.record_attempt(item.topic, correct, now)
        return self.update_schedule(item_id, quality, now)

    def get_item(self, item_id: int) -> QuizItem | None:
        row = self._conn.execute("SELECT * FROM quiz_items WHERE id=?", (item_id,)).fetchone()
        return self._row_to_item(row) if row else None

    @staticmethod
    def _row_to_item(row) -> QuizItem:
        try:
            choices = json.loads(row["choices"])
        except (json.JSONDecodeError, TypeError):
            choices = []
        return QuizItem(
            id=int(row["id"]),
            topic=str(row["topic"]),
            question=str(row["question"]),
            choices=list(choices),
            answer_index=int(row["answer_index"]),
            answer=str(row["answer"]),
            explanation=str(row["explanation"]),
            citation=str(row["citation"]),
            ease=float(row["ease"]),
            interval_days=float(row["interval_days"]),
            repetitions=int(row["repetitions"]),
            due=float(row["due"]),
            source=str(row["source"]),
        )

    def quiz_stats(self) -> dict:
        total = int(self._conn.execute("SELECT COUNT(*) FROM quiz_items").fetchone()[0])
        attempts = int(self._conn.execute("SELECT COUNT(*) FROM quiz_attempts").fetchone()[0])
        correct = int(
            self._conn.execute(
                "SELECT COUNT(*) FROM quiz_attempts WHERE correct=1"
            ).fetchone()[0]
        )
        now = time.time()
        due = int(
            self._conn.execute(
                "SELECT COUNT(*) FROM quiz_items WHERE due<=?", (now,)
            ).fetchone()[0]
        )
        return {
            "items": total,
            "attempts": attempts,
            "correct": correct,
            "accuracy": round(correct / attempts, 4) if attempts else None,
            "due_now": due,
        }

    # ------------------------------------------------------------------ plan

    def save_plan(self, entries: list[dict]) -> int:
        now = time.time()
        with self._conn:
            self._conn.execute("DELETE FROM plan_entries")
            for entry in entries:
                self._conn.execute(
                    "INSERT INTO plan_entries(week, day_offset, topic, focus, due_date, done, created_at)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (
                        int(entry.get("week", 0)),
                        int(entry.get("day_offset", 0)),
                        str(entry.get("topic", "")),
                        str(entry.get("focus", "")),
                        str(entry.get("due_date", "")),
                        int(bool(entry.get("done", False))),
                        now,
                    ),
                )
        self._conn.commit()
        return len(entries)

    def load_plan(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT week, day_offset, topic, focus, due_date, done FROM plan_entries "
            "ORDER BY week, day_offset, id"
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self._conn.close()
