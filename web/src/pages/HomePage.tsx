import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { formatWhen, recordPath, scoreLine } from "../format";
import type { RecordSummary } from "../types";

export function HomePage() {
  const { me, meta } = useAuth();
  const [records, setRecords] = useState<RecordSummary[]>([]);
  const [papers, setPapers] = useState<RecordSummary[]>([]);
  const [failed, setFailed] = useState("");

  useEffect(() => {
    api<{ records: RecordSummary[] }>("/api/records")
      .then((data) => setRecords(data.records))
      .catch(() => setFailed("记录暂时没有加载出来。可以稍后刷新。"));
    api<{ papers: RecordSummary[] }>("/api/papers")
      .then((data) => setPapers(data.papers))
      .catch(() => undefined);
  }, []);

  const ready = Boolean(me?.has_key || (me && me.quota_remaining > 0));
  const practiceReady = papers.some((item) => item.practice_status === "ready_for_practice" || item.practice_status === "attempt");

  return (
    <div className="page">
      <p className="eyebrow">今天练哪一阶</p>
      <h1>{me?.role === "examinee" ? "做已经保存的套卷。" : "先选出一条路。"}</h1>
      <p className="lead">
        {meta.name}把「出几道练习」和「出一套正式卷」分开。作答提交后才看解析。账号、密钥和记录都留在这台电脑上。
      </p>
      {records.length === 0 ? (
        <ol className="steps">
          <li>注册并登录。这一步已经完成。</li>
          <li>准备出题方式：填写自己的密钥，或开通模拟额度。密钥和额度有一项就能出题。</li>
          <li>再选出几道练习，或出一套正式卷。</li>
        </ol>
      ) : null}
      <div className="meters">
        <div>
          <span>密钥</span>
          <strong>{me?.has_key ? me.key_hint : "未保存"}</strong>
        </div>
        <div>
          <span>模拟额度</span>
          <strong>{me?.quota_remaining ?? 0} 次</strong>
        </div>
      </div>
      <p className="hint">密钥和额度有一项就能出题。</p>
      {failed ? <p className="hint">{failed}</p> : null}
      {me?.role === "examinee" ? (
        <section>
          {practiceReady ? (
            <p className="actions">
              <Link className="btn btn-primary" to="/papers">
                去做已有套卷
              </Link>
            </p>
          ) : (
            <div className="empty">
              <p>还没有可练习的套卷。请先在页面顶部切换为出题人，出一套正式卷或出几道练习，再把套卷点「保存为可练习」。系统不会自动出题。</p>
              <p>
                <Link to="/papers">查看套卷列表</Link>
              </p>
            </div>
          )}
        </section>
      ) : ready ? (
        <div className="role-choice">
          <Link className="role-card" to="/practice">
            <strong>出几道练习</strong>
            <span>自己选题量、难度和题型，生成一小份可当场做完的练习。适合专项或限范围训练。</span>
          </Link>
          <Link className="role-card" to="/papers/new">
            <strong>出一套正式卷</strong>
            <span>按考试结构先确认卷面，再分批生成一整套模拟卷。</span>
          </Link>
        </div>
      ) : (
        <section>
          <div className="role-choice">
            <div className="role-card is-muted">
              <strong>出几道练习</strong>
              <span>自己选题量、难度和题型。先准备密钥或额度，再进入。</span>
            </div>
            <div className="role-card is-muted">
              <strong>出一套正式卷</strong>
              <span>按考试结构确认卷面后再生成。先准备密钥或额度，再进入。</span>
            </div>
          </div>
          <p className="actions">
            <Link className="btn btn-primary" to="/settings">
              填写密钥
            </Link>
            <Link className="btn btn-ghost" to="/store">
              了解模拟额度
            </Link>
          </p>
        </section>
      )}
      {me?.role !== "examinee" && ready ? (
        <p className="actions">
          <Link to="/store">商店</Link>
          <Link to="/settings">设置</Link>
        </p>
      ) : null}
      <section>
        <p className="section-label">最近的记录</p>
        {records.length === 0 ? (
          <p className="empty">还没有记录。准备好密钥或模拟额度后，选出几道练习，或出一套正式卷。</p>
        ) : (
          <ul className="record-list">
            {records.slice(0, 5).map((record) => (
              <li key={record.id}>
                <Link to={recordPath(record)}>
                  <strong>
                    {record.kind === "paper" ? "一套卷" : "练习"} · {record.stage} · {record.subject || record.topic || "未命名"}
                  </strong>
                  <span>{formatWhen(record.created_at)}</span>
                  <span>
                    {record.status === "submitted"
                      ? scoreLine(record.score, record.total, record.ratio)
                      : record.status === "partial"
                        ? "生成未完成，可以继续"
                        : "未交卷，可以继续"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
