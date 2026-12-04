"""出一套、考试类型和换题接口。"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from xuejie.deps import current_user, get_db, get_settings
from xuejie.model_proxy.client import ChannelError, ModelError, call_model, resolve_channel
from xuejie.models import Practice, User
from xuejie.papers.presets import (
    apply_exam_type,
    default_variant,
    exam_types_for,
    lookup_preset,
    plan_batches,
    present,
    prompt_topic,
    scope_for,
    subjects_for,
    variants_for,
)
from xuejie.papers.service import (
    SUBJECTIVE,
    BatchError,
    accept_batch,
    batch_spec,
    check_summary,
    fill_skill,
    grade_objective,
    grade_parts_rule,
    parse_model_json,
    previous_summary,
    public_material,
    public_question,
    same_slot,
    subjective_count,
)
from xuejie.practice.router import _owned, _summary
from xuejie.quota.service import get_remaining
from xuejie.security import utcnow

logger = logging.getLogger("xuejie.papers")
router = APIRouter(tags=["papers"])


class PaperIn(BaseModel):
    stage: str
    subject: str = ""
    grade: str = ""
    audience: str = ""
    topic: str = ""
    notes: str = ""
    variant: str = ""
    exam_type: str
    sections: list[dict] = Field(default_factory=list)
    multiple_rule: str = ""


class AnswerIn(BaseModel):
    id: int
    value: str = ""
    part: str = ""


class SubmitIn(BaseModel):
    answers: list[AnswerIn]


class ReplaceIn(BaseModel):
    candidate_id: int


class SuggestIn(BaseModel):
    stage: str
    grade: str = ""
    subject: str = ""
    region: str = ""


def _suggestion_fits(stage: str, name: str) -> bool:
    if stage == "高中" and any(word in name for word in ("补考", "结业", "会考")):
        return False
    return True


def _author(user: User) -> None:
    if user.role == "examinee":
        raise HTTPException(status_code=403, detail="当前是做题人身份，不能改题。")


def _doc(row: Practice) -> dict:
    data = json.loads(row.questions_json or "{}")
    data.setdefault("questions", [])
    data.setdefault("materials", [])
    data.setdefault("batches", [])
    data.setdefault("meta", {})
    return data


def _save_doc(row: Practice, doc: dict, db: Session) -> None:
    row.questions_json = json.dumps(doc, ensure_ascii=False)
    row.count = len(doc.get("questions") or [])
    db.commit()


def _swap(row: Practice) -> dict:
    if not row.swap_json:
        return {"undo": {}, "alts": {}}
    data = json.loads(row.swap_json)
    data.setdefault("undo", {})
    data.setdefault("alts", {})
    return data


def _save_swap(row: Practice, data: dict, db: Session) -> None:
    row.swap_json = json.dumps(data, ensure_ascii=False)
    db.commit()


def _skill(settings, name: str) -> str:
    path = settings.skill_path.parent / name
    if not path.is_file():
        raise HTTPException(status_code=500, detail=f"缺少 {name}。")
    return path.read_text(encoding="utf-8")


def _normalize_sections(sections: list[dict]) -> list[dict]:
    cleaned = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        name = str(section.get("name") or "").strip()
        items = []
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            qtype = str(item.get("type") or "")
            if qtype not in {
                "single_choice",
                "multiple_choice",
                "fill_blank",
                "short_answer",
                "problem_solving",
                "cloze_choice",
                "banked_cloze",
                "writing",
                "true_false",
            }:
                raise HTTPException(status_code=400, detail=f"「{name or '大题'}」里有无法识别的题型。")
            try:
                score = round(float(item.get("max_score")), 2)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"「{name or '大题'}」需要填写分值。") from exc
            if score <= 0:
                raise HTTPException(status_code=400, detail=f"「{name or '大题'}」的分值需要大于 0。")
            items.append({"type": qtype, "max_score": int(score) if float(score).is_integer() else score, "text_instead": bool(item.get("text_instead"))})
        if not name or not items and not section.get("excluded"):
            continue
        if "听力" in name and not section.get("excluded"):
            raise HTTPException(status_code=400, detail="听力本期不生成。")
        cleaned.append(
            {
                "name": name,
                "items": items,
                "excluded": bool(section.get("excluded")),
                "exclude_reason": str(section.get("exclude_reason") or ""),
                "shared_material": bool(section.get("shared_material")),
                "bank_size": int(section.get("bank_size") or 0),
                "text_instead": bool(section.get("text_instead")),
                "writing_practice": bool(section.get("writing_practice")),
                "score_pending": bool(section.get("score_pending")),
                "pending_note": str(section.get("pending_note") or ""),
                "partial_points": section.get("partial_points"),
            }
        )
    included = [item for section in cleaned if not section.get("excluded") for item in section["items"]]
    if not included:
        raise HTTPException(status_code=400, detail="请先确认至少一道要生成的题。")
    cursor = 1
    for section in cleaned:
        if section.get("excluded"):
            continue
        for item in section["items"]:
            item["id"] = cursor
            cursor += 1
    return cleaned


def _partial_points(sections: list[dict]) -> float | None:
    for section in sections:
        if section.get("partial_points") is not None:
            return float(section["partial_points"])
    return None


@router.get("/api/exam-types")
def exam_types(stage: str = "", grade: str = ""):
    return {"stage": stage, "types": exam_types_for(stage, grade), "custom_allowed": True}


@router.get("/api/paper-presets")
def paper_presets(stage: str = "", subject: str = "", variant: str = "", exam_type: str = "高考"):
    stage = stage.strip()
    subject = subject.strip()
    options = variants_for(stage, subject)
    chosen = variant.strip() or default_variant(stage, subject)
    if options and chosen not in options:
        chosen = options[0]
    paper = present(stage, subject, chosen, exam_type.strip())
    return {
        "subjects": subjects_for(stage),
        "variants": options,
        "variant": chosen,
        "paper": paper,
    }


@router.post("/api/exam-types/suggest")
async def suggest_types(
    body: SuggestIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    _author(user)
    stage = body.stage.strip()
    if not stage:
        raise HTTPException(status_code=400, detail="请先选择学段。")
    existing = "、".join(item["name"] for item in exam_types_for(stage, body.grade))
    skill = fill_skill(
        _skill(settings, "exam_type_suggest.md"),
        {
            "stage": stage,
            "grade": body.grade.strip(),
            "subject": body.subject.strip(),
            "existing_types": existing,
            "region": body.region.strip(),
        },
    )
    try:
        call = await call_model(
            db,
            settings,
            user.id,
            [{"role": "system", "content": skill}, {"role": "user", "content": "请只输出一个 JSON 对象。"}],
            purpose="exam-types",
            temperature=0.3,
            max_tokens=1200,
            timeout=60,
        )
        data = parse_model_json(call.text)
    except ChannelError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except ModelError as exc:
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except BatchError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    if data.get("ok") is False:
        raise HTTPException(status_code=422, detail=str(data.get("error") or "现在不能补充考试类型。"))
    suggestions = []
    for item in data.get("suggestions") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        reason = str(item.get("reason") or "").strip()
        if name and len(name) <= 20 and _suggestion_fits(stage, name):
            suggestions.append({"name": name, "reason": reason[:40]})
    call.charge(db)
    db.commit()
    return {"notes": data.get("notes") or ["这些是补充建议，不是官方考试目录，请核对后再用。"], "suggestions": suggestions[:8]}


@router.post("/api/papers")
def create_paper(
    body: PaperIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    _author(user)
    stage = body.stage.strip()
    if stage not in {"小学", "初中", "高中", "大学", "研究生", "自定义"}:
        raise HTTPException(status_code=400, detail="请选择学业阶段。")
    if stage == "自定义" and not body.audience.strip():
        raise HTTPException(status_code=400, detail="自定义学段需要填写对象说明。")
    if not body.subject.strip():
        raise HTTPException(status_code=400, detail="请填写科目。")
    if not body.exam_type.strip():
        raise HTTPException(status_code=400, detail="请选择考试类型。")
    exam_type = body.exam_type.strip()
    topic = "" if scope_for(exam_type) != "topic" else body.topic.strip()
    if scope_for(exam_type) == "topic" and not topic:
        raise HTTPException(status_code=400, detail="月考、期中这类考试只考一段内容，请先写明知识点范围。")
    base = lookup_preset(stage, body.subject.strip(), body.variant.strip() or default_variant(stage, body.subject.strip()))
    base = apply_exam_type(base, body.exam_type.strip())
    sections = _normalize_sections(body.sections or base["sections"])
    rule = body.multiple_rule.strip() or base.get("multiple_rule") or "proportional"
    if rule not in {"proportional", "cq_partial", "exact"}:
        raise HTTPException(status_code=400, detail="无法识别的多选评分规则。")
    batches = plan_batches(sections)
    included = [item for section in sections if not section.get("excluded") for item in section["items"]]
    total = round(sum(float(item["max_score"]) for item in included), 2)
    try:
        channel = resolve_channel(db, settings, user.id)
    except ChannelError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    if channel.source == "platform" and get_remaining(db, user.id) < len(batches):
        raise HTTPException(status_code=403, detail=f"预计要请求 {len(batches)} 次，当前额度还差 {len(batches) - get_remaining(db, user.id)} 次。")
    doc = {
        "materials": [],
        "questions": [],
        "meta": {},
        "multiple_rule": rule,
        "partial_points": _partial_points(sections),
        "framework_note": base.get("framework_note") or "",
        "source_note": base.get("source_note") or "",
        "scoring_notes": base.get("scoring_notes") or [],
        "completeness": base.get("completeness") or "custom_only",
        "duration_minutes": base.get("duration_minutes"),
        "batches": batches,
        "audience": body.audience.strip(),
        "sections": sections,
    }
    row = Practice(
        user_id=user.id,
        created_at=utcnow(),
        stage=stage,
        grade=body.grade.strip(),
        subject=body.subject.strip(),
        topic=topic,
        difficulty="中",
        count=len(included),
        notes=body.notes.strip(),
        audience=body.audience.strip(),
        exam_type=exam_type,
        variant=body.variant.strip() or base.get("variant") or "",
        region=body.variant.strip() or base.get("variant") or "",
        kind="paper",
        status="partial",
        practice_status="editing",
        share_status="private",
        total=total,
        structure_json=json.dumps({"sections": sections, "multiple_rule": rule}, ensure_ascii=False),
        questions_json=json.dumps(doc, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status, "batch_count": len(batches), "total_score": total, "uses_platform": channel.source == "platform"}


@router.post("/api/papers/{paper_id}/next")
async def next_batch(
    paper_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    return await _generate_batch(paper_id, user, db, settings, retry=False)


@router.post("/api/papers/{paper_id}/retry")
async def retry_batch(
    paper_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    return await _generate_batch(paper_id, user, db, settings, retry=True)


_BATCH_LOCKS: set[int] = set()


async def _generate_batch(paper_id: int, user: User, db: Session, settings, *, retry: bool):
    if paper_id in _BATCH_LOCKS:
        raise HTTPException(status_code=409, detail="这一批正在生成，请稍候。")
    _BATCH_LOCKS.add(paper_id)
    try:
        return await _generate_batch_body(paper_id, user, db, settings, retry=retry)
    finally:
        _BATCH_LOCKS.discard(paper_id)


async def _generate_batch_body(paper_id: int, user: User, db: Session, settings, *, retry: bool):
    _author(user)
    row = _owned(db, user, paper_id)
    if row.kind != "paper" or row.parent_id:
        raise HTTPException(status_code=404, detail="找不到这套卷。")
    doc = _doc(row)
    batches = doc.get("batches") or []
    target = next((batch for batch in batches if batch.get("status") != "done"), None)
    if target is None:
        return _progress(row, doc)
    if target.get("status") == "failed" and not retry:
        raise HTTPException(status_code=409, detail="有一批没有生成成功。可以只重试失败的部分。")
    if target.get("status") != "failed" and retry:
        raise HTTPException(status_code=409, detail="当前没有需要重试的批次。")
    target["status"] = "pending"
    target.pop("error", None)
    skill = fill_skill(
        _skill(settings, "paper_gen.md"),
        {
            "stage": row.stage,
            "audience": row.audience,
            "grade": row.grade,
            "subject": row.subject,
            "variant": row.variant,
            "topic": prompt_topic(row.exam_type, row.topic),
            "paper_structure": _structure_line(doc),
            "batch_spec": batch_spec(target, doc.get("multiple_rule") or "proportional"),
            "previous_summary": previous_summary(doc.get("questions") or []),
            "notes": row.notes,
            "exam_type": row.exam_type,
        },
    )
    try:
        call = await call_model(
            db,
            settings,
            user.id,
            [{"role": "system", "content": skill}, {"role": "user", "content": "请只生成本批题目，只输出一个 JSON 对象。"}],
            purpose="paper-batch",
            temperature=0.4,
            max_tokens=8192,
            timeout=180,
        )
        data = parse_model_json(call.text)
        questions, materials = accept_batch(data, target, doc.get("materials") or [])
    except ChannelError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except ModelError as exc:
        target["status"] = "failed"
        target["error"] = exc.message
        row.status = "partial"
        _save_doc(row, doc, db)
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except BatchError as exc:
        target["status"] = "failed"
        target["error"] = exc.message
        row.status = "partial"
        _save_doc(row, doc, db)
        raise HTTPException(status_code=422, detail=exc.message) from exc
    call.charge(db)
    known = {item["id"] for item in doc["materials"]}
    for material in materials:
        if material["id"] not in known:
            doc["materials"].append(material)
    doc["questions"] = [item for item in doc["questions"] if item["id"] not in {question["id"] for question in questions}]
    doc["questions"].extend(questions)
    doc["questions"].sort(key=lambda item: item["id"])
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if meta:
        doc["meta"] = meta
    target["status"] = "done"
    row.status = "ready" if all(batch.get("status") == "done" for batch in batches) else "partial"
    row.total = round(sum(float(item["max_score"]) for item in doc["questions"]), 2)
    _save_doc(row, doc, db)
    logger.info("paper batch user=%s id=%s batch=%s", user.id, row.id, target.get("index"))
    return _progress(row, doc)


def _structure_line(doc: dict) -> str:
    parts = []
    for section in doc.get("sections") or []:
        if section.get("excluded"):
            continue
        parts.append(f"{section['name']} {len(section.get('items') or [])} 题")
    return "、".join(parts)


def _progress(row: Practice, doc: dict) -> dict:
    batches = doc.get("batches") or []
    current = next((batch for batch in batches if batch.get("status") != "done"), None)
    return {
        "id": row.id,
        "status": row.status,
        "total_score": row.total,
        "question_count": len(doc.get("questions") or []),
        "batches": [
            {"index": batch.get("index"), "section": batch.get("section"), "status": batch.get("status"), "error": batch.get("error") or "", "count": len(batch.get("items") or [])}
            for batch in batches
        ],
        "current": None
        if current is None
        else {"index": current.get("index"), "total": len(batches), "section": current.get("section"), "status": current.get("status")},
        "questions": [public_question(item) for item in doc.get("questions") or []],
    }


@router.get("/api/papers/{paper_id}")
def read_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, paper_id)
    doc = _doc(row)
    if user.role == "examinee" and row.practice_status != "ready_for_practice" and not row.parent_id and row.status != "submitted":
        raise HTTPException(status_code=403, detail="这套卷还没有保存为可练习。")
    payload = _progress(row, doc)
    payload.update(
        {
            "stage": row.stage,
            "grade": row.grade,
            "subject": row.subject,
            "topic": row.topic,
            "variant": row.variant,
            "exam_type": row.exam_type,
            "practice_status": row.practice_status,
            "framework_note": doc.get("framework_note") or "",
            "source_note": doc.get("source_note") or "",
            "scoring_notes": doc.get("scoring_notes") or [],
            "duration_minutes": doc.get("duration_minutes"),
            "materials": [public_material(item) for item in doc.get("materials") or []],
            "multiple_rule": doc.get("multiple_rule") or "proportional",
            "can_edit": user.role != "examinee" and row.status != "submitted" and not row.parent_id,
            "undo_ids": [int(key) for key in _swap(row)["undo"] if str(key).isdigit()] if isinstance(_swap(row)["undo"], dict) else [],
            "subjective_calls": subjective_count(doc.get("questions") or []),
        }
    )
    if row.status == "submitted" and row.result_json:
        payload["result"] = json.loads(row.result_json)
    return payload


@router.post("/api/papers/{paper_id}/publish")
def publish_paper(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _author(user)
    row = _owned(db, user, paper_id)
    doc = _doc(row)
    if row.status != "ready":
        raise HTTPException(status_code=400, detail="整套题还没有生成完，不能保存为可练习。")
    row.published_json = json.dumps({"questions": doc.get("questions") or [], "materials": doc.get("materials") or [], "multiple_rule": doc.get("multiple_rule"), "partial_points": doc.get("partial_points"), "framework_note": doc.get("framework_note"), "source_note": doc.get("source_note"), "scoring_notes": doc.get("scoring_notes")}, ensure_ascii=False)
    row.practice_status = "ready_for_practice"
    row.share_status = "private"
    db.commit()
    return {"id": row.id, "practice_status": row.practice_status, "share_status": row.share_status}


@router.post("/api/papers/{paper_id}/start")
def start_attempt(paper_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, paper_id)
    if row.practice_status != "ready_for_practice" or not row.published_json:
        raise HTTPException(status_code=400, detail="请先由出题人保存为可练习的套卷。")
    published = json.loads(row.published_json)
    attempt_doc = _doc(row)
    attempt_doc["questions"] = published.get("questions") or []
    attempt_doc["materials"] = published.get("materials") or []
    attempt_doc["batches"] = []
    attempt = Practice(
        user_id=user.id,
        created_at=utcnow(),
        stage=row.stage,
        grade=row.grade,
        subject=row.subject,
        topic=row.topic,
        difficulty=row.difficulty,
        count=len(attempt_doc["questions"]),
        notes=row.notes,
        audience=row.audience,
        exam_type=row.exam_type,
        variant=row.variant,
        region=row.region,
        kind="paper",
        status="draft",
        practice_status="attempt",
        parent_id=row.id,
        total=row.total,
        share_status="private",
        questions_json=json.dumps(attempt_doc, ensure_ascii=False),
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return {"id": attempt.id}


@router.post("/api/papers/{paper_id}/submit")
async def submit_paper(
    paper_id: int,
    body: SubmitIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    row = _owned(db, user, paper_id)
    if user.role == "examinee" and row.kind == "paper" and not row.parent_id:
        raise HTTPException(status_code=400, detail="请先开始这份练习，再作答提交。")
    if row.status == "submitted":
        raise HTTPException(status_code=400, detail="这份练习已经提交过了。")
    if row.kind == "paper" and row.status not in {"ready", "draft"}:
        raise HTTPException(status_code=400, detail="整套题还没有生成完。")
    doc = _doc(row)
    questions = doc.get("questions") or []
    if not questions:
        raise HTTPException(status_code=400, detail="还没有题目可以提交。")
    grouped: dict[int, dict[str, str]] = {}
    flat: dict[int, str] = {}
    for item in body.answers:
        if item.part:
            grouped.setdefault(item.id, {})[item.part] = item.value.strip()
        else:
            flat[item.id] = item.value.strip()
    rule = doc.get("multiple_rule") or "proportional"
    partial = doc.get("partial_points")
    items = []
    calls = 0
    for question in questions:
        if question.get("parts"):
            items.append(await _grade_subjective(db, settings, user, question, grouped.get(question["id"], {}), calls))
            calls += 1
            continue
        if question["type"] in SUBJECTIVE:
            items.append(await _grade_subjective(db, settings, user, question, {"_": flat.get(question["id"], "")}, calls))
            calls += 1
            continue
        items.append(grade_objective(question, flat.get(question["id"], ""), rule, partial))
    score = round(sum(item["score"] for item in items), 2)
    total = round(sum(float(item["max_score"]) for item in items), 2)
    result = {
        "score": score,
        "total": total,
        "items": items,
        "detail_note": "写作题按练习评分，不是正式阅卷。" if any(q["type"] == "writing" for q in questions) else "",
        "knowledge_points": (doc.get("meta") or {}).get("knowledge_points") or [],
        "assumptions": (doc.get("meta") or {}).get("assumptions") or [],
    }
    row.answers_json = json.dumps([item.model_dump() for item in body.answers], ensure_ascii=False)
    row.result_json = json.dumps(result, ensure_ascii=False)
    row.score = score
    row.total = total
    row.status = "submitted"
    row.submitted_at = utcnow()
    db.commit()
    return {"id": row.id, "status": row.status, "score": score, "total": total}


async def _grade_subjective(db, settings, user, question, answers: dict[str, str], index: int) -> dict:
    payload = {"question": {key: question.get(key) for key in ("stem", "answer", "rubric", "parts", "max_score", "type")}, "answers": answers}
    messages = [
        {"role": "system", "content": "你是学阶的评分助手。按满分和评分要点给分，只输出 JSON：{\"score\": 数字, \"comment\": \"一句中文\"}。score 不能超过满分，不能低于 0。"},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    try:
        call = await call_model(db, settings, user.id, messages, purpose="paper-grade", temperature=0, max_tokens=400, timeout=60)
        data = parse_model_json(call.text)
        score = float(data.get("score"))
        comment = str(data.get("comment") or "已完成评分。")[:200]
        call.charge(db)
        from xuejie.papers.service import _graded

        return _graded(question, "；".join(answers.values()), score, float(question["max_score"]), comment, "model")
    except (ChannelError, ModelError, BatchError, TypeError, ValueError):
        if question.get("parts"):
            return grade_parts_rule(question, answers)
        return grade_objective(question, "；".join(answers.values()), "proportional", None)


@router.post("/api/papers/{paper_id}/questions/{question_id}/alternatives")
async def paper_alternatives(paper_id: int, question_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    row = _owned(db, user, paper_id)
    return await _alternatives(row, question_id, user, db, settings)


@router.post("/api/practice/{practice_id}/questions/{question_id}/alternatives")
async def practice_alternatives(practice_id: int, question_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings=Depends(get_settings)):
    row = _owned(db, user, practice_id)
    return await _alternatives(row, question_id, user, db, settings)


async def _alternatives(row: Practice, question_id: int, user: User, db: Session, settings):
    _author(user)
    if row.status == "submitted":
        raise HTTPException(status_code=400, detail="已经提交的记录不能换题。")
    doc = _doc(row)
    current = next((item for item in doc["questions"] if item["id"] == question_id), None)
    if current is None:
        raise HTTPException(status_code=404, detail="找不到这道题。")
    if "max_score" not in current:
        current = {**current, "max_score": 1}
    material = next((item for item in doc.get("materials") or [] if item["id"] == current.get("material_id")), None)
    skill = fill_skill(
        _skill(settings, "question_replace.md"),
        {
            "stage": row.stage,
            "grade": row.grade,
            "subject": row.subject,
            "exam_type": row.exam_type,
            "variant": row.variant,
            "type": current["type"],
            "max_score": str(current.get("max_score") or 1),
            "id": str(current["id"]),
            "knowledge_point": current.get("knowledge_point") or "",
            "current_question": json.dumps(public_question(current), ensure_ascii=False),
            "material": (material or {}).get("text") or "",
            "paper_summary": previous_summary(doc["questions"]),
            "notes": row.notes,
        },
    )
    try:
        call = await call_model(
            db,
            settings,
            user.id,
            [{"role": "system", "content": skill}, {"role": "user", "content": "请生成 5 道替代题，只输出一个 JSON 对象。"}],
            purpose="replace",
            temperature=0.5,
            max_tokens=8192,
            timeout=180,
        )
        data = parse_model_json(call.text)
        alternatives = _clean_alternatives(data, current, doc)
    except ChannelError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except ModelError as exc:
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except BatchError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    call.charge(db)
    stored = _swap(row)
    stored["alts"][str(question_id)] = alternatives
    _save_swap(row, stored, db)
    return {"candidates": [_public_candidate(item) for item in alternatives], "charged_estimate": 1}


def _clean_alternatives(data: dict, current: dict, doc: dict) -> list[dict]:
    if data.get("ok") is not True:
        raise BatchError(str(data.get("error") or "现在不能换题。"))
    raw_items = data.get("alternatives")
    if not isinstance(raw_items, list) or len(raw_items) != 5:
        raise BatchError("需要恰好 5 道替代题。")
    batch = {"section": current.get("section") or "", "shared_material": bool(current.get("material_id")), "items": []}
    materials = {item["id"] for item in doc.get("materials") or []}
    if current.get("material_id"):
        materials.add(current["material_id"])
    cleaned = []
    for index, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict) or not isinstance(item.get("question"), dict):
            raise BatchError("替代题格式不正确。")
        summary = check_summary(str(item.get("point_summary") or ""))
        spec = {"id": current["id"], "type": current["type"], "max_score": current.get("max_score") or 1, "text_instead": False}
        item["question"]["id"] = current["id"]
        item["question"]["type"] = current["type"]
        item["question"]["max_score"] = current.get("max_score") or 1
        if current.get("material_id"):
            item["question"]["material_id"] = current["material_id"]
        question = accept_batch(
            {"ok": True, "questions": [item["question"]], "materials": []},
            {"section": batch["section"], "shared_material": batch["shared_material"], "items": [spec]},
            doc.get("materials") or [],
        )[0][0]
        same_slot(question, current)
        cleaned.append({"candidate_id": index, "point_summary": summary, "question": question})
    return cleaned


def _public_candidate(item: dict) -> dict:
    return {"candidate_id": item["candidate_id"], "point_summary": item["point_summary"], "question": public_question(item["question"])}


@router.get("/api/papers/{paper_id}/questions/{question_id}/alternatives/{candidate_id}")
def reveal_paper(paper_id: int, question_id: int, candidate_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, paper_id)
    return _reveal(row, question_id, candidate_id, user)


@router.get("/api/practice/{practice_id}/questions/{question_id}/alternatives/{candidate_id}")
def reveal_practice(practice_id: int, question_id: int, candidate_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, practice_id)
    return _reveal(row, question_id, candidate_id, user)


def _reveal(row: Practice, question_id: int, candidate_id: int, user: User):
    _author(user)
    found = next((item for item in _swap(row)["alts"].get(str(question_id), []) if item["candidate_id"] == candidate_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="找不到这道候选题。")
    question = found["question"]
    return {"answer": question.get("answer") or "", "explanation": question.get("explanation") or "", "rubric": question.get("rubric") or ""}


@router.post("/api/papers/{paper_id}/questions/{question_id}/replace")
def replace_paper(paper_id: int, question_id: int, body: ReplaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, paper_id)
    return _replace(row, question_id, body.candidate_id, db, user)


@router.post("/api/practice/{practice_id}/questions/{question_id}/replace")
def replace_practice(practice_id: int, question_id: int, body: ReplaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, practice_id)
    return _replace(row, question_id, body.candidate_id, db, user)


def _replace(row: Practice, question_id: int, candidate_id: int, db: Session, user: User):
    _author(user)
    if row.status == "submitted":
        raise HTTPException(status_code=400, detail="已经提交的记录不能换题。")
    stored = _swap(row)
    found = next((item for item in stored["alts"].get(str(question_id), []) if item["candidate_id"] == candidate_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="找不到这道候选题。")
    doc = _doc(row)
    for index, question in enumerate(doc["questions"]):
        if question["id"] != question_id:
            continue
        same_slot(found["question"], {**question, "max_score": question.get("max_score") or 1})
        stored["undo"][str(question_id)] = question
        replacement = found["question"]
        if row.kind != "paper":
            replacement.pop("max_score", None)
            replacement.pop("section", None)
        doc["questions"][index] = replacement
        _save_doc(row, doc, db)
        _save_swap(row, stored, db)
        return {"ok": True, "question": public_question(replacement if row.kind == "paper" else {**replacement, "max_score": 1})}
    raise HTTPException(status_code=404, detail="找不到这道题。")


@router.post("/api/papers/{paper_id}/questions/{question_id}/undo-replace")
def undo_paper(paper_id: int, question_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, paper_id)
    return _undo(row, question_id, db, user)


@router.post("/api/practice/{practice_id}/questions/{question_id}/undo-replace")
def undo_practice(practice_id: int, question_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, practice_id)
    return _undo(row, question_id, db, user)


def _undo(row: Practice, question_id: int, db: Session, user: User):
    _author(user)
    stored = _swap(row)
    previous = stored["undo"].pop(str(question_id), None)
    if previous is None:
        raise HTTPException(status_code=400, detail="这道题没有可以收回的原题。")
    doc = _doc(row)
    for index, question in enumerate(doc["questions"]):
        if question["id"] == question_id:
            doc["questions"][index] = previous
            break
    else:
        raise HTTPException(status_code=404, detail="找不到这道题。")
    _save_doc(row, doc, db)
    _save_swap(row, stored, db)
    return {"ok": True, "question": public_question({**previous, "max_score": previous.get("max_score") or 1})}


@router.get("/api/papers")
def list_papers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Practice).filter(Practice.user_id == user.id, Practice.kind == "paper").order_by(Practice.id.desc()).all()
    visible = []
    for row in rows:
        if user.role == "examinee" and row.practice_status == "editing":
            continue
        visible.append({**_summary(row), "published": row.practice_status == "ready_for_practice"})
    return {"papers": visible}
