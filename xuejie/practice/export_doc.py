"""把已保存的试卷排成 PDF 或 Word。答案只出现在对应的文件里。"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from xuejie.branding import APP_NAME, AUTHOR_NAME
from xuejie.practice.docx_math import omath_from_latex
from xuejie.practice.paper import CODE_TO_TYPE

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
KATEX_CSS = WEB / "node_modules" / "katex" / "dist" / "katex.min.css"
FONT_SANS = WEB / "node_modules" / "@fontsource" / "noto-sans-sc" / "files" / "noto-sans-sc-chinese-simplified-400-normal.woff2"
FONT_SERIF = WEB / "node_modules" / "@fontsource" / "noto-serif-sc" / "files" / "noto-serif-sc-chinese-simplified-600-normal.woff2"

VARIANTS = {
    "questions": "题目",
    "with_answers": "带答案",
    "answers": "答案",
}
FORMATS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

_MATH = re.compile(
    r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)|(?<!\\)\$(.+?)(?<!\\)\$",
    re.DOTALL,
)
_UNSAFE_NAME = re.compile(r'[\\/:*?"<>|\r\n]+')


class ExportError(Exception):
    def __init__(self, message: str):
        self.message = message


def render_export(practice, paper: dict, variant: str, fmt: str) -> tuple[bytes, str, str]:
    if variant not in VARIANTS:
        raise ExportError("请选择导出的内容。")
    if fmt not in FORMATS:
        raise ExportError("请选择 PDF 或 Word。")
    name = _filename(practice, variant, "pdf" if fmt == "pdf" else "docx")
    if fmt == "docx":
        return _docx_bytes(practice, paper, variant), FORMATS[fmt], name
    return _pdf_bytes(practice, paper, variant), FORMATS[fmt], name


def document_html(practice, paper: dict, variant: str, *, page_numbers: bool) -> str:
    formulas = _collect_math(_visible_texts(practice, paper, variant))
    rendered = _katex(formulas)
    body = _html_body(practice, paper, variant, rendered)
    return _html_page(practice, variant, body, page_numbers=page_numbers)


def _filename(practice, variant: str, ext: str) -> str:
    subject = (practice.subject or practice.topic or "练习").strip()
    subject = _UNSAFE_NAME.sub("", subject)[:40] or "练习"
    return f"{APP_NAME}-{subject}-{VARIANTS[variant]}.{ext}"


def _meta_line(practice) -> str:
    parts = [practice.stage]
    if practice.grade:
        parts.append(practice.grade)
    if practice.subject:
        parts.append(practice.subject)
    if practice.topic:
        parts.append(practice.topic)
    parts.append(f"难度{practice.difficulty}")
    parts.append(f"{practice.count} 题")
    return " · ".join(parts)


def _questions(paper: dict) -> list[dict]:
    questions = paper.get("questions")
    if not isinstance(questions, list):
        raise ExportError("这份练习的题目不完整，暂时不能导出。")
    return questions


def _visible_texts(practice, paper: dict, variant: str) -> list[str]:
    texts = [_meta_line(practice), VARIANTS[variant]]
    for index, question in enumerate(_questions(paper), start=1):
        texts.append(f"第 {index} 题")
        texts.append(CODE_TO_TYPE.get(question.get("type"), "题目"))
        if variant != "answers":
            texts.append(str(question.get("stem") or ""))
            for option in question.get("options") or []:
                texts.append(str(option.get("text") or ""))
        if variant != "questions":
            texts.append(str(question.get("answer") or ""))
            for extra in question.get("accepted_answers") or []:
                texts.append(str(extra))
        if variant == "with_answers":
            texts.append(str(question.get("explanation") or ""))
            texts.append(str(question.get("rubric") or ""))
            texts.append(str(question.get("knowledge_point") or ""))
    return texts


def _segments(text: str):
    cursor = 0
    for match in _MATH.finditer(text or ""):
        if match.start() > cursor:
            yield ("text", text[cursor : match.start()])
        display = match.group(1) is not None or match.group(2) is not None
        tex = next(group for group in match.groups() if group is not None)
        yield ("math", tex, display)
        cursor = match.end()
    if cursor < len(text or ""):
        yield ("text", (text or "")[cursor:])


def _collect_math(texts: list[str]) -> list[tuple[str, bool]]:
    found: list[tuple[str, bool]] = []
    seen: set[tuple[str, bool]] = set()
    for text in texts:
        for kind, *rest in _segments(text):
            if kind != "math":
                continue
            item = (rest[0], rest[1])
            if item not in seen:
                seen.add(item)
                found.append(item)
    return found


def _katex(formulas: list[tuple[str, bool]]) -> dict[tuple[str, bool], str]:
    if not formulas:
        return {}
    node = shutil.which("node")
    if not node or not (WEB / "node_modules" / "katex" / "package.json").is_file():
        return {}
    script = """
const katex = require("katex");
let raw = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => { raw += chunk; });
process.stdin.on("end", () => {
  const items = JSON.parse(raw);
  const out = items.map((item) => {
    try {
      return katex.renderToString(item.tex, { displayMode: !!item.display, throwOnError: false, output: "html" });
    } catch (err) {
      return null;
    }
  });
  process.stdout.write(JSON.stringify(out));
});
"""
    payload = json.dumps([{"tex": tex, "display": display} for tex, display in formulas], ensure_ascii=False)
    try:
        completed = subprocess.run(
            [node, "-e", script],
            input=payload,
            text=True,
            encoding="utf-8",
            cwd=str(WEB),
            capture_output=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if completed.returncode != 0 or not completed.stdout.strip():
        return {}
    try:
        pieces = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {}
    rendered: dict[tuple[str, bool], str] = {}
    for item, html_piece in zip(formulas, pieces, strict=False):
        if isinstance(html_piece, str) and html_piece:
            rendered[item] = html_piece
    return rendered


def _rich(text: str, rendered: dict[tuple[str, bool], str]) -> str:
    parts: list[str] = []
    for kind, *rest in _segments(text or ""):
        if kind == "text":
            parts.append(html.escape(rest[0]).replace("\n", "<br>"))
            continue
        tex, display = rest
        piece = rendered.get((tex, display))
        if piece:
            parts.append(piece if display else f'<span class="math">{piece}</span>')
        else:
            source = f"$${tex}$$" if display else f"${tex}$"
            parts.append(f'<span class="math-src">{html.escape(source)}</span>')
    return "".join(parts)


def _html_body(practice, paper: dict, variant: str, rendered: dict) -> str:
    blocks: list[str] = []
    for index, question in enumerate(_questions(paper), start=1):
        kind = CODE_TO_TYPE.get(question.get("type"), "题目")
        if variant == "answers":
            extras = [str(item) for item in (question.get("accepted_answers") or []) if str(item).strip()]
            alt = f'<p class="alts">其他可接受写法：{_rich("、".join(extras), rendered)}</p>' if extras else ""
            blocks.append(
                f'<article class="item no-break"><h2>第 {index} 题 <span>{html.escape(kind)}</span></h2>'
                f'<p class="answer">{_rich(str(question.get("answer") or ""), rendered)}</p>{alt}</article>'
            )
            continue
        options = question.get("options") or []
        option_html = ""
        if options:
            rows = "".join(
                f"<li><strong>{html.escape(str(option.get('key') or ''))}.</strong> {_rich(str(option.get('text') or ''), rendered)}</li>"
                for option in options
            )
            option_html = f'<ol class="options">{rows}</ol>'
        write = ""
        if variant == "questions" and question.get("type") != "single_choice":
            write = '<p class="write">作答：______________________________</p>'
        answer_html = ""
        if variant == "with_answers":
            extras = [str(item) for item in (question.get("accepted_answers") or []) if str(item).strip()]
            alt = f'<p class="alts">其他可接受写法：{_rich("、".join(extras), rendered)}</p>' if extras else ""
            rubric = str(question.get("rubric") or "").strip()
            rubric_html = f'<p class="rubric"><strong>评分要点</strong> {_rich(rubric, rendered)}</p>' if rubric else ""
            point = str(question.get("knowledge_point") or "").strip()
            point_html = f'<p class="point">{html.escape(point)}</p>' if point else ""
            answer_html = (
                f'<div class="callout"><strong>答案</strong>'
                f'<p>{_rich(str(question.get("answer") or ""), rendered)}</p>{alt}</div>'
                f'<p class="explain"><strong>解析</strong> {_rich(str(question.get("explanation") or ""), rendered)}</p>'
                f"{rubric_html}{point_html}"
            )
        difficulty = html.escape(str(question.get("difficulty") or ""))
        blocks.append(
            f'<article class="item no-break"><h2>第 {index} 题 <span>{html.escape(kind)} · {difficulty}</span></h2>'
            f'<div class="stem">{_rich(str(question.get("stem") or ""), rendered)}</div>'
            f"{option_html}{write}{answer_html}</article>"
        )
    return "".join(blocks)


def _font_face() -> str:
    rules = []
    if FONT_SANS.is_file():
        rules.append(
            f'@font-face {{ font-family: "Noto Sans SC"; src: url("{FONT_SANS.as_uri()}") format("woff2"); font-weight: 400; }}'
        )
    if FONT_SERIF.is_file():
        rules.append(
            f'@font-face {{ font-family: "Noto Serif SC"; src: url("{FONT_SERIF.as_uri()}") format("woff2"); font-weight: 600; }}'
        )
    return "\n".join(rules)


def _html_page(practice, variant: str, body: str, *, page_numbers: bool) -> str:
    katex_link = f'<link rel="stylesheet" href="{KATEX_CSS.as_uri()}">' if KATEX_CSS.is_file() else ""
    marks = '@bottom-center { content: counter(page); font-family: "Noto Sans SC", "Microsoft YaHei", sans-serif; font-size: 9pt; color: #6f695f; }' if page_numbers else ""
    foot = "" if page_numbers else f'<footer class="print-foot">{APP_NAME}</footer>'
    title = f"{APP_NAME} · {VARIANTS[variant]}"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
{katex_link}
<style>
{_font_face()}
@page {{
  size: A4;
  margin: 18mm 16mm 18mm;
  {marks}
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{
  margin: 0;
  color: #171614;
  font-family: "Noto Sans SC", "Microsoft YaHei", sans-serif;
  font-size: 11.5pt;
  line-height: 1.65;
}}
.kicker {{
  margin: 0 0 6px;
  color: #8d2e24;
  font-size: 10pt;
  letter-spacing: 0.18em;
}}
h1 {{
  margin: 0;
  font-family: "Noto Serif SC", "Source Han Serif SC", "Microsoft YaHei", serif;
  font-size: 22pt;
  font-weight: 600;
  line-height: 1.25;
}}
.subtitle {{ margin: 8px 0 0; color: #6f695f; font-size: 10.5pt; }}
.item {{ margin: 18px 0 0; padding-top: 12px; border-top: 1px solid #ddd6cb; }}
.item h2 {{
  margin: 0 0 6px;
  font-size: 12.5pt;
  font-weight: 600;
  page-break-after: avoid;
}}
.item h2 span {{ margin-left: 8px; color: #6f695f; font-size: 10pt; font-weight: 400; }}
.stem {{ margin: 0 0 6px; }}
.options {{ margin: 4px 0 0; padding: 0; list-style: none; }}
.options li {{ margin: 2px 0; }}
.write {{ margin: 10px 0 0; letter-spacing: 0.04em; }}
.callout {{
  margin: 10px 0 0;
  padding: 8px 12px;
  background: #f7f4ee;
  border-left: 3px solid #8d2e24;
  page-break-inside: avoid;
}}
.callout strong, .explain strong, .rubric strong {{ margin-right: 0.45em; }}
.callout p, .explain, .alts, .point, .rubric {{ margin: 4px 0 0; }}
.explain {{ margin-top: 8px; }}
.point {{ color: #6f695f; font-size: 9.5pt; }}
.math-src {{ font-family: "Cambria Math", "Times New Roman", serif; }}
.no-break {{ page-break-inside: avoid; }}
.print-foot {{
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  color: #6f695f;
  font-size: 9pt;
  text-align: center;
}}
</style>
</head>
<body>
<p class="kicker">{APP_NAME}</p>
<h1>{html.escape(VARIANTS[variant])}</h1>
<p class="subtitle">{html.escape(_meta_line(practice))} · {html.escape(AUTHOR_NAME)}</p>
{body}
{foot}
</body>
</html>
"""


def _pdf_bytes(practice, paper: dict, variant: str) -> bytes:
    engine = _weasyprint()
    if engine is not None:
        markup = document_html(practice, paper, variant, page_numbers=True)
        try:
            return engine.HTML(string=markup, base_url=str(WEB)).write_pdf()
        except Exception as exc:
            raise ExportError("PDF 没有生成。可以先导出 Word。") from exc
    markup = document_html(practice, paper, variant, page_numbers=False)
    return _pdf_via_browser(markup)


_WEASY: object | bool | None = None


def _weasyprint():
    global _WEASY
    if _WEASY is False:
        return None
    if _WEASY is not None:
        return _WEASY
    try:
        import contextlib
        from io import StringIO

        with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(StringIO()):
            import weasyprint
    except Exception:
        _WEASY = False
        return None
    _WEASY = weasyprint
    return weasyprint


def _browsers() -> list[str]:
    found = []
    for candidate in (
        os.environ.get("XUEJIE_PDF_BROWSER", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
    ):
        if candidate and Path(candidate).is_file() and candidate not in found:
            found.append(candidate)
    return found


def _pdf_via_browser(markup: str) -> bytes:
    browsers = _browsers()
    if not browsers:
        raise ExportError("这台电脑暂时不能生成 PDF。可以先导出 Word。")
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW
    last_error = "这台电脑暂时不能生成 PDF。可以先导出 Word。"
    for browser in browsers:
        with tempfile.TemporaryDirectory(prefix="xuejie-pdf-") as folder:
            root = Path(folder)
            html_path = root / "paper.html"
            pdf_path = root / "paper.pdf"
            html_path.write_text(markup, encoding="utf-8")
            command = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--disable-extensions",
                "--no-pdf-header-footer",
                f"--user-data-dir={root / 'profile'}",
                f"--print-to-pdf={pdf_path}",
                str(html_path),
            ]
            try:
                subprocess.run(command, capture_output=True, timeout=60, check=False, creationflags=flags)
            except (OSError, subprocess.TimeoutExpired):
                last_error = "生成 PDF 超时了。可以先导出 Word。"
                continue
            if pdf_path.is_file() and pdf_path.stat().st_size > 800:
                return pdf_path.read_bytes()
    raise ExportError(last_error)


def _docx_bytes(practice, paper: dict, variant: str) -> bytes:
    from io import BytesIO

    from docx import Document
    from docx.shared import Mm, Pt, RGBColor

    ink = RGBColor(0x17, 0x16, 0x14)
    muted = RGBColor(0x6F, 0x69, 0x5F)
    seal = RGBColor(0x8D, 0x2E, 0x24)
    doc = Document()
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.left_margin = Mm(16)
    section.right_margin = Mm(16)
    section.top_margin = Mm(18)
    section.bottom_margin = Mm(18)
    _style_font(doc)
    _footer(section, APP_NAME)

    kicker = doc.add_paragraph()
    _run(kicker, APP_NAME, 11, color=seal)
    title = doc.add_paragraph()
    _run(title, VARIANTS[variant], 22, bold=True)
    subtitle = doc.add_paragraph()
    _run(subtitle, f"{_meta_line(practice)} · {AUTHOR_NAME}", 10.5, color=muted)

    for index, question in enumerate(_questions(paper), start=1):
        kind = CODE_TO_TYPE.get(question.get("type"), "题目")
        heading = doc.add_paragraph()
        heading.paragraph_format.space_before = Pt(14)
        heading.paragraph_format.space_after = Pt(2)
        if variant == "answers":
            _run(heading, f"第 {index} 题", 13, bold=True)
            _run(heading, f"  {kind}", 10.5, color=muted)
            answer = doc.add_paragraph()
            _write_mixed(answer, str(question.get("answer") or ""), 12)
            extras = [str(item) for item in (question.get("accepted_answers") or []) if str(item).strip()]
            if extras:
                alt = doc.add_paragraph()
                _write_mixed(alt, "其他可接受写法：" + "、".join(extras), 10.5, color=muted)
            continue
        _run(heading, f"第 {index} 题", 13, bold=True)
        _run(heading, f"  {kind} · {question.get('difficulty') or ''}", 10.5, color=muted)
        stem = doc.add_paragraph()
        _write_mixed(stem, str(question.get("stem") or ""), 12, color=ink)
        for option in question.get("options") or []:
            line = doc.add_paragraph()
            line.paragraph_format.left_indent = Mm(6)
            _run(line, f"{option.get('key') or ''}. ", 12)
            _write_mixed(line, str(option.get("text") or ""), 12)
        if variant == "questions" and question.get("type") != "single_choice":
            blank = doc.add_paragraph()
            _run(blank, "作答：______________________________", 12)
        if variant == "with_answers":
            label = doc.add_paragraph()
            label.paragraph_format.space_before = Pt(6)
            _run(label, "答案", 11, bold=True, color=seal)
            answer = doc.add_paragraph()
            _write_mixed(answer, str(question.get("answer") or ""), 12)
            extras = [str(item) for item in (question.get("accepted_answers") or []) if str(item).strip()]
            if extras:
                alt = doc.add_paragraph()
                _write_mixed(alt, "其他可接受写法：" + "、".join(extras), 10.5, color=muted)
            explain = doc.add_paragraph()
            _run(explain, "解析  ", 11, bold=True)
            _write_mixed(explain, str(question.get("explanation") or ""), 11)
            rubric = str(question.get("rubric") or "").strip()
            if rubric:
                rubric_p = doc.add_paragraph()
                _run(rubric_p, "评分要点  ", 10.5, bold=True)
                _write_mixed(rubric_p, rubric, 10.5)
            point = str(question.get("knowledge_point") or "").strip()
            if point:
                point_p = doc.add_paragraph()
                _write_mixed(point_p, point, 9.5, color=muted)

    doc.core_properties.title = f"{APP_NAME}-{VARIANTS[variant]}"
    doc.core_properties.author = AUTHOR_NAME
    doc.core_properties.subject = _meta_line(practice)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _style_font(doc) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(11)
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:ascii"), "Microsoft YaHei")
    fonts.set(qn("w:hAnsi"), "Microsoft YaHei")
    fonts.set(qn("w:eastAsia"), "微软雅黑")


def _write_mixed(paragraph, text: str, size: float, *, color=None) -> None:
    for kind, *rest in _segments(text or ""):
        if kind == "text":
            if rest[0]:
                _run(paragraph, rest[0], size, color=color)
            continue
        tex, _display = rest
        formula = omath_from_latex(tex, size)
        if formula is None:
            source = f"$${tex}$$" if _display else tex
            _run(paragraph, source, size, color=color)
            continue
        paragraph._p.append(formula)


def _run(paragraph, text: str, size: float, *, bold: bool = False, color=None):
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Microsoft YaHei"
    if color is not None:
        run.font.color.rgb = color
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:ascii"), "Microsoft YaHei")
    fonts.set(qn("w:hAnsi"), "Microsoft YaHei")
    fonts.set(qn("w:eastAsia"), "微软雅黑")
    return run


def _footer(section, label: str) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    paragraph = section.footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _run(paragraph, f"{label}  ", 9)
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)
