import { useEffect, useState } from "react";
import { ApiError, api } from "./api";
import { MathText } from "./math";
import { TYPE_LABEL } from "./types";
import { Notice, PulseDots } from "./ui";

interface Candidate {
  candidate_id: number;
  point_summary: string;
  question: {
    stem: string;
    type: string;
    options: { key: string; text: string }[];
    max_score?: number;
  };
}

export function QuestionSwap({
  kind,
  sheetId,
  questionId,
  canUndo,
  onReplaced,
}: {
  kind: "practice" | "papers";
  sheetId: number;
  questionId: number;
  canUndo?: boolean;
  onReplaced: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [revealed, setRevealed] = useState<Record<number, { answer: string; explanation: string }>>({});
  const [error, setError] = useState("");
  const [pending, setPending] = useState("");

  useEffect(() => {
    if (!open) {
      return;
    }
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [open]);

  const root = `/api/${kind}/${sheetId}/questions/${questionId}`;

  const openPanel = async () => {
    setOpen(true);
    setPending("load");
    setError("");
    try {
      const data = await api<{ candidates: Candidate[] }>(`${root}/alternatives`, { method: "POST" });
      setCandidates(data.candidates);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "换题失败。");
    } finally {
      setPending("");
    }
  };

  const closePanel = () => {
    if (candidates.length && !window.confirm("候选题还没有切换。收起后页面不再保留这 5 道题，再次打开会再请求模型 1 次。")) {
      return;
    }
    setOpen(false);
    setCandidates([]);
    setRevealed({});
  };

  const useCandidate = async (candidateId: number) => {
    setPending(String(candidateId));
    setError("");
    try {
      await api(`${root}/replace`, { method: "POST", body: JSON.stringify({ candidate_id: candidateId }) });
      setOpen(false);
      setCandidates([]);
      onReplaced();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "没有换成这道题。");
    } finally {
      setPending("");
    }
  };

  const undo = async () => {
    setPending("undo");
    setError("");
    try {
      await api(`${root}/undo-replace`, { method: "POST" });
      onReplaced();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "这道题没有可以收回的原题。");
    } finally {
      setPending("");
    }
  };

  const reveal = async (candidateId: number) => {
    try {
      const data = await api<{ answer: string; explanation: string }>(`${root}/alternatives/${candidateId}`);
      setRevealed((current) => ({ ...current, [candidateId]: data }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "暂时看不到这道候选题的答案。");
    }
  };

  return (
    <div className={open ? "swap is-open" : "swap"}>
      <div className="swap-tools">
        <button className="btn btn-ghost swap-btn" type="button" onClick={() => void (open ? closePanel() : openPanel())}>
          {open ? "收起" : "换一换"}
        </button>
        {canUndo ? (
          <button className="text-btn" type="button" onClick={() => void undo()}>
            {pending === "undo" ? "正在收回…" : "收回原题"}
          </button>
        ) : null}
      </div>
      {open ? (
        <div className="swap-panel">
          <p>本次请求模型 1 次，成功后才扣 1 次额度。五道题与当前题的题型、分值和考点相同。带共享材料的题只换题目，不换材料。</p>
          {pending === "load" ? (
            <p className="waiting" role="status">
              正在准备 5 道候选题
              <PulseDots />
            </p>
          ) : null}
          {error ? <Notice kind="error">{error}</Notice> : null}
          {candidates.map((item) => (
            <article key={item.candidate_id}>
              <p className="hint">{item.point_summary}</p>
              <p>
                {TYPE_LABEL[item.question.type] || item.question.type}
                {item.question.max_score ? ` · ${item.question.max_score} 分` : ""}
              </p>
              <MathText text={item.question.stem} />
              {item.question.options.map((option) => (
                <p key={option.key}>
                  {option.key}. <MathText text={option.text} />
                </p>
              ))}
              <p className="actions">
                <button className="btn btn-primary" type="button" disabled={pending !== ""} onClick={() => void useCandidate(item.candidate_id)}>
                  切换
                </button>
                <button className="btn btn-ghost" type="button" onClick={() => void reveal(item.candidate_id)}>
                  核对答案
                </button>
              </p>
              {revealed[item.candidate_id] ? (
                <p>
                  参考答案：{revealed[item.candidate_id].answer}
                  {revealed[item.candidate_id].explanation ? `。${revealed[item.candidate_id].explanation}` : ""}
                </p>
              ) : null}
            </article>
          ))}
        </div>
      ) : error && !open ? (
        <Notice kind="error">{error}</Notice>
      ) : null}
    </div>
  );
}
