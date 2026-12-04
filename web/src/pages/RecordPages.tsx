import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { PaperExport } from "../export";
import { formatWhen, recordPath, scoreLine, trimNumber } from "../format";
import { MathText } from "../math";
import { TYPE_LABEL, type RecordDetail, type RecordSummary, type ReviewItem } from "../types";
import { Notice } from "../ui";

function judgement(item: ReviewItem): string {
  if (item.score > 0 && item.score + 0.01 < item.max_score) {
    return "部分得分";
  }
  return item.correct ? "正确" : "不正确";
}

function statusWord(record: RecordSummary) {
  if (record.status === "submitted") {
    return `已出分 · ${scoreLine(record.score, record.total, record.ratio)}`;
  }
  if (record.status === "partial") {
    return "生成未完成";
  }
  if (record.practice_status === "ready_for_practice") {
    return "可练习";
  }
  return "未交卷";
}

export function RecordsPage() {
  const { me } = useAuth();
  const [records, setRecords] = useState<RecordSummary[] | null>(null);
  const [filter, setFilter] = useState<"all" | "practice" | "paper">("all");
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ records: RecordSummary[] }>("/api/records")
      .then((data) => setRecords(data.records))
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "记录加载失败。"));
  }, []);

  return (
    <div className="page">
      <p className="eyebrow">回顾</p>
      <h1>练习记录</h1>
      {error ? <Notice kind="error">{error}</Notice> : null}
      {records && records.length === 0 ? (
        <div className="empty">
          <p>还没有记录。</p>
          {me?.role === "examinee" ? (
            <p>
              去做已保存的套卷：<Link to="/papers">练习</Link>。如果还没有，请在页面顶部切换为出题人，出一套正式卷后点「保存为可练习」。
            </p>
          ) : me?.has_key || (me && me.quota_remaining > 0) ? (
            <p>
              密钥和额度有一项就能出题。下一步：<Link to="/practice">出几道练习</Link>，或<Link to="/papers/new">出一套正式卷</Link>。
            </p>
          ) : (
            <p>
              密钥和额度有一项就能出题。先<Link to="/settings">填写密钥</Link>，或到<Link to="/store">商店</Link>了解模拟额度。
            </p>
          )}
        </div>
      ) : null}
      {records && records.length > 0 ? (
        <>
          <p className="actions">
            <button className={filter === "all" ? "btn btn-primary" : "btn btn-ghost"} type="button" onClick={() => setFilter("all")}>
              全部
            </button>
            <button className={filter === "practice" ? "btn btn-primary" : "btn btn-ghost"} type="button" onClick={() => setFilter("practice")}>
              练习
            </button>
            <button className={filter === "paper" ? "btn btn-primary" : "btn btn-ghost"} type="button" onClick={() => setFilter("paper")}>
              一套卷
            </button>
          </p>
        <ul className="record-list">
          {records
            .filter((record) => filter === "all" || (filter === "paper" ? record.kind === "paper" : record.kind !== "paper"))
            .map((record) => (
            <li key={record.id}>
              <Link to={recordPath(record)}>
                <strong>
                  {record.kind === "paper" ? "一套卷" : "练习"} · {record.stage}
                  {record.subject ? ` · ${record.subject}` : ""}
                  {record.variant ? ` · ${record.variant}` : ""}
                  {record.topic ? ` · ${record.topic}` : ""}
                </strong>
                <span>
                  {formatWhen(record.created_at)} · {record.count} 题 · {record.difficulty}
                </span>
                <span>{statusWord(record)}</span>
              </Link>
            </li>
          ))}
        </ul>
        </>
      ) : null}
      {records === null && !error ? <p role="status">正在读取记录…</p> : null}
    </div>
  );
}

export function RecordDetailPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const [record, setRecord] = useState<RecordDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<RecordDetail>(`/api/records/${id}`)
      .then(setRecord)
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "打不开这份记录。"));
  }, [id]);

  if (error) {
    return (
      <div className="page">
        <Notice kind="error">
          <p>{error}</p>
          <p>
            <Link to="/records">返回练习记录</Link>
          </p>
        </Notice>
      </div>
    );
  }
  if (!record) {
    return (
      <div className="page">
        <p role="status">正在打开解析…</p>
      </div>
    );
  }
  const result = record.result;
  return (
    <div className="page">
      <p className="eyebrow">解析</p>
      <h1>
        {record.kind === "paper" ? "一套卷" : "练习"} · {record.stage} · {record.subject || record.topic || "练习"}
        {record.variant ? ` · ${record.variant}` : ""}
      </h1>
      <p className="score">{scoreLine(record.score, record.total, record.ratio)}</p>
      <p className="lead">
        {formatWhen(record.submitted_at)} · {record.count} 题 · 难度{record.difficulty}
        {record.topic ? ` · ${record.topic}` : ""}
      </p>
      {record.kind === "paper" ? null : <PaperExport practiceId={record.id} />}
      {result.detail_note ? <Notice kind="info">{result.detail_note}</Notice> : null}
      {result.knowledge_points.length > 0 ? (
        <p className="hint">考查：{result.knowledge_points.join("、")}</p>
      ) : null}
      {result.assumptions.length > 0 ? <p className="hint">出题假定：{result.assumptions.join("；")}</p> : null}
      {result.items.map((item, index) => (
        <article className={`question ${item.correct ? "is-correct" : "is-wrong"}`} key={item.id}>
          <header>
            <span>第 {index + 1} 题</span>
            <span>{TYPE_LABEL[item.type]}</span>
            <span className={item.correct ? "mark-ok" : "mark-bad"}>{judgement(item)}</span>
            <span>
              {trimNumber(item.score)} / {trimNumber(item.max_score)}
            </span>
          </header>
          <MathText className="stem" text={item.stem} />
          {item.options.length > 0 ? (
            <ul className="review-options">
              {item.options.map((option) => (
                <li key={option.key}>
                  <strong>{option.key}.</strong> <MathText text={option.text} />
                </li>
              ))}
            </ul>
          ) : null}
          <div>
            <strong>你的作答：</strong>
            {item.user_answer || "（未作答）"}
          </div>
          <div>
            <strong>参考答案：</strong>
            <MathText text={item.answer} />
          </div>
          {item.accepted_answers.length > 0 ? <p>其他可接受写法：{item.accepted_answers.join("、")}</p> : null}
          {item.rubric ? (
            <p>
              <strong>评分要点：</strong>
              {item.rubric}
            </p>
          ) : null}
          {item.comment ? <p className="hint">{item.comment}</p> : null}
          <div>
            <strong>解析</strong>
            <MathText text={item.explanation} />
          </div>
          {item.knowledge_point ? <p className="hint">知识点：{item.knowledge_point}</p> : null}
        </article>
      ))}
      <p className="actions">
        <Link className="btn btn-primary" to={me?.role === "examinee" ? "/papers" : record.kind === "paper" ? "/papers/new" : "/practice"}>
          {me?.role === "examinee" ? "继续练习" : record.kind === "paper" ? "再出一套正式卷" : "再出几道练习"}
        </Link>
        <Link className="btn btn-ghost" to="/records">
          返回记录
        </Link>
      </p>
    </div>
  );
}
