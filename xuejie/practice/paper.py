from __future__ import annotations

import json
import re

TYPE_TO_CODE = {
    "单选题": "single_choice",
    "填空题": "fill_blank",
    "简答题": "short_answer",
}
CODE_TO_TYPE = {value: key for key, value in TYPE_TO_CODE.items()}
QUESTION_DIFFICULTIES = {"易", "中", "难"}


class PaperError(Exception):
    def __init__(self, message: str):
        self.message = message


def extract_json_object(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, count=1, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise PaperError("模型没有返回可解析的题目。请重试，或更换模型后再试。")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise PaperError("模型返回的内容不是有效 JSON。请重试。") from exc
    if not isinstance(data, dict):
        raise PaperError("模型返回的格式不正确。请重试。")
    return data


def _options(raw, index: int) -> list[dict]:
    if not isinstance(raw, list) or len(raw) != 4:
        raise PaperError(f"第 {index} 题需要四个选项。")
    expected = ["A", "B", "C", "D"]
    normalized = []
    for pos, opt in enumerate(raw):
        if isinstance(opt, str):
            key, text = expected[pos], opt
        elif isinstance(opt, dict):
            key = str(opt.get("key") or expected[pos]).strip().upper()[:1]
            text = opt.get("text")
        else:
            raise PaperError(f"第 {index} 题的选项格式不正确。")
        if key != expected[pos]:
            raise PaperError(f"第 {index} 题的选项应为 A、B、C、D。")
        if not isinstance(text, str) or not text.strip():
            raise PaperError(f"第 {index} 题有空选项。")
        normalized.append({"key": key, "text": text.strip()})
    return normalized


def _string_list(value, index: int, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PaperError(f"第 {index} 题的{label}格式不正确。")
    return [item.strip() for item in value if item.strip()]


def validate_paper(data: dict, *, count: int, allowed_types: set[str]) -> dict:
    if data.get("ok") is False:
        error = data.get("error") or "现在不能按这个范围出题。"
        if not isinstance(error, str) or not error.strip():
            error = "现在不能按这个范围出题。"
        raise PaperError(error.strip())
    if data.get("ok") is not True:
        raise PaperError("模型没有返回成功标记。请重试。")
    questions = data.get("questions")
    if not isinstance(questions, list):
        raise PaperError("模型没有返回题目列表。请重试。")
    if len(questions) != count:
        raise PaperError(f"模型返回了 {len(questions)} 题，与要求的 {count} 题不一致。请重试。")

    normalized: list[dict] = []
    for index, item in enumerate(questions, start=1):
        if not isinstance(item, dict):
            raise PaperError(f"第 {index} 题格式不正确。")
        qtype = item.get("type")
        if isinstance(qtype, str) and qtype in TYPE_TO_CODE:
            qtype = TYPE_TO_CODE[qtype]
        if qtype not in CODE_TO_TYPE:
            raise PaperError(f"第 {index} 题的题型无法识别。")
        if allowed_types and qtype not in allowed_types:
            raise PaperError("题目类型与所选不一致。请重试。")
        difficulty = item.get("difficulty")
        if difficulty not in QUESTION_DIFFICULTIES:
            raise PaperError(f"第 {index} 题的难度标记不正确。")
        stem = item.get("stem")
        if not isinstance(stem, str) or not stem.strip():
            raise PaperError(f"第 {index} 题缺少题干。")
        if len(stem) > 5000:
            raise PaperError(f"第 {index} 题题干过长。")
        qid = item.get("id", index)
        if isinstance(qid, str) and qid.isdigit():
            qid = int(qid)
        if not isinstance(qid, int):
            raise PaperError(f"第 {index} 题编号不正确。")
        explanation = item.get("explanation")
        if not isinstance(explanation, str) or not explanation.strip():
            raise PaperError(f"第 {index} 题缺少解析。")
        answer = item.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise PaperError(f"第 {index} 题缺少答案。")
        accepted = _string_list(item.get("accepted_answers"), index, "可接受答案")
        rubric = item.get("rubric") or ""
        if not isinstance(rubric, str):
            raise PaperError(f"第 {index} 题的评分要点格式不正确。")
        if qtype == "single_choice":
            options = _options(item.get("options"), index)
            letter = answer.strip().upper()[:1]
            if letter not in {opt["key"] for opt in options}:
                raise PaperError(f"第 {index} 题的正确答案不在选项中。")
            answer = letter
            rubric = ""
        else:
            options = []
            answer = answer.strip()
            if qtype == "short_answer" and not rubric.strip():
                raise PaperError(f"第 {index} 题是简答题，但缺少评分要点。")
        knowledge = item.get("knowledge_point") if isinstance(item.get("knowledge_point"), str) else ""
        source = item.get("source")
        if source not in {"general_curriculum", "provided_material"}:
            source = "general_curriculum"
        normalized.append(
            {
                "id": qid,
                "type": qtype,
                "difficulty": difficulty,
                "knowledge_point": knowledge.strip(),
                "stem": stem.strip(),
                "options": options,
                "answer": answer,
                "accepted_answers": accepted,
                "explanation": explanation.strip(),
                "rubric": rubric.strip(),
                "source": source,
            }
        )

    normalized.sort(key=lambda question: question["id"])
    if [question["id"] for question in normalized] != list(range(1, count + 1)):
        raise PaperError("题目编号不连续。请重试。")

    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    points = meta.get("knowledge_points") if isinstance(meta.get("knowledge_points"), list) else []
    assumptions = meta.get("assumptions") if isinstance(meta.get("assumptions"), list) else []
    return {
        "meta": {
            "knowledge_points": [str(item).strip() for item in points if str(item).strip()][:12],
            "assumptions": [str(item).strip() for item in assumptions if str(item).strip()][:8],
        },
        "questions": normalized,
    }


def public_questions(questions: list[dict]) -> list[dict]:
    return [
        {
            "id": question["id"],
            "type": question["type"],
            "difficulty": question["difficulty"],
            "stem": question["stem"],
            "options": [{"key": option["key"], "text": option["text"]} for option in question["options"]],
        }
        for question in questions
    ]
