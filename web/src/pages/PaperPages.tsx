import { FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { ExamTypePicker } from "../exam-type";
import { recordPath } from "../format";
import { MathText } from "../math";
import { QuestionSwap } from "../swap";
import { STAGES, TYPE_LABEL, type RecordSummary } from "../types";
import { Notice, PulseDots } from "../ui";

interface Slot {
  type: string;
  max_score: number;
  text_instead?: boolean;
}

interface Section {
  name: string;
  items: Slot[];
  excluded?: boolean;
  exclude_reason?: string;
  shared_material?: boolean;
  bank_size?: number;
  text_instead?: boolean;
  writing_practice?: boolean;
  score_pending?: boolean;
  pending_note?: string;
  partial_points?: number | null;
}

interface PresetPaper {
  total_score: number;
  duration_minutes: number | null;
  batch_count: number;
  completeness: string;
  source_note: string;
  framework_note?: string;
  scoring_notes?: string[];
  multiple_rule: string;
  sections: Section[];
}

interface PresetResponse {
  subjects: string[];
  variants: string[];
  variant: string;
  paper: PresetPaper;
}

interface PaperQuestion {
  id: number;
  section: string;
  type: string;
  stem: string;
  options: { key: string; text: string }[];
  option_bank: { key: string; text: string }[];
  max_score: number;
  material_id: string;
  knowledge_point: string;
  parts: { id: string; stem: string; max_score: number }[];
}

interface BatchState {
  index: number;
  section: string;
  status: string;
  error: string;
}

interface PaperView {
  id: number;
  status: string;
  total_score: number;
  question_count: number;
  stage: string;
  subject: string;
  topic: string;
  variant: string;
  exam_type: string;
  practice_status: string;
  framework_note: string;
  source_note: string;
  scoring_notes: string[];
  duration_minutes: number | null;
  materials: { id: string; title: string; text: string }[];
  multiple_rule: string;
  can_edit: boolean;
  undo_ids?: number[];
  subjective_calls: number;
  questions: PaperQuestion[];
  batches: BatchState[];
  current: { index: number; total: number; section: string; status: string } | null;
}

const RULE_TEXT: Record<string, string> = {
  proportional: "多选：选错为 0；没有选错时，按选对个数占正确个数的比例取整。",
  cq_partial: "多选：全对得满分；没有选错但不全对时得部分分；选错为 0。",
  exact: "多选：必须全部选对才得分，否则为 0。",
};

const COMPLETENESS: Record<string, string> = {
  verified: "结构来自已核对的公开卷面，仍是模拟卷，不是原题。",
  partial: "有的分值还待核对，生成前可以改。",
  example: "这是练习示例，不是正式大纲卷。",
  custom_only: "没有套用某一份正式卷。请自己添加大题，不要写成正式大纲卷或大学官方考试卷。",
};

const QUESTION_TYPE_OPTIONS = Object.keys(TYPE_LABEL);
const runningJobs = new Map<string, Promise<void>>();

async function runBatches(id: string, mode: "next" | "retry") {
  let step = mode;
  for (let guard = 0; guard < 40; guard += 1) {
    const view = await api<PaperView>(`/api/papers/${id}`);
    if (view.status === "ready" || view.status === "draft") {
      return;
    }
    const failed = view.batches.find((batch) => batch.status === "failed");
    if (failed && step !== "retry") {
      throw new ApiError(409, failed.error || "有一批没有生成成功。已生成的题会保留，失败的这一批没有扣额度。");
    }
    await api(`/api/papers/${id}/${step}`, { method: "POST" });
    step = "next";
  }
}

function ensureJob(id: string, mode: "next" | "retry") {
  const activeKey = [...runningJobs.keys()].find((item) => item.startsWith(`${id}:`));
  if (activeKey) {
    return runningJobs.get(activeKey)!;
  }
  const key = `${id}:${mode}`;
  const job = runBatches(id, mode).finally(() => {
    if (runningJobs.get(key) === job) {
      runningJobs.delete(key);
    }
  });
  runningJobs.set(key, job);
  return job;
}

function includedItems(sections: Section[]) {
  return sections.filter((section) => !section.excluded).flatMap((section) => section.items);
}

function scoreOf(sections: Section[]) {
  const total = includedItems(sections).reduce((sum, item) => sum + Number(item.max_score), 0);
  return Math.round(total * 100) / 100;
}

function batchesOf(sections: Section[]) {
  let count = 0;
  for (const section of sections) {
    if (section.excluded || section.items.length === 0) {
      continue;
    }
    if (section.shared_material) {
      count += 1;
      continue;
    }
    let chunk = 0;
    for (const item of section.items) {
      const heavy = item.type === "problem_solving" || item.type === "writing" || item.type === "short_answer";
      if (heavy) {
        if (chunk) {
          count += 1;
          chunk = 0;
        }
        count += 1;
        continue;
      }
      if (chunk >= 4) {
        count += 1;
        chunk = 0;
      }
      chunk += 1;
    }
    if (chunk) {
      count += 1;
    }
  }
  return count;
}

function sameShape(section: Section) {
  const first = section.items[0];
  if (!first) {
    return null;
  }
  return section.items.every((item) => item.type === first.type && Number(item.max_score) === Number(first.max_score)) ? first : null;
}

export function PapersPage() {
  const { me } = useAuth();
  const [papers, setPapers] = useState<RecordSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ papers: RecordSummary[] }>("/api/papers")
      .then((data) => setPapers(data.papers))
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "套卷没有加载出来。"));
  }, []);

  const published = (papers || []).some((item) => item.practice_status === "ready_for_practice" || item.practice_status === "attempt");

  return (
    <div className="page">
      <p className="eyebrow">一套卷</p>
      <h1>{me?.role === "examinee" ? "可练习的套卷" : "已出的套卷"}</h1>
      {me?.role === "author" ? (
        <p className="actions">
          <Link className="btn btn-primary" to="/papers/new">
            出一套正式卷
          </Link>
        </p>
      ) : null}
      {error ? <Notice kind="error">{error}</Notice> : null}
      {papers && papers.length === 0 ? (
        <div className="empty">
          {me?.role === "examinee" ? (
            <p>还没有可练习的套卷。请在页面顶部切换为出题人，出一套正式卷或出几道练习，再点「保存为可练习」。系统不会自动出题。</p>
          ) : (
            <p>还没有套卷。去出一套正式卷，确认结构后再生成。听力默认不生成。</p>
          )}
        </div>
      ) : null}
      {me?.role === "examinee" && papers && papers.length > 0 && !published ? (
        <Notice kind="info">还没有保存为可练习的套卷。请切换为出题人，生成并保存后再来做。</Notice>
      ) : null}
      {papers && papers.length > 0 ? (
        <ul className="record-list">
          {papers.map((item) => (
            <li key={item.id}>
              <Link to={recordPath(item)}>
                <strong>
                  一套卷 · {item.stage} · {item.subject || "未命名"}
                  {item.variant ? ` · ${item.variant}` : ""}
                </strong>
                <span>
                  {item.exam_type || "未填考试类型"}
                  {item.total ? ` · 满分 ${item.total}` : ""}
                </span>
                <span>{paperStatus(item)}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function paperStatus(item: RecordSummary) {
  if (item.status === "submitted") {
    return "已提交";
  }
  if (item.status === "partial") {
    return "生成未完成，可以继续";
  }
  if (item.practice_status === "attempt") {
    return "未提交，可以继续作答";
  }
  if (item.practice_status === "ready_for_practice") {
    return "已保存，可以练习";
  }
  if (item.practice_status === "editing") {
    return "未发布，做题人还不能作答";
  }
  return "可以继续";
}

export function PaperNewPage() {
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { me } = useAuth();
  const requestedStage = search.get("stage");
  const [stage, setStage] = useState<(typeof STAGES)[number]>(STAGES.includes(requestedStage as (typeof STAGES)[number]) ? (requestedStage as (typeof STAGES)[number]) : "高中");
  const [audience, setAudience] = useState("");
  const [grade, setGrade] = useState(search.get("grade") || "");
  const [subject, setSubject] = useState(search.get("subject") || "数学");
  const [customSubject, setCustomSubject] = useState(false);
  const [variant, setVariant] = useState("");
  const [examType, setExamType] = useState(search.get("exam_type") || "高考");
  const [scope, setScope] = useState("");
  const [topic, setTopic] = useState("");
  const [notes, setNotes] = useState("");
  const [subjects, setSubjects] = useState<string[]>([]);
  const [variants, setVariants] = useState<string[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [meta, setMeta] = useState<PresetPaper | null>(null);
  const [rule, setRule] = useState("proportional");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [step, setStep] = useState(search.get("step") === "2" && search.get("exam_type") ? 2 : 1);

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({ stage, subject, variant, exam_type: examType });
    api<PresetResponse>(`/api/paper-presets?${params}`)
      .then((data) => {
        if (!active) {
          return;
        }
        setSubjects(data.subjects);
        setVariants(data.variants);
        if (!customSubject && data.subjects.length && !data.subjects.includes(subject)) {
          setSubject(data.subjects[0]);
          return;
        }
        if (data.variant && data.variant !== variant) {
          setVariant(data.variant);
        }
        setSections(data.paper.sections || []);
        setMeta(data.paper);
        setRule(data.paper.multiple_rule || "proportional");
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : "卷面结构没有加载出来。");
        }
      });
    return () => {
      active = false;
    };
  }, [stage, subject, variant, examType, customSubject]);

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

  const total = scoreOf(sections);
  const calls = batchesOf(sections);
  const partial = sections.find((section) => section.partial_points != null)?.partial_points;
  const structureLocked = scope === "official" && meta != null && meta.completeness !== "custom_only";

  const updateSection = (index: number, next: Section) => {
    setSections((current) => current.map((section, sectionIndex) => (sectionIndex === index ? next : section)));
  };

  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (!examType.trim()) {
      setError("请选择考试类型。");
      return;
    }
    if (!subject.trim()) {
      setError("请填写科目。");
      return;
    }
    if (scope === "topic" && !topic.trim()) {
      setError("月考、期中这类考试只考一段内容，请先写明知识点范围。");
      return;
    }
    if (calls < 1) {
      setError("请先确认至少一道要生成的题。");
      return;
    }
    setPending(true);
    setError("");
    try {
      const created = await api<{ id: number }>("/api/papers", {
        method: "POST",
        body: JSON.stringify({
          stage,
          audience,
          grade,
          subject,
          topic: scope === "topic" ? topic : "",
          notes,
          variant,
          exam_type: examType,
          multiple_rule: rule,
          sections,
        }),
      });
      navigate(`/papers/${created.id}`, { state: { autostart: true } });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "没有创建这套卷。");
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="page">
      <p className="eyebrow">出一套正式卷</p>
      <h1>{step === 1 ? "先选学段、学科和考试类型。" : "确认卷面，再分批生成。"}</h1>
      <p className="lead">这是按公开结构整理的模拟卷，不是官方原卷，也不收录真题。听力默认不生成，没有音频。</p>
      {error ? <Notice kind="error">{error}</Notice> : null}
      <form onSubmit={create}>
        <label className="field">
          <span>学业阶段</span>
          <select
            value={stage}
            onChange={(event) => {
              setStage(event.target.value as (typeof STAGES)[number]);
              setSubject("");
              setVariant("");
              setCustomSubject(false);
            }}
          >
            {STAGES.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        {stage === "自定义" ? (
          <label className="field">
            <span>对象说明</span>
            <textarea required value={audience} onChange={(event) => setAudience(event.target.value)} />
          </label>
        ) : null}
        <label className="field">
            <span>科目</span>
            {subjects.length && !customSubject ? (
              <select
                value={subjects.includes(subject) ? subject : "__other"}
                onChange={(event) => {
                  if (event.target.value === "__other") {
                    setCustomSubject(true);
                    setSubject("");
                    return;
                  }
                  setSubject(event.target.value);
                  setVariant("");
                }}
              >
                {subjects.map((item) => (
                  <option key={item}>{item}</option>
                ))}
                <option value="__other">其他科目</option>
              </select>
            ) : (
              <input value={subject} onChange={(event) => setSubject(event.target.value)} placeholder="填写科目" />
            )}
          </label>
        <label className="field">
          <span>年级或学期</span>
          <input value={grade} onChange={(event) => setGrade(event.target.value)} placeholder="可留空，例如高三" />
        </label>
        <ExamTypePicker
          stage={stage}
          grade={grade}
          subject={subject}
          region={variant}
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
                setError(!subject.trim() ? "请填写科目。" : "请选择考试类型。");
                return;
              }
              setError("");
              setStep(2);
            }}
          >
            下一步
          </button>
        ) : null}
        {step === 2 ? (
        <>
        <label className="field">
          <span>卷种或地区</span>
          {variants.length ? (
            <select value={variant} onChange={(event) => setVariant(event.target.value)}>
              {variants.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          ) : (
            <input value={variant} onChange={(event) => setVariant(event.target.value)} placeholder="可留空" />
          )}
        </label>
        {scope === "topic" ? (
          <label className="field">
            <span>知识点范围</span>
            <input value={topic} onChange={(event) => setTopic(event.target.value)} placeholder="例如必修二前三章，或三角函数" />
            <small>月考、期中、单元测验只考一段内容，请写明这次考到哪里。</small>
          </label>
        ) : null}
        <label className="field">
          <span>补充说明</span>
          <textarea value={notes} onChange={(event) => setNotes(event.target.value)} />
        </label>
        <section className="structure">
          <p className="section-label">卷面结构</p>
          <p>
            满分 {total}
            {meta?.duration_minutes ? ` · ${meta.duration_minutes} 分钟` : " · 时长未标明"} · 预计请求模型 {calls} 次
          </p>
          <p className="hint">使用平台额度时，只有成功的一批才扣 1 次。自备密钥不扣平台额度，但仍会按这个次数请求。失败的一批不扣，可以单独重试。</p>
          {meta ? <p>{COMPLETENESS[meta.completeness] || meta.completeness}</p> : null}
          {meta?.framework_note ? <p>{meta.framework_note}</p> : null}
          {structureLocked ? (
            <p>
              {RULE_TEXT[rule] || rule}
              {rule === "cq_partial" ? `未错选时得 ${partial ?? 3} 分。` : ""}
            </p>
          ) : (
            <label className="field">
              <span>多选评分</span>
              <select value={rule} onChange={(event) => setRule(event.target.value)}>
                <option value="proportional">按选对个数给部分分，错选为 0</option>
                <option value="cq_partial">全对满分，未错选得部分分，错选为 0</option>
                <option value="exact">必须全部选对才得分</option>
              </select>
              <small>{RULE_TEXT[rule]}</small>
            </label>
          )}
          {!structureLocked && rule === "cq_partial" ? (
            <label className="field">
              <span>未错选时的部分分</span>
              <input
                type="number"
                min={0}
                step="0.5"
                value={partial ?? 3}
                onChange={(event) => {
                  const value = Number(event.target.value);
                  setSections((current) =>
                    current.map((section, index) => (index === current.findIndex((item) => item.items.some((slot) => slot.type === "multiple_choice")) ? { ...section, partial_points: value } : section)),
                  );
                }}
              />
            </label>
          ) : null}
          {structureLocked ? <p className="hint">题量和题型按正式卷，不再另改。待核对的分值仍可改。</p> : null}
          {sections.map((section, index) => {
            const scoreOpen = !structureLocked || Boolean(section.score_pending || section.pending_note);
            return (
            <article className="section-card" key={`${section.name}-${index}`}>
              <h2>{section.name}</h2>
              {section.name.includes("听力") ? (
                <p>本期不生成。没有音频，不能改回生成。</p>
              ) : structureLocked ? null : (
                <label>
                  <input
                    type="checkbox"
                    checked={!section.excluded}
                    onChange={(event) => updateSection(index, { ...section, excluded: !event.target.checked, exclude_reason: event.target.checked ? "" : "本期不生成" })}
                  />
                  本期生成
                </label>
              )}
              {section.excluded ? <p className="hint">{section.exclude_reason || "本期不生成"}</p> : null}
              {!section.excluded && sameShape(section) ? (
                <div className="inline-fields">
                  <label className="field">
                    <span>题型</span>
                    <strong>{TYPE_LABEL[sameShape(section)!.type] || sameShape(section)!.type}</strong>
                  </label>
                  <label className="field">
                    <span>道数</span>
                    {structureLocked ? (
                      <strong>{section.items.length} 道</strong>
                    ) : (
                      <input
                        type="number"
                        min={1}
                        max={40}
                        value={section.items.length}
                        onChange={(event) => {
                          const count = Math.max(1, Math.min(40, Number(event.target.value) || 1));
                          const sample = section.items[0];
                          const items = Array.from({ length: count }, (_, itemIndex) => section.items[itemIndex] || { ...sample });
                          updateSection(index, { ...section, items });
                        }}
                      />
                    )}
                  </label>
                  <label className="field">
                    <span>每题分值</span>
                    {scoreOpen ? (
                      <input
                        type="number"
                        min={0.5}
                        step="0.5"
                        value={sameShape(section)!.max_score}
                        onChange={(event) => {
                          const maxScore = Number(event.target.value);
                          updateSection(index, { ...section, items: section.items.map((item) => ({ ...item, max_score: maxScore })) });
                        }}
                      />
                    ) : (
                      <strong>{sameShape(section)!.max_score} 分</strong>
                    )}
                  </label>
                </div>
              ) : null}
              {!section.excluded && !sameShape(section)
                ? section.items.map((item, itemIndex) => (
                    <div className="inline-fields" key={`${item.type}-${itemIndex}`}>
                      <span>
                        第 {itemIndex + 1} 题 · {TYPE_LABEL[item.type] || item.type}
                      </span>
                      <label className="field">
                        <span>分值</span>
                        {scoreOpen ? (
                          <input
                            type="number"
                            min={0.5}
                            step="0.5"
                            value={item.max_score}
                            onChange={(event) => {
                              const maxScore = Number(event.target.value);
                              updateSection(index, {
                                ...section,
                                items: section.items.map((slot, slotIndex) => (slotIndex === itemIndex ? { ...slot, max_score: maxScore } : slot)),
                              });
                            }}
                          />
                        ) : (
                          <strong>{item.max_score} 分</strong>
                        )}
                      </label>
                    </div>
                  ))
                : null}
              {section.score_pending || section.pending_note ? <p className="hint">{section.pending_note || "分值待核对，可以修改。"}</p> : null}
              {section.writing_practice ? (
                <p className="hint">{structureLocked ? "写作练习，非正式阅卷。" : "写作练习，非正式阅卷。可以取消「本期生成」。"}</p>
              ) : null}
              {section.text_instead ? <p className="hint">作图题本期改为文字作答。</p> : null}
            </article>
            );
          })}
          {structureLocked ? null : (
            <AddSection
              onAdd={(section) => setSections((current) => [...current, section])}
            />
          )}
        </section>
        {meta?.source_note ? <p className="hint">{meta.source_note}</p> : null}
        {(meta?.scoring_notes || []).map((note) => (
          <p key={note} className="hint">
            {note}
          </p>
        ))}
        <p className="hint">预计请求模型 {calls} 次。只有生成成功的批次会计入额度。</p>
        <p className="actions">
          <button className="btn btn-primary" type="submit" disabled={pending || calls < 1}>
            {pending ? <>正在创建<PulseDots /></> : `确认结构并生成（${calls} 批）`}
          </button>
          <button className="btn btn-ghost" type="button" onClick={() => setStep(1)}>
            返回上一步
          </button>
        </p>
        </>
        ) : null}
      </form>
    </div>
  );
}

function AddSection({ onAdd }: { onAdd: (section: Section) => void }) {
  const [name, setName] = useState("");
  const [type, setType] = useState("single_choice");
  const [count, setCount] = useState(1);
  const [score, setScore] = useState(5);

  return (
    <div className="section-card">
      <h2>添加大题</h2>
      <div className="inline-fields">
        <label className="field">
          <span>大题名称</span>
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="例如解答题" />
        </label>
        <label className="field">
          <span>题型</span>
          <select value={type} onChange={(event) => setType(event.target.value)}>
            {QUESTION_TYPE_OPTIONS.map((item) => (
              <option key={item} value={item}>
                {TYPE_LABEL[item]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>道数</span>
          <input type="number" min={1} max={20} value={count} onChange={(event) => setCount(Number(event.target.value))} />
        </label>
        <label className="field">
          <span>每题分值</span>
          <input type="number" min={0.5} step="0.5" value={score} onChange={(event) => setScore(Number(event.target.value))} />
        </label>
        <button
          className="btn btn-ghost"
          type="button"
          onClick={() => {
            if (!name.trim() || count < 1 || score <= 0) {
              return;
            }
            onAdd({
              name: name.trim(),
              items: Array.from({ length: count }, () => ({ type, max_score: score })),
              writing_practice: type === "writing",
            });
            setName("");
          }}
        >
          加入卷面
        </button>
      </div>
    </div>
  );
}

export function PaperWorkPage() {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { me } = useAuth();
  const [paper, setPaper] = useState<PaperView | null>(null);
  const [line, setLine] = useState("");
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [needRetry, setNeedRetry] = useState(false);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [armed, setArmed] = useState<number | null>(null);
  const [selfAnswer, setSelfAnswer] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const load = async () => {
    const data = await api<PaperView>(`/api/papers/${id}`);
    setPaper(data);
    if (data.status === "submitted") {
      navigate(`/records/${data.id}`, { replace: true });
    }
    if (data.current && data.status === "partial") {
      setLine(`正在生成第 ${data.current.index} 大题：${data.current.section}（第 ${data.current.index}/${data.current.total} 批）`);
    }
    setNeedRetry(data.batches.some((batch) => batch.status === "failed"));
    return data;
  };

  const generate = async (mode: "next" | "retry") => {
    if (!id || running || runningJobs.has(`${id}:${mode}`) || [...runningJobs.keys()].some((item) => item.startsWith(`${id}:`))) {
      return;
    }
    setRunning(true);
    setError("");
    setNeedRetry(false);
    const timer = window.setInterval(() => {
      void load().catch(() => undefined);
    }, 1200);
    try {
      await ensureJob(id, mode);
      await load();
      setLine("");
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "生成中断了。已成功的题会保留。";
      setError(message);
      setNeedRetry(true);
      await load().catch(() => undefined);
    } finally {
      window.clearInterval(timer);
      setRunning(false);
    }
  };

  useEffect(() => {
    if (!id) {
      return;
    }
    let alive = true;
    const autostart = Boolean((location.state as { autostart?: boolean } | null)?.autostart);
    if (!autostart) {
      load().catch((err: unknown) => {
        if (alive) {
          setError(err instanceof ApiError ? err.message : "找不到这套卷。");
        }
      });
      return () => {
        alive = false;
      };
    }
    const timer = window.setInterval(() => {
      if (alive) {
        void load().catch(() => undefined);
      }
    }, 1200);
    setRunning(true);
    ensureJob(id, "next")
      .then(() => (alive ? load() : null))
      .catch((err: unknown) => {
        if (!alive) {
          return;
        }
        setError(err instanceof ApiError ? err.message : "生成中断了。已成功的题会保留。");
        setNeedRetry(true);
        return load();
      })
      .finally(() => {
        if (alive) {
          setRunning(false);
          setLine("");
        }
      });
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
    // 打开这套卷时只接上一次生成任务。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const publish = async () => {
    setError("");
    try {
      await api(`/api/papers/${id}/publish`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "没有保存成可练习的套卷。");
    }
  };

  const start = async () => {
    try {
      const created = await api<{ id: number }>(`/api/papers/${id}/start`, { method: "POST" });
      navigate(`/papers/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "没有开始这份练习。");
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!paper || submitting) {
      return;
    }
    if (paper.subjective_calls > 0) {
      const agreed = window.confirm(`主观题评分还会再请求模型 ${paper.subjective_calls} 次。只对成功的评分扣额度。写作按练习评分，不是正式阅卷。`);
      if (!agreed) {
        return;
      }
    }
    setSubmitting(true);
    setError("");
    const payload: { id: number; value: string; part?: string }[] = [];
    for (const question of paper.questions) {
      if (question.parts?.length) {
        for (const part of question.parts) {
          payload.push({ id: question.id, part: part.id, value: answers[`${question.id}:${part.id}`] || "" });
        }
      } else {
        payload.push({ id: question.id, value: answers[String(question.id)] || "" });
      }
    }
    try {
      await api(`/api/papers/${id}/submit`, { method: "POST", body: JSON.stringify({ answers: payload }) });
      navigate(`/records/${id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "提交失败。");
    } finally {
      setSubmitting(false);
    }
  };

  if (!paper && !error) {
    return (
      <div className="page">
        <p role="status">{line || "正在打开这套卷…"}</p>
      </div>
    );
  }

  const generating = Boolean(running || paper?.status === "partial");
  const examineeSource = me?.role === "examinee" && paper?.practice_status === "ready_for_practice";
  const authorReview = Boolean(
    paper &&
      !generating &&
      me?.role === "author" &&
      paper.status === "ready" &&
      paper.practice_status !== "ready_for_practice" &&
      !selfAnswer,
  );
  const answering = Boolean(
    paper &&
      !generating &&
      !examineeSource &&
      !authorReview &&
      (selfAnswer || paper.practice_status === "attempt") &&
      (paper.status === "ready" || paper.status === "draft"),
  );
  const phase = generating ? "正在生成" : answering ? "作答中" : examineeSource ? "可练习" : authorReview ? "待保存" : "一套卷";

  return (
    <div className="page">
      <p className="eyebrow">{phase}</p>
      <h1>
        {paper?.stage} · {paper?.subject}
        {paper?.variant ? ` · ${paper.variant}` : ""}
      </h1>
      <p className="lead">
        {paper?.exam_type} · 满分 {paper?.total_score}
        {paper?.duration_minutes ? ` · ${paper.duration_minutes} 分钟` : ""}
      </p>
      {paper?.framework_note ? <p>{paper.framework_note}</p> : null}
      {paper?.source_note ? <p className="hint">{paper.source_note}</p> : null}
      {running ? (
        <p className="waiting" role="status">
          {line || "正在生成，请不要重复点击。"}
          <PulseDots />
        </p>
      ) : null}
      {error ? <Notice kind="error">{error}</Notice> : null}
      {needRetry ? (
        <p className="actions">
          <button className="btn btn-primary" type="button" disabled={running} onClick={() => void generate("retry")}>
            只重试失败的一批
          </button>
        </p>
      ) : null}
      {paper && paper.status === "partial" && !running ? (
        <p className="actions">
          <button className="btn btn-primary" type="button" onClick={() => void generate("next")}>
            继续生成
          </button>
        </p>
      ) : null}
      {authorReview ? (
        <p className="actions">
          <button className="btn btn-primary" type="button" onClick={() => void publish()}>
            保存为可练习
          </button>
          <button className="btn btn-ghost" type="button" onClick={() => setSelfAnswer(true)}>
            自己先做一遍
          </button>
        </p>
      ) : null}
      {selfAnswer && !generating ? (
        <p className="actions">
          <button className="btn btn-ghost" type="button" onClick={() => setSelfAnswer(false)}>
            返回改卷
          </button>
        </p>
      ) : null}
      {paper?.practice_status === "ready_for_practice" && me?.role !== "examinee" ? (
        <p className="hint">已保存在这个账号里。第一期没有对外分享链接。做题人可以在「练习」里开始这份套卷。</p>
      ) : null}
      {examineeSource ? (
        <p className="actions">
          <button className="btn btn-primary" type="button" onClick={() => void start()}>
            开始练习
          </button>
        </p>
      ) : null}
      {paper && answering && !examineeSource ? (
        <form onSubmit={submit}>
          <fieldset className="plain" disabled={submitting}>
            {paper.questions.map((question, index) => {
              const material = paper.materials.find((item) => item.id && item.id === question.material_id);
              const previous = paper.questions[index - 1];
              const showMaterial = material && previous?.material_id !== question.material_id;
              const showSection = question.section && previous?.section !== question.section;
              return (
                <article
                  className={armed === question.id ? "question is-armed" : "question"}
                  key={question.id}
                  onClick={() => setArmed(question.id)}
                >
                  {showSection ? <h2>{question.section}</h2> : null}
                  {showMaterial ? (
                    <div className="material">
                      {material.title ? <strong>{material.title}</strong> : null}
                      <MathText text={material.text} />
                    </div>
                  ) : null}
                  <header>
                    <span>第 {question.id} 题</span>
                    <span>{TYPE_LABEL[question.type] || question.type}</span>
                    <span>{question.max_score} 分</span>
                  </header>
                  {question.type === "multiple_choice" ? <p className="hint">{RULE_TEXT[paper.multiple_rule]}</p> : null}
                  <MathText className="stem" text={question.stem} />
                  <AnswerFields question={question} answers={answers} setAnswers={setAnswers} />
                </article>
              );
            })}
            <button className="btn btn-primary" type="submit" disabled={submitting}>
              {submitting ? "正在评分…" : "提交"}
            </button>
          </fieldset>
        </form>
      ) : null}
      {paper && authorReview
        ? paper.questions.map((question, index) => {
            const material = paper.materials.find((item) => item.id && item.id === question.material_id);
            const previous = paper.questions[index - 1];
            const showMaterial = material && previous?.material_id !== question.material_id;
            return (
              <article
                className={armed === question.id ? "question is-armed" : "question"}
                key={question.id}
                onClick={() => setArmed(question.id)}
              >
                {question.section && previous?.section !== question.section ? <h2>{question.section}</h2> : null}
                {showMaterial ? (
                  <div className="material">
                    {material.title ? <strong>{material.title}</strong> : null}
                    <MathText text={material.text} />
                  </div>
                ) : null}
                <header>
                  <span>第 {question.id} 题</span>
                  <span>{TYPE_LABEL[question.type] || question.type}</span>
                  <span>{question.max_score} 分</span>
                </header>
                {paper.can_edit ? (
                  <QuestionSwap
                    kind="papers"
                    sheetId={paper.id}
                    questionId={question.id}
                    canUndo={paper.undo_ids?.includes(question.id)}
                    onReplaced={() => void load()}
                  />
                ) : null}
                <MathText className="stem" text={question.stem} />
              </article>
            );
          })
        : null}
    </div>
  );
}

function AnswerFields({
  question,
  answers,
  setAnswers,
}: {
  question: PaperQuestion;
  answers: Record<string, string>;
  setAnswers: (value: Record<string, string> | ((current: Record<string, string>) => Record<string, string>)) => void;
}) {
  const setValue = (key: string, value: string) => setAnswers((current) => ({ ...current, [key]: value }));
  if (question.parts?.length) {
    return (
      <>
        {question.parts.map((part) => (
          <label className="field" key={part.id}>
            <span>
              （{part.id}）{part.max_score} 分
            </span>
            {part.stem ? <MathText text={part.stem} /> : null}
            <textarea rows={4} value={answers[`${question.id}:${part.id}`] || ""} onChange={(event) => setValue(`${question.id}:${part.id}`, event.target.value)} />
          </label>
        ))}
      </>
    );
  }
  const choices = question.options?.length ? question.options : question.option_bank || [];
  if (question.type === "multiple_choice") {
    const selected = new Set((answers[String(question.id)] || "").split(""));
    return (
      <div className="options">
        {choices.map((option) => (
          <label className="choice" key={option.key}>
            <input
              type="checkbox"
              checked={selected.has(option.key)}
              onChange={() => {
                const next = new Set(selected);
                if (next.has(option.key)) {
                  next.delete(option.key);
                } else {
                  next.add(option.key);
                }
                setValue(String(question.id), [...next].sort().join(""));
              }}
            />
            <span>{option.key}</span>
            <MathText text={option.text} />
          </label>
        ))}
      </div>
    );
  }
  if (question.type === "single_choice" || question.type === "cloze_choice" || (question.type === "banked_cloze" && choices.length > 0)) {
    return (
      <div className="options">
        {choices.map((option) => (
          <label className="choice" key={option.key}>
            <input
              type="radio"
              name={`paper-${question.id}`}
              checked={answers[String(question.id)] === option.key}
              onChange={() => setValue(String(question.id), option.key)}
            />
            <span>{option.key}</span>
            <MathText text={option.text} />
          </label>
        ))}
      </div>
    );
  }
  if (question.type === "true_false") {
    return (
      <div className="options">
        {[
          ["T", "正确"],
          ["F", "错误"],
        ].map(([key, label]) => (
          <label className="choice" key={key}>
            <input type="radio" name={`paper-${question.id}`} checked={answers[String(question.id)] === key} onChange={() => setValue(String(question.id), key)} />
            <span>{label}</span>
          </label>
        ))}
      </div>
    );
  }
  return (
    <textarea
      rows={question.type === "writing" || question.type === "problem_solving" || question.type === "short_answer" ? 6 : 2}
      placeholder={question.type === "writing" ? "写作练习，非正式阅卷" : "填写答案"}
      value={answers[String(question.id)] || ""}
      onChange={(event) => setValue(String(question.id), event.target.value)}
    />
  );
}
