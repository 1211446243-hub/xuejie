from __future__ import annotations

import json

from sqlalchemy.orm import Session

from xuejie.config import Settings
from xuejie.model_proxy.client import ChannelError, ModelError, call_model
from xuejie.practice.paper import PaperError, extract_json_object

RULE_NOTE = "本次为规则初判，详评未完成。"
_PUNCTUATION = " \t\r\n\u3000，。．.、；;：:（）()【】[]"


class GradeError(Exception):
    pass


def compact(text: str) -> str:
    return "".join(text.strip().lower().split())


def normalize(text: str) -> str:
    value = compact(text)
    for char in _PUNCTUATION:
        value = value.replace(char, "")
    return value


def texts_match(user: str, candidates: list[str]) -> bool:
    left = compact(user)
    left_plain = normalize(user)
    if not left:
        return False
    for raw in candidates:
        if not raw.strip():
            continue
        if compact(raw) == left or normalize(raw) == left_plain:
            return True
    return False


def contains_match(user: str, candidates: list[str]) -> bool:
    left = normalize(user)
    if not left:
        return False
    for raw in candidates:
        right = normalize(raw)
        if not right:
            continue
        if left == right:
            return True
        short, long = (left, right) if len(left) <= len(right) else (right, left)
        if len(short) >= 2 and short in long and len(short) / len(long) >= 0.5:
            return True
    return False


def _base_item(question: dict, user_answer: str, *, correct: bool, score: float, comment: str, judgement: str) -> dict:
    return {
        "id": question["id"],
        "type": question["type"],
        "difficulty": question["difficulty"],
        "knowledge_point": question.get("knowledge_point") or "",
        "stem": question["stem"],
        "options": question["options"],
        "user_answer": user_answer,
        "answer": question["answer"],
        "accepted_answers": question["accepted_answers"],
        "explanation": question["explanation"],
        "rubric": question["rubric"],
        "correct": correct,
        "score": score,
        "max_score": 1,
        "comment": comment,
        "judgement": judgement,
    }


def grade_exact(question: dict, user_answer: str) -> dict:
    if question["type"] == "single_choice":
        letter = user_answer.strip().upper()[:1]
        correct = letter in {"A", "B", "C", "D"} and letter == question["answer"]
        shown = letter if letter in {"A", "B", "C", "D"} else user_answer.strip()
        return _base_item(question, shown, correct=correct, score=1 if correct else 0, comment="", judgement="exact")
    correct = texts_match(user_answer, [question["answer"], *question["accepted_answers"]])
    return _base_item(
        question,
        user_answer.strip(),
        correct=correct,
        score=1 if correct else 0,
        comment="",
        judgement="exact",
    )


def grade_rule_short(question: dict, user_answer: str) -> dict:
    correct = contains_match(user_answer, [question["answer"], *question["accepted_answers"]])
    return _base_item(
        question,
        user_answer.strip(),
        correct=correct,
        score=1 if correct else 0,
        comment=RULE_NOTE,
        judgement="rule",
    )


def grade_model_short(question: dict, user_answer: str, score: float, comment: str) -> dict:
    bounded = round(max(0.0, min(1.0, score)), 2)
    text = comment.strip()[:200] or "已完成简要评分。"
    return _base_item(
        question,
        user_answer.strip(),
        correct=bounded >= 0.6,
        score=bounded,
        comment=text,
        judgement="model",
    )


def parse_grade(raw: str) -> dict[int, dict]:
    data = extract_json_object(raw)
    items = data.get("items")
    if not isinstance(items, list) or not items:
        raise GradeError("empty")
    found: dict[int, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        qid = item.get("id")
        if isinstance(qid, str) and qid.isdigit():
            qid = int(qid)
        if not isinstance(qid, int):
            continue
        try:
            score = float(item.get("score"))
        except (TypeError, ValueError):
            continue
        found[qid] = {"score": score, "comment": str(item.get("comment") or "")}
    if not found:
        raise GradeError("unusable")
    return found


async def grade_submission(
    db: Session,
    settings: Settings,
    user_id: int,
    questions: list[dict],
    answers: dict[int, str],
) -> dict:
    shorts = [question for question in questions if question["type"] == "short_answer"]
    parsed: dict[int, dict] = {}
    detail_note = ""
    if shorts:
        payload = {
            "questions": [
                {
                    "id": question["id"],
                    "stem": question["stem"],
                    "answer": question["answer"],
                    "accepted_answers": question["accepted_answers"],
                    "rubric": question["rubric"],
                    "student": answers.get(question["id"], "")[:2000],
                }
                for question in shorts
            ]
        }
        messages = [
            {
                "role": "system",
                "content": (
                    "你是学阶的简答题评分助手。根据每题的参考答案、可接受写法和评分要点，对学生作答给出简要评分。"
                    "只输出一个 JSON 对象，不要 Markdown。格式："
                    '{"items":[{"id":1,"score":0.8,"passed":true,"comment":"一句话评语"}]}。'
                    "score 为 0 到 1 之间的小数。评语用简体中文，不超过 80 字。"
                ),
            },
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]
        try:
            call = await call_model(
                db,
                settings,
                user_id,
                messages,
                purpose="grade",
                temperature=0.2,
                max_tokens=2048,
                timeout=90,
            )
            parsed = parse_grade(call.text)
            call.charge(db)
        except (ChannelError, ModelError, GradeError, PaperError):
            parsed = {}
            detail_note = RULE_NOTE

    items = []
    used_rule = bool(shorts) and not parsed
    for question in questions:
        user_answer = answers.get(question["id"], "")
        if question["type"] != "short_answer":
            items.append(grade_exact(question, user_answer))
            continue
        got = parsed.get(question["id"])
        if got is None:
            used_rule = True
            items.append(grade_rule_short(question, user_answer))
        else:
            items.append(grade_model_short(question, user_answer, got["score"], got["comment"]))
    if used_rule:
        detail_note = RULE_NOTE

    score = round(sum(item["score"] for item in items), 2)
    total = float(len(items))
    return {
        "score": score,
        "total": total,
        "ratio": round(score / total, 4) if total else 0,
        "detail_note": detail_note,
        "items": items,
    }
