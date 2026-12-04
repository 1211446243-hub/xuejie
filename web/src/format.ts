export function formatWhen(value: string | null): string {
  if (!value) {
    return "尚未提交";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString("zh-CN", { hour12: false });
}

export function trimNumber(value: number): string {
  if (Number.isInteger(value)) {
    return String(value);
  }
  return value.toFixed(2).replace(/0$/, "").replace(/\.0$/, "");
}

export function scoreLine(score: number | null, total: number | null, ratio: number | null): string {
  if (score === null || total === null) {
    return "未提交";
  }
  const percent = Math.round((ratio ?? 0) * 100);
  return `得分 ${trimNumber(score)} / ${trimNumber(total)} · 得分率 ${percent}%`;
}

export function recordPath(record: { id: number; status: string; kind?: string }): string {
  if ((record.kind || "practice") === "paper" && record.status !== "submitted") {
    return `/papers/${record.id}`;
  }
  return record.status === "submitted" ? `/records/${record.id}` : `/practice/${record.id}`;
}

export function safeNext(value: string | null): string {
  if (!value || !value.startsWith("/") || value.startsWith("//")) {
    return "/";
  }
  return value;
}
