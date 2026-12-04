from __future__ import annotations

import json
import logging

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from xuejie.deps import current_user, get_db, get_settings
from xuejie.model_proxy.client import ChannelError, ModelError, call_model
from xuejie.models import Practice, User
from xuejie.papers.presets import prompt_topic, scope_for
from xuejie.practice.export_doc import ExportError, render_export
from xuejie.practice.grading import grade_submission
from xuejie.practice.paper import PaperError, extract_json_object, public_questions, validate_paper
from xuejie.practice.skill import build_prompt
from xuejie.redact import scrub
from xuejie.security import utcnow

logger = logging.getLogger("xuejie.practice")
router = APIRouter(tags=["practice"])

STAGES = {"小学", "初中", "高中", "大学", "研究生", "自定义"}
DIFFICULTIES = {"易", "中", "难", "混合"}
TYPE_TO_CODE = {
    "单选题": "single_choice",
    "填空题": "fill_blank",
    "简答题": "short_answer",
}


class GenerateIn(BaseModel):
    stage: str
    grade: str = ""
    subject: str = ""
    topic: str = ""
    count: int
    difficulty: str
    types: list[str] = []
    notes: str = ""
    audience: str = ""
    exam_type: str = ""


class AnswerIn(BaseModel):
    id: int
    value: str = ""


class SubmitIn(BaseModel):
    answers: list[AnswerIn]


def _limit(value: str, limit: int, label: str) -> str:
    text = value.strip()
    if len(text) > limit:
        raise HTTPException(status_code=400, detail=f"{label}请控制在 {limit} 字以内。")
    return text


def _owned(db: Session, user: User, practice_id: int) -> Practice:
    row = db.get(Practice, practice_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="找不到这份练习。")
    return row


def _summary(row: Practice) -> dict:
    ratio = None
    if row.score is not None and row.total:
        ratio = round(row.score / row.total, 4)
    return {
        "id": row.id,
        "created_at": row.created_at.isoformat(),
        "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
        "stage": row.stage,
        "grade": row.grade,
        "subject": row.subject,
        "topic": row.topic,
        "difficulty": row.difficulty,
        "count": row.count,
        "status": row.status,
        "score": row.score,
        "total": row.total,
        "ratio": ratio,
        "kind": row.kind or "practice",
        "variant": row.variant or "",
        "region": row.region or "",
        "exam_type": row.exam_type or "",
        "practice_status": row.practice_status or "",
        "parent_id": row.parent_id,
    }


def _undo_ids(row: Practice) -> list[int]:
    if not row.swap_json:
        return []
    data = json.loads(row.swap_json)
    undo = data.get("undo") if isinstance(data, dict) else {}
    if not isinstance(undo, dict):
        return []
    return [int(key) for key in undo if str(key).isdigit()]


def _paper(row: Practice) -> dict:
    return json.loads(row.questions_json)


@router.post("/api/practice")
async def generate(
    body: GenerateIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    if user.role == "examinee":
        raise HTTPException(status_code=403, detail="当前是做题人身份，不能出题。")
    stage = body.stage.strip()
    if stage not in STAGES:
        raise HTTPException(status_code=400, detail="请选择学业阶段。")
    grade = _limit(body.grade, 40, "年级或学期")
    subject = _limit(body.subject, 80, "学科")
    exam_type = body.exam_type.strip()
    topic = "" if exam_type and scope_for(exam_type) != "topic" else _limit(body.topic, 200, "知识点")
    if exam_type and scope_for(exam_type) == "official":
        raise HTTPException(status_code=400, detail="统一考试的题量按正式卷，不在这里另定。请改用出一套。")
    if exam_type and scope_for(exam_type) == "topic" and not topic:
        raise HTTPException(status_code=400, detail="月考、期中这类考试只考一段内容，请先写明知识点范围。")
    notes = _limit(body.notes, 500, "补充说明")
    audience = _limit(body.audience, 200, "对象说明")
    if stage == "自定义" and not audience:
        raise HTTPException(status_code=400, detail="自定义学段需要填写对象说明。")
    if not subject and not topic:
        raise HTTPException(status_code=400, detail="学科和知识点至少填写一项。")
    if body.count < 1 or body.count > 20:
        raise HTTPException(status_code=400, detail="题量需要是 1 到 20 的整数。第一期单次最多 20 题。")
    if body.difficulty not in DIFFICULTIES:
        raise HTTPException(status_code=400, detail="请选择难度。")
    allowed: set[str] = set()
    chosen_types: list[str] = []
    for name in body.types:
        if name not in TYPE_TO_CODE:
            raise HTTPException(status_code=400, detail="有无法识别的题型。")
        if name not in chosen_types:
            chosen_types.append(name)
            allowed.add(TYPE_TO_CODE[name])
    if not settings.skill_path.is_file():
        raise HTTPException(status_code=500, detail="内置出题 skill 缺失，请确认 skills/question_gen.md 存在。")
    skill_text = settings.skill_path.read_text(encoding="utf-8")
    system_prompt = build_prompt(
        skill_text,
        stage=stage,
        grade=grade,
        subject=subject,
        topic=prompt_topic(exam_type, topic),
        count=body.count,
        difficulty=body.difficulty,
        types=chosen_types,
        notes=notes,
        audience=audience,
        exam_type=exam_type,
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": "请根据系统提示词中的本次输入出题，只输出一个 JSON 对象。"},
    ]
    try:
        call = await call_model(
            db,
            settings,
            user.id,
            messages,
            purpose="generate",
            temperature=0.4,
            max_tokens=8192,
            timeout=180,
        )
    except ChannelError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except ModelError as exc:
        raise HTTPException(status_code=502, detail=exc.message) from exc
    try:
        data = extract_json_object(call.text)
        paper = validate_paper(data, count=body.count, allowed_types=allowed)
    except PaperError as exc:
        raise HTTPException(status_code=422, detail=scrub(exc.message)) from exc
    call.charge(db)
    practice = Practice(
        user_id=user.id,
        created_at=utcnow(),
        stage=stage,
        grade=grade,
        subject=subject,
        topic=topic,
        difficulty=body.difficulty,
        count=body.count,
        types_json=json.dumps(chosen_types, ensure_ascii=False),
        notes=notes,
        audience=audience,
        exam_type=exam_type,
        status="draft",
        questions_json=json.dumps(paper, ensure_ascii=False),
    )
    db.add(practice)
    db.commit()
    db.refresh(practice)
    logger.info("practice created user=%s id=%s count=%s", user.id, practice.id, practice.count)
    return {
        "id": practice.id,
        "status": practice.status,
        "stage": practice.stage,
        "grade": practice.grade,
        "subject": practice.subject,
        "topic": practice.topic,
        "difficulty": practice.difficulty,
        "count": practice.count,
        "questions": public_questions(paper["questions"]),
    }


@router.get("/api/practice/{practice_id}")
def read_practice(
    practice_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, practice_id)
    paper = _paper(row)
    return {
        **_summary(row),
        "questions": public_questions(paper["questions"]),
        "undo_ids": _undo_ids(row),
    }


@router.get("/api/practice/{practice_id}/export")
def export_practice(
    practice_id: int,
    variant: str = Query(""),
    format: str = Query(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, practice_id)
    try:
        data, media, filename = render_export(row, _paper(row), variant, format)
    except ExportError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    return Response(
        content=data,
        media_type=media,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "no-store",
        },
    )


@router.post("/api/practice/{practice_id}/submit")
async def submit_practice(
    practice_id: int,
    body: SubmitIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
):
    row = _owned(db, user, practice_id)
    if row.status == "submitted":
        raise HTTPException(status_code=400, detail="这份练习已经提交过了。")
    paper = _paper(row)
    answers = {item.id: item.value.strip() for item in body.answers}
    result = await grade_submission(db, settings, user.id, paper["questions"], answers)
    result["knowledge_points"] = paper.get("meta", {}).get("knowledge_points", [])
    result["assumptions"] = paper.get("meta", {}).get("assumptions", [])
    row.answers_json = json.dumps(
        [{"id": question["id"], "value": answers.get(question["id"], "")} for question in paper["questions"]],
        ensure_ascii=False,
    )
    row.result_json = json.dumps(result, ensure_ascii=False)
    row.score = result["score"]
    row.total = result["total"]
    row.status = "submitted"
    row.submitted_at = utcnow()
    db.commit()
    logger.info("practice submitted user=%s id=%s", user.id, row.id)
    return {"id": row.id, "status": row.status}


@router.get("/api/records")
def records(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Practice).where(Practice.user_id == user.id).order_by(Practice.id.desc())
    ).all()
    visible = [
        row
        for row in rows
        if not (user.role == "examinee" and (row.kind or "") == "paper" and (row.practice_status or "") == "editing")
    ]
    return {"records": [_summary(row) for row in visible]}


@router.get("/api/records/{practice_id}")
def record_detail(practice_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _owned(db, user, practice_id)
    if row.status != "submitted" or not row.result_json:
        raise HTTPException(status_code=409, detail="这份练习还没有提交，不能查看解析。")
    result = json.loads(row.result_json)
    return {**_summary(row), "result": result}
