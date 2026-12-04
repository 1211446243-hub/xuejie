import { useState } from "react";
import { Notice, PulseDots } from "./ui";

const VARIANTS = [
  ["questions", "导出题目（无解析）"],
  ["with_answers", "导出原题带答案版"],
  ["answers", "导出纯答案"],
] as const;

type Variant = (typeof VARIANTS)[number][0];

function filenameFrom(header: string | null, format: "pdf" | "docx"): string {
  const matched = /filename\*=UTF-8''([^;]+)/i.exec(header || "");
  if (!matched) return `学阶.${format}`;
  try {
    return decodeURIComponent(matched[1]);
  } catch {
    return `学阶.${format}`;
  }
}

export function PaperExport({ practiceId, answersHidden = false }: { practiceId: number; answersHidden?: boolean }) {
  const [variant, setVariant] = useState<Variant | "">("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");

  const save = async (format: "pdf" | "docx") => {
    if (!variant) return;
    setPending(format);
    setError("");
    try {
      const response = await fetch(`/api/practice/${practiceId}/export?variant=${variant}&format=${format}`, {
        credentials: "same-origin",
      });
      if (!response.ok) {
        const data = (await response.json().catch(() => null)) as { detail?: unknown } | null;
        throw new Error(typeof data?.detail === "string" ? data.detail : "导出失败。");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filenameFrom(response.headers.get("Content-Disposition"), format);
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "导出失败。");
    } finally {
      setPending("");
    }
  };

  return (
    <section className="export" aria-label="导出">
      <p className="section-label">导出</p>
      <div className="export-row">
        {VARIANTS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={variant === id ? "btn btn-primary" : "btn btn-ghost"}
            aria-pressed={variant === id}
            onClick={() => setVariant(id)}
          >
            {label}
          </button>
        ))}
      </div>
      {variant ? (
        <div className="export-row">
          <button type="button" className="btn btn-ghost" disabled={pending !== ""} onClick={() => void save("pdf")}>
            {pending === "pdf" ? <>正在生成 PDF<PulseDots /></> : "PDF"}
          </button>
          <button type="button" className="btn btn-ghost" disabled={pending !== ""} onClick={() => void save("docx")}>
            {pending === "docx" ? <>正在生成 Word<PulseDots /></> : "Word"}
          </button>
        </div>
      ) : null}
      <p className="hint">
        {answersHidden
          ? "带答案和纯答案会把参考答案写进文件。这页仍要提交后才显示答案。"
          : "三份文件分别是题目、带答案的原题，以及只有答案的一页。"}
      </p>
      {error ? <Notice kind="error">{error}</Notice> : null}
    </section>
  );
}
