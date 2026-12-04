import katex from "katex";

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderTex(tex: string, displayMode: boolean): string {
  try {
    return katex.renderToString(tex, { throwOnError: false, displayMode });
  } catch {
    return escapeHtml(displayMode ? `$$${tex}$$` : `\\(${tex}\\)`);
  }
}

export function mathToHtml(source: string): string {
  const pattern = /\$\$([\s\S]+?)\$\$|\\\(([\s\S]+?)\\\)/g;
  let html = "";
  let last = 0;
  for (const match of source.matchAll(pattern)) {
    const index = match.index ?? 0;
    html += escapeHtml(source.slice(last, index)).replace(/\n/g, "<br />");
    html += renderTex(match[1] ?? match[2] ?? "", Boolean(match[1]));
    last = index + match[0].length;
  }
  html += escapeHtml(source.slice(last)).replace(/\n/g, "<br />");
  return html;
}

export function MathText({ text, className }: { text: string; className?: string }) {
  return <div className={className} dangerouslySetInnerHTML={{ __html: mathToHtml(text || "") }} />;
}
