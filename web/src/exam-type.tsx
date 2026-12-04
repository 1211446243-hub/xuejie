import { useEffect, useState } from "react";
import { ApiError, api } from "./api";
import { Notice, PulseDots } from "./ui";

interface ExamType {
  name: string;
  hint: string;
  scope?: string;
  note?: string;
}

interface Suggestion {
  name: string;
  reason: string;
}

function defaultExamType(names: string[], value: string): string {
  if (value && names.includes(value)) {
    return value;
  }
  if ((!value || value === "高考" || value === "模拟考") && names.includes("高考模拟")) {
    return "高考模拟";
  }
  return names[0] || "";
}

export function ExamTypePicker({
  stage,
  grade,
  subject,
  region,
  value,
  onChange,
  allowSuggest,
  onScope,
}: {
  stage: string;
  grade: string;
  subject: string;
  region: string;
  value: string;
  onChange: (value: string) => void;
  allowSuggest: boolean;
  onScope: (scope: string) => void;
}) {
  const [types, setTypes] = useState<ExamType[]>([]);
  const [custom, setCustom] = useState("");
  const [usingCustom, setUsingCustom] = useState(false);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [notes, setNotes] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    let active = true;
    api<{ types: ExamType[] }>(`/api/exam-types?stage=${encodeURIComponent(stage)}&grade=${encodeURIComponent(grade)}`)
      .then((data) => {
        if (!active) {
          return;
        }
        setTypes(data.types);
        const names = data.types.map((item) => item.name);
        const next = defaultExamType(names, value);
        if (!usingCustom && next && next !== value) {
          onChange(next);
        }
      })
      .catch(() => {
        if (active) {
          setTypes([]);
        }
      });
    return () => {
      active = false;
    };
  }, [stage, grade]);

  const names = types.map((item) => item.name);
  const selected = usingCustom ? "__custom" : value;
  const current = types.find((item) => item.name === value);
  const hint = current?.hint || "";
  const scope = usingCustom || (value && !current) ? "topic" : current?.scope || "";
  const scopeNote = current?.note || "";

  useEffect(() => {
    onScope(scope);
  }, [scope, onScope]);

  const suggest = async () => {
    setPending(true);
    setError("");
    try {
      const data = await api<{ notes: string[]; suggestions: Suggestion[] }>("/api/exam-types/suggest", {
        method: "POST",
        body: JSON.stringify({ stage, grade, subject, region }),
      });
      setNotes(data.notes?.length ? data.notes : ["这些是补充建议，不是官方考试目录，请核对后再用。"]);
      setSuggestions(data.suggestions.map((item) => ({ ...item })));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "暂时不能补充考试类型。");
    } finally {
      setPending(false);
    }
  };

  return (
    <fieldset className="plain">
      <label className="field">
        <span>考试类型</span>
        <select
          value={names.includes(value) || usingCustom ? selected : value}
          onChange={(event) => {
            if (event.target.value === "__custom") {
              setUsingCustom(true);
              onChange(custom);
              return;
            }
            setUsingCustom(false);
            onChange(event.target.value);
          }}
        >
          {names.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
          {value && !names.includes(value) ? <option value={value}>{value}</option> : null}
          <option value="__custom">自己填写</option>
        </select>
        {hint ? <small>{hint}</small> : null}
      </label>
      {usingCustom ? (
        <label className="field">
          <span>自定义考试类型</span>
          <input
            value={custom}
            placeholder="例如周练"
            onChange={(event) => {
              setCustom(event.target.value);
              onChange(event.target.value.trim());
            }}
          />
          <small>自填名称按月考的缩短方式处理，仍可在下面改道数和分值。</small>
        </label>
      ) : null}
      {scopeNote ? <p className="hint">{scopeNote}</p> : null}
      {allowSuggest ? (
        <p className="actions">
          <button className="btn btn-ghost" type="button" disabled={pending} onClick={() => void suggest()}>
            {pending ? <>正在补充<PulseDots /></> : "让 AI 补充该年级常见考试类型"}
          </button>
        </p>
      ) : null}
      {error ? <Notice kind="error">{error}</Notice> : null}
      {suggestions.length > 0 ? (
        <div className="suggest-list">
          {notes.map((note) => (
            <p className="hint" key={note}>
              {note}
            </p>
          ))}
          <p className="hint">这些是补充建议，不是官方考试目录，请核对后再用。采用前不会改动当前卷面。</p>
          {suggestions.map((item, index) => (
            <div className="suggest-row" key={`${item.name}-${index}`}>
              <label className="field">
                <span>建议名称</span>
                <input
                  value={item.name}
                  onChange={(event) =>
                    setSuggestions((current) => current.map((row, rowIndex) => (rowIndex === index ? { ...row, name: event.target.value } : row)))
                  }
                />
              </label>
              <p className="hint">{item.reason}</p>
              <button
                className="btn btn-ghost"
                type="button"
                onClick={() => {
                  const name = item.name.trim();
                  if (!name) {
                    return;
                  }
                  setUsingCustom(false);
                  onChange(name);
                }}
              >
                采用这个类型
              </button>
            </div>
          ))}
        </div>
      ) : null}
    </fieldset>
  );
}
