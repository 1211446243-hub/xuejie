from __future__ import annotations

import re

_PATTERN = re.compile(r"\{\{([a-z_]+)\}\}")


def render_skill(skill_text: str, values: dict[str, str]) -> str:
    return _PATTERN.sub(lambda match: values.get(match.group(1), ""), skill_text)


def build_prompt(
    skill_text: str,
    *,
    stage: str,
    grade: str,
    subject: str,
    topic: str,
    count: int,
    difficulty: str,
    types: list[str],
    notes: str,
    audience: str,
    exam_type: str = "",
) -> str:
    note_text = notes.strip()
    if stage == "自定义":
        note_text = f"对象说明：{audience.strip()}\n{note_text}".strip()
    values = {
        "stage": stage,
        "grade": grade.strip(),
        "subject": subject.strip(),
        "topic": topic.strip(),
        "count": str(count),
        "difficulty": difficulty,
        "types": "、".join(types),
        "notes": note_text,
        "exam_type": exam_type.strip(),
    }
    return render_skill(skill_text, values)
