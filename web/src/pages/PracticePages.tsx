import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { ExamTypePicker } from "../exam-type";
import { PaperExport } from "../export";
import { MathText } from "../math";
import { QuestionSwap } from "../swap";
import { DIFFICULTIES, QUESTION_TYPES, STAGES, TYPE_LABEL, type PracticeSheet, type PublicQuestion } from "../types";
import { Notice, PulseDots } from "../ui";

const emptyAnswers = (questions: PublicQuestion[]) =>
  Object.fromEntries(questions.map((question) => [question.id, ""])) as Record<number, string>;

export function PracticeNewPage() {
  const navigate = useNavigate();
  const { me } = useAuth();
  const [stage, setStage] = useState<(typeof STAGES)[number]>("高中");
  const [audience, setAudience] = useState("");
  const [grade, setGrade] = useState("");
  const [subject, setSubject] = useState("");
  const [topic, setTopic] = useState("");
  const [count, setCount] = useState(5);
  const [difficulty, setDifficulty] = useState<(typeof DIFFICULTIES)[number]>("中");
  const [types, setTypes] = useState<string[]>([]);
  const [notes, setNotes] = useState("");
  const [examType, setExamType] = useState("");
  const [scope, setScope] = useState("");
  const [step, setStep] = useState(1);
  const [error, setError] = useState("");
  const [errorStatus, setErrorStatus] = useState(0);
  const [pending, setPending] = useState(false);

  const toggleType = (name: string) => {
    setTypes((current) => (current.includes(name) ? current.filter((item) => item !== name) : [...current, name]));
  };

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!examType.trim()) {
      setError("请选择考试类型。");
      setErrorStatus(400);
      return;
    }
    if (scope === "official") {
      setError("统一考试的题量按正式卷，请改用出一套。");
      setErrorStatus(400);
      return;
    }
    if (scope === "topic" && !topic.trim()) {
      setError("月考、期中这类考试只考一段内容，请先写明知识点范围。");
      setErrorStatus(400);
      return;
    }
    if (!subject.trim()) {
      setError("请填写学科。");
      setErrorStatus(400);
      return;
    }
    if (!Number.isInteger(count) || count < 1 || count > 20) {
      setError("题量需要是 1 到 20 的整数。");
      setErrorStatus(400);
      return;
    }
    setPending(true);
    setError("");
    setErrorStatus(0);
    try {
      const created = await api<PracticeSheet>("/api/practice", {
        method: "POST",
        body: JSON.stringify({ stage, audience, grade, subject, topic: scope === "topic" ? topic : "", count, difficulty, types, notes, exam_type: examType }),
      });
      navigate(`/practice/${created.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        setErrorStatus(err.status);
      } else {
        setError("出题失败，请稍后重试。");
      }
    } finally {
      setPending(false);
    }
  };

  if (me?.role === "examinee") {
    return (
      <div className="page">
        <Notice kind="error">
          <p>当前是做题人身份，不能出题。</p>
          <p>
            <Link to="/">在页面顶部切换为出题人</Link>，或<Link to="/papers">去做已保存的套卷</Link>。
          </p>
        </Notice>
      </div>
    );
  }

  return (
    <div className="page">
      <p className="eyebrow">出几道练习</p>
      <h1>{step === 1 ? "先选学段、学科和考试类型。" : scope === "official" ? "这类考试要出一套正式卷。" : "再定题量和题型。"}</h1>
      <p className="lead">
        {step === 1
          ? "这一步只定给谁出、出哪一科、什么考试。题量留到下一步。"
          : scope === "official"
            ? "中考、高考、高考模拟、考研和模拟考按正式卷结构出一整套，不在这里自定题量。"
            : "题量 1 到 20。不选题型时，由出题规则自行搭配。月考、期中要写明知识点范围。"}
      </p>
      {error ? (
        <Notice kind="error">
          <p>{error}</p>
          {errorStatus === 403 ? (
            <p>
              下一步：<Link to="/settings">去设置填写密钥</Link>，或<Link to="/store">去商店了解额度</Link>。
            </p>
          ) : null}
          {errorStatus === 0 || errorStatus === 422 || errorStatus >= 500 ? (
            <p>下一步：检查密钥、模型名和网络，或把题量减少后再试。</p>
          ) : null}
        </Notice>
      ) : null}
      {pending ? (
        <p className="waiting" role="status">
          正在出题，请稍候。这通常需要十几秒到一分钟，请不要重复提交。
          <PulseDots />
        </p>
      ) : null}
      <form onSubmit={onSubmit}>
        <fieldset className="plain" disabled={pending}>
          <label className="field">
            <span>学业阶段</span>
            <select value={stage} onChange={(event) => setStage(event.target.value as (typeof STAGES)[number])}>
              {STAGES.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </label>
          {stage === "自定义" ? (
            <label className="field">
              <span>对象说明</span>
              <textarea
                required
                value={audience}
                onChange={(event) => setAudience(event.target.value)}
                placeholder="例如：准备专升本的护理专业学生"
              />
            </label>
          ) : null}
          <label className="field">
            <span>学科</span>
            <input value={subject} onChange={(event) => setSubject(event.target.value)} placeholder="例如数学" />
          </label>
          <label className="field">
            <span>年级或学期</span>
            <input value={grade} onChange={(event) => setGrade(event.target.value)} placeholder="可留空，例如高一、大二上" />
          </label>
          <ExamTypePicker
            stage={stage}
            grade={grade}
            subject={subject}
            region=""
            value={examType}
            onChange={setExamType}
            allowSuggest={me?.role === "author"}
            onScope={setScope}
          />
          {step === 1 ? (
            <button
              className="btn btn-primary"
              type="button"
              onClick={() => {
                if (!examType.trim() || !subject.trim()) {
                  setError(!subject.trim() ? "请填写学科。" : "请选择考试类型。");
                  setErrorStatus(400);
                  return;
                }
                setError("");
                setStep(2);
              }}
            >
              下一步
            </button>
          ) : scope === "official" ? (
            <div>
              <p>这类考试按正式卷结构出一套，请到「出一套正式卷」确认卷面。已填的学段、学科、年级和考试类型会带过去。</p>
              <p className="actions">
                <Link className="btn btn-primary" to={`/papers/new?${new URLSearchParams({ stage, subject, grade, exam_type: examType, step: "2" })}`}>
                  去出一套正式卷
                </Link>
                <button className="btn btn-ghost" type="button" onClick={() => setStep(1)}>
                  返回上一步
                </button>
              </p>
            </div>
          ) : (
            <>
              {scope === "topic" ? (
                <label className="field">
                  <span>知识点范围</span>
                  <input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="例如必修二前三章，或三角函数" />
                  <small>月考、期中、单元测验只考一段内容，请写明这次考到哪里。</small>
                </label>
              ) : null}
              <label className="field">
                <span>题量</span>
                <input type="number" min={1} max={20} value={count} onChange={(event) => setCount(Number(event.target.value))} />
              </label>
              <fieldset className="choice-set">
                <legend>难度</legend>
                {DIFFICULTIES.map((item) => (
                  <label key={item}>
                    <input type="radio" name="difficulty" checked={difficulty === item} onChange={() => setDifficulty(item)} />
                    {item}
                  </label>
                ))}
              </fieldset>
              <fieldset className="choice-set">
                <legend>题型（可多选，不选则按默认规则）</legend>
                {QUESTION_TYPES.map((item) => (
                  <label key={item}>
                    <input type="checkbox" checked={types.includes(item)} onChange={() => toggleType(item)} />
                    {item}
                  </label>
                ))}
              </fieldset>
              <label className="field">
                <span>补充说明</span>
                <textarea value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="可留空" />
              </label>
              <p className="actions">
                <button className="btn btn-primary" type="submit">
                  {pending ? <>正在出题<PulseDots /></> : "生成这几道练习"}
                </button>
                <button className="btn btn-ghost" type="button" onClick={() => setStep(1)}>
                  返回上一步
                </button>
              </p>
            </>
          )}
        </fieldset>
      </form>
    </div>
  );
}

export function PracticeTakePage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { me } = useAuth();
  const [sheet, setSheet] = useState<PracticeSheet | null>(null);
  const [armed, setArmed] = useState<number | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    api<PracticeSheet>(`/api/practice/${id}`)
      .then((data) => {
        if (data.status === "submitted") {
          navigate(`/records/${data.id}`, { replace: true });
          return;
        }
        setSheet(data);
        setAnswers(emptyAnswers(data.questions));
      })
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "没有找到这套题。"));
  }, [id, navigate]);

  if (error) {
    return (
      <div className="page">
        <Notice kind="error">
          <p>{error}</p>
          <p>
            <Link to="/practice">返回出几道练习</Link>
          </p>
        </Notice>
      </div>
    );
  }
  if (!sheet) {
    return (
      <div className="page">
        <p role="status">正在打开题目…</p>
      </div>
    );
  }

  const blankCount = sheet.questions.filter((question) => !answers[question.id]?.trim()).length;

  const submit = async () => {
    setPending(true);
    setError("");
    try {
      await api(`/api/practice/${sheet.id}/submit`, {
        method: "POST",
        body: JSON.stringify({
          answers: sheet.questions.map((question) => ({ id: question.id, value: answers[question.id] ?? "" })),
        }),
      });
      navigate(`/records/${sheet.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "提交失败，请稍后重试。答案还在页面上。");
    } finally {
      setPending(false);
    }
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (blankCount > 0 && !confirming) {
      setConfirming(true);
      return;
    }
    void submit();
  };

  return (
    <div className="page">
      <p className="eyebrow">练习作答</p>
      <h1>
        {sheet.stage}
        {sheet.grade ? ` · ${sheet.grade}` : ""} · {sheet.subject || sheet.topic}
      </h1>
      <p className="lead">
        共 {sheet.count} 题 · 难度{sheet.difficulty}
        {sheet.topic ? ` · ${sheet.topic}` : ""}。提交前不显示答案和解析。
      </p>
      <PaperExport practiceId={sheet.id} answersHidden />
      {error ? <Notice kind="error">{error}</Notice> : null}
      {confirming ? (
        <Notice kind="info">还有 {blankCount} 题没填写。未作答会计为不正确。可以返回修改，或再次点击提交。</Notice>
      ) : null}
      <form onSubmit={onSubmit}>
        <fieldset className="plain" disabled={pending}>
          {sheet.questions.map((question, index) => (
            <article className={armed === question.id ? "question is-armed" : "question"} key={question.id} onClick={() => setArmed(question.id)}>
              <header>
                <span>第 {index + 1} 题</span>
                <span>{TYPE_LABEL[question.type]}</span>
                <span>{question.difficulty}</span>
              </header>
              {me?.role === "author" ? (
                <QuestionSwap
                  kind="practice"
                  sheetId={sheet.id}
                  questionId={question.id}
                  canUndo={sheet.undo_ids?.includes(question.id)}
                  onReplaced={() => void api<PracticeSheet>(`/api/practice/${id}`).then(setSheet)}
                />
              ) : null}
              <MathText className="stem" text={question.stem} />
              {question.type === "single_choice" ? (
                <div className="options">
                  {question.options.map((option) => (
                    <label className="choice" key={option.key}>
                      <input
                        type="radio"
                        name={`q-${question.id}`}
                        checked={answers[question.id] === option.key}
                        onChange={() => {
                          setConfirming(false);
                          setAnswers((current) => ({ ...current, [question.id]: option.key }));
                        }}
                      />
                      <span>{option.key}</span>
                      <MathText text={option.text} />
                    </label>
                  ))}
                </div>
              ) : (
                <textarea
                  value={answers[question.id] ?? ""}
                  rows={question.type === "short_answer" ? 5 : 2}
                  placeholder={question.type === "short_answer" ? "写出要点" : "填写答案"}
                  onChange={(event) => {
                    setConfirming(false);
                    setAnswers((current) => ({ ...current, [question.id]: event.target.value }));
                  }}
                />
              )}
            </article>
          ))}
        </fieldset>
        <div className="submit-bar">
          <button className="btn btn-primary" type="submit" disabled={pending}>
            {pending ? "正在批改…" : confirming ? "仍要提交" : "提交并查看解析"}
          </button>
        </div>
      </form>
    </div>
  );
}
