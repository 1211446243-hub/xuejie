"""出一套的分批、校验、计分和换题。"""

from __future__ import annotations

import json
import re

from xuejie.practice.grading import RULE_NOTE, contains_match, texts_match
from xuejie.practice.paper import PaperError, extract_json_object
from xuejie.practice.skill import render_skill

PAPER_TYPES = {
    "single_choice",
    "multiple_choice",
    "fill_blank",
    "short_answer",
    "problem_solving",
    "cloze_choice",
    "banked_cloze",
    "writing",
    "true_false",
}
SUBJECTIVE = {"short_answer", "problem_solving", "writing"}
CHOICE = {"single_choice", "multiple_choice", "cloze_choice"}
_LEAK = ("答案是", "正确答案", "正确选项", "应选", "选A", "选B", "选C", "选D", "故选")


class BatchError(Exception):
    def __init__(self, message: str):
        self.message = message


def batch_spec(batch: dict, multiple_rule: str) -> str:
    ids = [str(item["id"]) for item in batch["items"]]
    lines = [
        f"大题名称：{batch['section']}",
        f"题号：{'、'.join(ids)}",
        "共享材料：" + ("是，本批题目使用同一篇材料" if batch.get("shared_material") else "否"),
    ]
    if batch.get("bank_size"):
        lines.append(f"选项池共 {batch['bank_size']} 项，含多余选项。")
    if batch.get("text_instead"):
        lines.append("作图小问本期改为文字作答，并在题干中标明。")
    if batch.get("writing_practice"):
        lines.append("这是写作练习，非正式阅卷。")
    lines.append("多选评分：" + _rule_text(multiple_rule))
    for item in batch["items"]:
        extra = "，作图改为文字作答" if item.get("text_instead") else ""
        lines.append(f"第 {item['id']} 题，题型 {item['type']}，满分 {item['max_score']}{extra}")
    return "\n".join(lines)


def _rule_text(rule: str) -> str:
    if rule == "cq_partial":
        return "全部选对得满分，选对但不全得部分分，有选错得 0 分。"
    if rule == "exact":
        return "全对才得分，少选、多选或错选不得分。"
    return "无错选时按选对比例四舍五入到整数分，有选错得 0 分。"


def fill_skill(skill: str, values: dict[str, str]) -> str:
    return render_skill(skill, values)


def previous_summary(questions: list[dict]) -> str:
    if not questions:
        return ""
    points = []
    letters = []
    for question in questions:
        point = question.get("knowledge_point") or ""
        if point and point not in points:
            points.append(point)
        answer = str(question.get("answer") or "")
        if answer and question.get("type") in CHOICE | {"banked_cloze"}:
            letters.append(f"{question['id']}:{answer}")
    return "已用知识点：" + "、".join(points[:12]) + "。已用选择答案：" + "、".join(letters[:20]) + "。不要重复换皮，也不要在后题写出这些答案。"


def accept_batch(data: dict, batch: dict, materials: list[dict]) -> tuple[list[dict], list[dict]]:
    if data.get("ok") is False:
        raise BatchError(str(data.get("error") or "这一批不能生成。"))
    if data.get("ok") is not True:
        raise BatchError("模型没有返回成功标记。")
    incoming = data.get("questions")
    if not isinstance(incoming, list):
        raise BatchError("模型没有返回这一批题目。")
    expected = {item["id"]: item for item in batch["items"]}
    if len(incoming) != len(expected):
        raise BatchError(f"这一批需要 {len(expected)} 题，模型返回了 {len(incoming)} 题。")
    new_materials = []
    for item in data.get("materials") or []:
        if isinstance(item, dict) and item.get("id") and item.get("text"):
            new_materials.append({"id": str(item["id"]), "title": str(item.get("title") or ""), "text": str(item["text"])})
    known = {item["id"] for item in materials} | {item["id"] for item in new_materials}
    normalized = []
    seen = set()
    for raw in incoming:
        if not isinstance(raw, dict):
            raise BatchError("题目格式不正确。")
        qid = raw.get("id")
        if isinstance(qid, str) and qid.isdigit():
            qid = int(qid)
        spec = expected.get(qid)
        if spec is None:
            raise BatchError("出现了本批范围之外的题号。")
        if qid in seen:
            raise BatchError(f"第 {qid} 题重复。")
        seen.add(qid)
        normalized.append(_question(raw, spec, known, batch))
    if seen != set(expected):
        raise BatchError("本批题号不完整。")
    return normalized, new_materials


def _question(raw: dict, spec: dict, materials: set[str], batch: dict) -> dict:
    qtype = raw.get("type")
    if qtype not in PAPER_TYPES:
        raise BatchError(f"第 {spec['id']} 题题型不正确。")
    if qtype != spec["type"]:
        raise BatchError(f"第 {spec['id']} 题必须是 {spec['type']}。")
    try:
        score = round(float(raw.get("max_score")), 2)
    except (TypeError, ValueError) as exc:
        raise BatchError(f"第 {spec['id']} 题缺少分值。") from exc
    if abs(score - float(spec["max_score"])) > 0.01:
        raise BatchError(f"第 {spec['id']} 题满分必须是 {spec['max_score']}。")
    difficulty = raw.get("difficulty")
    if difficulty not in {"易", "中", "难"}:
        raise BatchError(f"第 {spec['id']} 题难度标记不正确。")
    stem = raw.get("stem")
    if not isinstance(stem, str) or not stem.strip():
        raise BatchError(f"第 {spec['id']} 题缺少题干。")
    explanation = raw.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        raise BatchError(f"第 {spec['id']} 题缺少解析。")
    options = _options(raw.get("options"))
    bank = _options(raw.get("option_bank"))
    answer = str(raw.get("answer") or "").strip()
    parts = _parts(raw.get("parts"), score)
    material_id = str(raw.get("material_id") or "")
    if batch.get("shared_material"):
        if not material_id or material_id not in materials:
            raise BatchError(f"第 {spec['id']} 题必须引用本批共享材料。")
    if qtype in CHOICE:
        if len(options) != 4:
            raise BatchError(f"第 {spec['id']} 题需要四个选项。")
        letters = {item["key"] for item in options}
        if qtype == "single_choice" or qtype == "cloze_choice":
            answer = answer[:1].upper()
            if answer not in letters:
                raise BatchError(f"第 {spec['id']} 题的答案不在选项中。")
        else:
            answer = "".join(sorted(set(answer.upper())))
            if len(answer) < 2 or any(char not in letters for char in answer):
                raise BatchError(f"第 {spec['id']} 题的多选答案至少要有两项，并且都在选项中。")
    elif qtype == "banked_cloze":
        if len(bank) < 2:
            raise BatchError(f"第 {spec['id']} 题缺少选项池。")
        answer = answer[:1].upper()
        if answer not in {item["key"] for item in bank}:
            raise BatchError(f"第 {spec['id']} 题的答案不在选项池中。")
    elif qtype == "true_false":
        answer = answer[:1].upper()
        if answer not in {"T", "F"}:
            raise BatchError(f"第 {spec['id']} 题的判断答案必须是 T 或 F。")
    elif qtype in SUBJECTIVE and not parts and not answer:
        raise BatchError(f"第 {spec['id']} 题缺少参考答案。")
    rubric = str(raw.get("rubric") or "")
    if qtype in SUBJECTIVE and not rubric.strip() and not any(part.get("rubric") for part in parts):
        raise BatchError(f"第 {spec['id']} 题缺少评分要点。")
    if spec.get("text_instead") and "文字" not in stem:
        stem = stem.strip() + "（本期改为文字作答）"
    return {
        "id": spec["id"],
        "section": batch["section"],
        "type": qtype,
        "difficulty": difficulty,
        "knowledge_point": str(raw.get("knowledge_point") or "").strip(),
        "material_id": material_id,
        "stem": stem.strip(),
        "options": options if qtype in CHOICE else [],
        "option_bank": bank if qtype == "banked_cloze" else [],
        "answer": answer,
        "accepted_answers": [str(item) for item in raw.get("accepted_answers") or [] if str(item).strip()],
        "parts": parts,
        "max_score": score,
        "explanation": explanation.strip(),
        "rubric": rubric.strip(),
        "source": raw.get("source") if raw.get("source") in {"general_curriculum", "provided_material"} else "general_curriculum",
    }


def _options(value) -> list[dict]:
    if not value:
        return []
    if not isinstance(value, list):
        raise BatchError("选项格式不正确。")
    rows = []
    for item in value:
        if not isinstance(item, dict):
            raise BatchError("选项格式不正确。")
        key = str(item.get("key") or "").strip().upper()[:1]
        text = str(item.get("text") or "").strip()
        if not key or not text:
            raise BatchError("选项缺少字母或内容。")
        rows.append({"key": key, "text": text})
    return rows


def _parts(value, total: float) -> list[dict]:
    if not value:
        return []
    if not isinstance(value, list):
        raise BatchError("小问格式不正确。")
    parts = []
    for item in value:
        if not isinstance(item, dict):
            raise BatchError("小问格式不正确。")
        try:
            score = round(float(item.get("max_score")), 2)
        except (TypeError, ValueError) as exc:
            raise BatchError("小问缺少分值。") from exc
        parts.append(
            {
                "id": str(item.get("id") or len(parts) + 1),
                "stem": str(item.get("stem") or "").strip(),
                "max_score": score,
                "answer": str(item.get("answer") or "").strip(),
                "accepted_answers": [str(extra) for extra in item.get("accepted_answers") or [] if str(extra).strip()],
                "rubric": str(item.get("rubric") or "").strip(),
            }
        )
    if abs(sum(part["max_score"] for part in parts) - total) > 0.05:
        raise BatchError("小问分值之和必须等于本题满分。")
    return parts


def public_question(question: dict) -> dict:
    return {
        "id": question["id"],
        "section": question.get("section") or "",
        "type": question["type"],
        "difficulty": question.get("difficulty") or "",
        "knowledge_point": question.get("knowledge_point") or "",
        "material_id": question.get("material_id") or "",
        "stem": question.get("stem") or "",
        "options": question.get("options") or [],
        "option_bank": question.get("option_bank") or [],
        "max_score": question.get("max_score", 1),
        "parts": [{"id": part["id"], "stem": part.get("stem") or "", "max_score": part["max_score"]} for part in question.get("parts") or []],
    }


def public_material(item: dict) -> dict:
    return {"id": item["id"], "title": item.get("title") or "", "text": item.get("text") or ""}


def score_multiple(user: str, answer: str, max_score: float, rule: str, partial_points: float | None = None) -> float:
    given = set(re.sub(r"[^A-D]", "", user.upper()))
    expected = set(re.sub(r"[^A-D]", "", answer.upper()))
    if not given or not expected:
        return 0
    if given - expected:
        return 0
    if rule == "exact":
        return max_score if given == expected else 0
    if rule == "cq_partial":
        if given == expected:
            return max_score
        return float(partial_points if partial_points is not None else 3)
    ratio = len(given & expected) / len(expected)
    return float(int(round(max_score * ratio)))


def subjective_count(questions: list[dict]) -> int:
    return sum(1 for question in questions if question["type"] in SUBJECTIVE or question.get("parts"))


def grade_objective(question: dict, user_answer: str, rule: str, partial_points: float | None) -> dict:
    qtype = question["type"]
    max_score = float(question.get("max_score") or 1)
    if qtype in {"single_choice", "cloze_choice", "banked_cloze"}:
        letter = user_answer.strip().upper()[:1]
        correct = letter == str(question.get("answer") or "")[:1].upper() and letter in set("ABCDEFG")
        return _graded(question, letter or user_answer.strip(), max_score if correct else 0, max_score, "", "exact")
    if qtype == "multiple_choice":
        score = score_multiple(user_answer, str(question.get("answer") or ""), max_score, rule, partial_points)
        return _graded(question, "".join(sorted(set(re.sub(r"[^A-D]", "", user_answer.upper())))), score, max_score, "", "exact")
    if qtype == "true_false":
        mark = user_answer.strip().upper()[:1]
        correct = mark == str(question.get("answer") or "")[:1].upper() and mark in {"T", "F"}
        return _graded(question, mark, max_score if correct else 0, max_score, "", "exact")
    if qtype == "fill_blank":
        correct = texts_match(user_answer, [question.get("answer") or "", *(question.get("accepted_answers") or [])])
        return _graded(question, user_answer.strip(), max_score if correct else 0, max_score, "", "exact")
    correct = contains_match(user_answer, [question.get("answer") or "", *(question.get("accepted_answers") or [])])
    return _graded(question, user_answer.strip(), max_score if correct else 0, max_score, RULE_NOTE, "rule")


def grade_parts_rule(question: dict, answers: dict[str, str]) -> dict:
    total = 0.0
    notes = []
    for part in question.get("parts") or []:
        text = answers.get(str(part["id"]), "")
        hit = contains_match(text, [part.get("answer") or "", *(part.get("accepted_answers") or [])])
        gained = float(part["max_score"]) if hit else 0
        total += gained
        notes.append(f"第 {part['id']} 问 {gained:g}/{part['max_score']:g}")
    return _graded(question, "；".join(answers.values()), total, float(question["max_score"]), RULE_NOTE + " " + "，".join(notes), "rule")


def _graded(question: dict, user_answer: str, score: float, max_score: float, comment: str, judgement: str) -> dict:
    bounded = round(max(0.0, min(max_score, score)), 2)
    return {
        "id": question["id"],
        "section": question.get("section") or "",
        "type": question["type"],
        "difficulty": question.get("difficulty") or "",
        "knowledge_point": question.get("knowledge_point") or "",
        "stem": question.get("stem") or "",
        "options": question.get("options") or [],
        "option_bank": question.get("option_bank") or [],
        "parts": question.get("parts") or [],
        "user_answer": user_answer,
        "answer": question.get("answer") or "",
        "accepted_answers": question.get("accepted_answers") or [],
        "explanation": question.get("explanation") or "",
        "rubric": question.get("rubric") or "",
        "max_score": max_score,
        "score": bounded,
        "correct": bounded >= max_score - 0.01 and max_score > 0,
        "comment": comment,
        "judgement": judgement,
    }


def parse_model_json(raw: str) -> dict:
    try:
        data = extract_json_object(raw)
    except PaperError as exc:
        raise BatchError(exc.message) from exc
    return data


def check_summary(text: str) -> str:
    summary = re.sub(r"\s+", "", text or "")
    if not summary or len(summary) > 40:
        raise BatchError("考点总结必须是一句不超过 40 个字的话。")
    if any(token in summary for token in _LEAK):
        raise BatchError("考点总结不能写出答案。")
    return summary


def same_slot(question: dict, current: dict) -> None:
    if question.get("type") != current.get("type"):
        raise BatchError("替代题的题型必须与当前题相同。")
    if abs(float(question.get("max_score") or 0) - float(current.get("max_score") or 1)) > 0.01:
        raise BatchError("替代题的分值必须与当前题相同。")
    if current.get("material_id") and question.get("material_id") != current.get("material_id"):
        raise BatchError("共享材料题只能替换这一小题，不能更换材料。")
    if len(question.get("parts") or []) != len(current.get("parts") or []):
        raise BatchError("替代题的小问数量必须与当前题相同。")
