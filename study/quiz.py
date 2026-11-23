"""Quiz generation from the student's own material, with SM-2 scheduling.

Flow:
1. `rag_search` retrieves passages for the topic (the agent does this).
2. The model writes multiple-choice items as JSON.
3. Each item is *grounding-checked*: the correct answer must share content
   words with the retrieved passages, otherwise the item is rejected.
4. Items are stored with SM-2 metadata (ease, interval, repetitions, due).
5. Attempts update both the SM-2 schedule and the topic mastery profile.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .profile import QuizItem, StudentProfile

__all__ = ["QuizManager", "parse_quiz_json", "ground_item", "QUIZ_JSON_SCHEMA"]

QUIZ_JSON_SCHEMA = """[
  {
    "question": "multiple-choice question",
    "choices": ["option A", "option B", "option C", "option D"],
    "answer_index": 0,
    "answer": "text of the correct option",
    "explanation": "why it is correct, with the supporting fact",
    "topic": "topic label",
    "citation": "[Book Title p.N]"
  }
]"""

_STOP = set(
    "a an the is are was were of to in on at for with and or if that this it its "
    "what which who how why when where does do did can could would should will "
    "be been being as by from not no yes true false value values result".split()
)


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 2}


def parse_quiz_json(text: str) -> list[dict]:
    """Extract the quiz JSON array from a model answer (tolerates prose/fences)."""
    if not text:
        return []
    candidate = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", candidate, re.DOTALL)
    if fence:
        candidate = fence.group(1).strip()
    start = candidate.find("[")
    end = candidate.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    blob = candidate[start : end + 1]
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        # tolerate trailing commas
        cleaned = re.sub(r",\s*([\]}])", r"\1", blob)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            return []
    if not isinstance(data, list):
        return []
    items = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        choices = entry.get("choices") or []
        if not isinstance(choices, list):
            choices = []
        try:
            answer_index = int(entry.get("answer_index", -1))
        except (TypeError, ValueError):
            answer_index = -1
        if not str(entry.get("question", "")).strip() or len(choices) < 2:
            continue
        if not (0 <= answer_index < len(choices)):
            # fall back to matching the answer text against the choices
            answer_text = str(entry.get("answer", "")).strip().lower()
            answer_index = next(
                (i for i, c in enumerate(choices) if str(c).strip().lower() == answer_text),
                -1,
            )
            if answer_index < 0:
                continue
        items.append(
            {
                "question": str(entry["question"]).strip(),
                "choices": [str(c).strip() for c in choices],
                "answer_index": answer_index,
                "answer": str(entry.get("answer") or choices[answer_index]).strip(),
                "explanation": str(entry.get("explanation", "")).strip(),
                "topic": str(entry.get("topic", "")).strip(),
                "citation": str(entry.get("citation", "")).strip(),
            }
        )
    return items


def ground_item(item: dict, passages: list[str]) -> tuple[bool, str]:
    """Check that the answer/explanation is supported by the retrieved passages."""
    if not passages:
        return False, "no retrieved passages to ground the item"
    blob = " ".join(passages).lower()
    words = _content_words(f"{item.get('answer', '')} {item.get('explanation', '')}")
    if not words:
        return False, "item has no answer content to ground"
    overlap = words & _content_words(blob)
    ratio = len(overlap) / len(words)
    if ratio < 0.5:
        return False, f"only {len(overlap)}/{len(words)} answer terms appear in the passages"
    return True, f"{len(overlap)} answer terms grounded"


@dataclass
class QuizManager:
    profile: StudentProfile
    service: object | None = None

    # ------------------------------------------------------------ generation

    def build_prompt(self, topic: str, count: int = 5) -> str:
        return (
            f"Generate {count} multiple-choice questions on '{topic}' using ONLY the "
            "passages returned by rag_search.\n"
            "Return ONLY a JSON array (no prose, no markdown fence) with this exact shape:\n"
            f"{QUIZ_JSON_SCHEMA}\n"
            "Rules: exactly 4 choices, exactly one correct, distractors plausible but "
            "wrong, explanation states the supporting fact, citation names a retrieved "
            "[Book Title p.N]. Do not invent facts that are absent from the passages."
        )

    def store_items(self, items: list[dict], topic: str, source: str = "") -> list[int]:
        ids = []
        for item in items:
            ids.append(
                self.profile.add_quiz_item(
                    topic=item.get("topic") or topic,
                    question=item["question"],
                    choices=item["choices"],
                    answer_index=item["answer_index"],
                    answer=item["answer"],
                    explanation=item.get("explanation", ""),
                    citation=item.get("citation", ""),
                    source=source,
                )
            )
        return ids

    def grade(self, item: QuizItem, response: str) -> tuple[bool, str]:
        """Grade a free-form response against the stored answer."""
        resp = response.strip().lower()
        if not resp:
            return False, "empty answer"
        letters = [chr(ord("a") + i) for i in range(len(item.choices))]
        if resp in letters:
            return resp == item.answer_letter.lower(), f"option {resp.upper()}"
        if resp.isdigit():
            idx = int(resp) - 1
            if 0 <= idx < len(item.choices):
                return idx == item.answer_index, f"option {idx + 1}"
        answer_words = _content_words(item.answer)
        response_words = _content_words(response)
        if answer_words and len(answer_words & response_words) / len(answer_words) >= 0.6:
            return True, "answer matches the expected content"
        return False, "does not match the expected answer"

    def quality_for(self, correct: bool, response: str = "") -> int:
        """Map a graded attempt to an SM-2 quality score (0..5)."""
        if correct:
            return 5 if response.strip() else 4
        return 2

    def record(self, item: QuizItem, response: str) -> tuple[bool, str, QuizItem]:
        correct, reason = self.grade(item, response)
        quality = self.quality_for(correct, response)
        updated = self.profile.record_quiz_attempt(item.id, correct, quality)
        return correct, reason, updated
