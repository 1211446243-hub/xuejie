"""卷面预设。数字只来自出一套说明里已经写明的依据，待补项带提示。"""

from __future__ import annotations

import math
from copy import deepcopy

EXAM_TYPES = {
    "小学": ["单元测验", "期中考试", "期末考试"],
    "初中": ["月考", "期中考试", "期末考试", "模拟考", "中考"],
    "高中": ["月考", "期中", "期末", "高考模拟"],
    "大学": ["期中考试", "期末考试", "补考"],
    "研究生": ["期末考试", "硕士研究生招生考试"],
}
CUSTOM_EXAM_TYPES = ["单元测验", "月考", "期中考试", "期末考试", "模拟考", "补考"]

HS_SUBJECTS = ["语文", "数学", "英语", "物理", "化学", "生物学", "历史", "地理", "思想政治"]
HS_CORE = {"语文", "数学", "英语"}
HS_SELECT = {"物理", "化学", "生物学", "历史", "地理", "思想政治"}
JUNIOR_SUBJECTS = ["语文", "数学", "英语", "物理", "化学", "道德与法治", "历史"]
PRIMARY_SUBJECTS = ["语文", "数学", "英语"]
UNI_SUBJECTS = ["自定义科目"]
GRAD_SUBJECTS = ["思想政治理论", "英语（一）", "英语（二）", "数学（一）", "数学（二）", "数学（三）"]

FORMAL = {"高考", "高考模拟", "中考", "硕士研究生招生考试", "模拟考"}
TERM = {"期末考试", "期末", "补考"}
SHORT = {"单元测验", "月考", "期中考试", "期中"}


def _item(qtype: str, score: float, **flags) -> dict:
    row = {"type": qtype, "max_score": score}
    row.update(flags)
    return row


def _repeat(qtype: str, count: int, score: float, **flags) -> list[dict]:
    return [_item(qtype, score, **flags) for _ in range(count)]


def _section(name: str, items: list[dict], **flags) -> dict:
    row = {"name": name, "items": items}
    row.update(flags)
    return row


def _split(total: int, count: int) -> list[int]:
    base, extra = divmod(total, count)
    return [base + (1 if index < extra else 0) for index in range(count)]


def exam_types_for(stage: str, grade: str) -> list[dict]:
    names = EXAM_TYPES.get(stage, CUSTOM_EXAM_TYPES)
    hint = ""
    if "九" in grade or "初三" in grade:
        hint = "中考更常见于九年级，其他类型仍可选择。"
    if "高三" in grade or "十二" in grade:
        hint = "高考更常见于高三年级，其他类型仍可选择。"
    hints = {
        "中考": hint,
        "高考": hint,
        "高考模拟": "按高考卷面出一套模拟卷，不是高考原题。",
    }
    return [
        {"name": name, "hint": hints.get(name, ""), "scope": scope_for(name), "note": scope_note(name)}
        for name in names
    ]


def scope_for(exam_type: str) -> str:
    """topic：要用户写知识点。official：按正式考试范围。term：按本学期综合。"""
    name = (exam_type or "").strip()
    if name in FORMAL:
        return "official"
    if name in TERM:
        return "term"
    return "topic"


def scope_note(exam_type: str) -> str:
    name = (exam_type or "").strip()
    if name in {"高考", "高考模拟"}:
        return "按该科目现行高考范围出题，不再另填知识点。"
    if name in {"中考", "模拟考"}:
        return "按该科目现行中考范围出题，不再另填知识点。"
    if name == "硕士研究生招生考试":
        return "按该科目现行考研范围出题，不再另填知识点。"
    if name in TERM:
        return "按本学期所学内容综合出题。若只考其中一段，请改选月考或期中，并写明知识点范围。"
    return ""


def prompt_topic(exam_type: str, topic: str) -> str:
    """交给模型的范围。统一考试不采用用户随手填的章节。"""
    name = (exam_type or "").strip()
    text = (topic or "").strip()
    if name in {"高考", "高考模拟"}:
        return "按该科目现行高考考试范围综合出题，不要缩成某一章。"
    if name in {"中考", "模拟考"}:
        return "按该科目现行中考考试范围综合出题，不要缩成某一章。"
    if name == "硕士研究生招生考试":
        return "按该科目现行考研考试范围综合出题。"
    if name in TERM and not text:
        return "按本学期所学内容综合出题，不另限某一章。"
    return text


def subjects_for(stage: str) -> list[str]:
    return {
        "小学": PRIMARY_SUBJECTS,
        "初中": JUNIOR_SUBJECTS,
        "高中": HS_SUBJECTS,
        "大学": UNI_SUBJECTS,
        "研究生": GRAD_SUBJECTS,
    }.get(stage, [])


def variants_for(stage: str, subject: str) -> list[str]:
    if stage == "高中" and subject in HS_CORE:
        return ["全国二卷", "全国一卷"]
    if stage == "高中" and subject in HS_SELECT:
        return ["重庆卷", "陕西卷", "自定义结构"]
    if stage == "初中":
        return ["重庆", "西安", "自定义结构"]
    if stage == "研究生" and subject in GRAD_SUBJECTS:
        return ["考研公共课"]
    if stage == "小学":
        return ["练习示例"]
    return ["自定义结构"]


def default_variant(stage: str, subject: str) -> str:
    options = variants_for(stage, subject)
    if stage == "高中" and subject in HS_SELECT:
        return "重庆卷"
    if stage == "初中":
        return "重庆"
    return options[0] if options else "自定义结构"


def _math_gaokao(variant: str) -> dict:
    return _pack(
        preset_id=f"hs-math-{variant}",
        stage="高中",
        subject="数学",
        variant=variant,
        year_label="2025，第 18、19 题分值沿用并待核",
        source_note="预设依据 2025 年新高考Ⅰ卷、Ⅱ卷公开真题卷首，两卷题型题量分值一致；2026 年第 18、19 题分值待用卷首核对，生成前仍可修改。",
        total_score=150,
        duration_minutes=120,
        completeness="partial",
        multiple_rule="proportional",
        scoring_notes=["多项选择题：无错选时，得分 = 6 ×（选对项数 / 正确项总数），四舍五入到整数分；有选错得 0 分。卷首未写死部分分拆法。"],
        sections=[
            _section("单项选择题", _repeat("single_choice", 8, 5)),
            _section("多项选择题", _repeat("multiple_choice", 3, 6)),
            _section("填空题", _repeat("fill_blank", 3, 5)),
            _section("解答题", [_item("problem_solving", score) for score in (13, 15, 15, 17, 17)], score_pending=True, pending_note="2026 年第 18、19 题分值待用卷首核对，当前沿用 2025 年的 17 分、17 分。"),
        ],
    )


def _chinese(variant: str) -> dict:
    paper2_read_ii = (3, 3, 6, 6)
    paper2_read_iii_last = 8
    lang = (3, 3, 3, 3, 6)
    if variant == "全国一卷":
        paper2_read_ii = (3, 3, 4, 6)
        paper2_read_iii_last = 5
        lang = (4, 3, 3, 4, 4)
    read_i = _section("阅读Ⅰ", [_item("single_choice" if score == 3 else "short_answer", score) for score in (3, 3, 3, 4, 6)], shared_material=True)
    read_ii_types = []
    for score in paper2_read_ii:
        read_ii_types.append(_item("single_choice" if score == 3 else "short_answer", score))
    read_iii_scores = (3, 3, 3, paper2_read_iii_last, 3)
    note = "预设依据 2025 年新高考Ⅱ卷公开结构。阅读、语言文字运用与写作三部分分值按该卷。"
    if variant == "全国一卷":
        note = "全国一卷阅读、语言文字运用、写作三部分与二卷同属 150 分卷，小题分值按 2025 年公开对照表：阅读Ⅱ第 8 题 4 分、第 9 题 6 分，阅读Ⅲ第 14 题 5 分，语言文字运用第 18、21、22 题为 4、4、4 分。若与卷首合计有出入，请改后再生成。"
    return _pack(
        preset_id=f"hs-chinese-{variant}",
        stage="高中",
        subject="语文",
        variant=variant,
        year_label="2025",
        source_note=note,
        total_score=None,
        duration_minutes=None,
        completeness="partial" if variant == "全国一卷" else "verified",
        multiple_rule="proportional",
        scoring_notes=["写作题是写作练习，非正式阅卷，生成前可以去掉。"],
        sections=[
            read_i,
            _section("阅读Ⅱ", read_ii_types, shared_material=True),
            _section("阅读Ⅲ", [_item("single_choice" if score == 3 else "short_answer", score) for score in read_iii_scores], shared_material=True),
            _section("阅读Ⅳ", [_item("short_answer", 3), _item("short_answer", 6)], shared_material=True),
            _section("名篇名句默写", [_item("fill_blank", 6)]),
            _section("语言文字运用", [_item("single_choice" if score <= 4 else "short_answer", score) for score in lang]),
            _section("写作", [_item("writing", 60)], writing_practice=True),
        ],
    )


def _english_gaokao(variant: str) -> dict:
    return _pack(
        preset_id=f"hs-english-{variant}",
        stage="高中",
        subject="英语",
        variant=variant,
        year_label="2025",
        source_note="预设依据 2025 年新高考全国一卷、二卷公开真题结构。听力本期默认不生成，本套按笔试部分计分。",
        total_score=None,
        duration_minutes=None,
        completeness="verified",
        multiple_rule="proportional",
        scoring_notes=["不含听力。正式考试时长 120 分钟含听力；本套为笔试部分，参考时长自行掌握。", "写作是写作练习，非正式阅卷，可以去掉。"],
        sections=[
            _section("听力", _repeat("single_choice", 20, 1.5), excluded=True, exclude_reason="一期不生成听力音频。正式卷听力约 30 分，已从本套满分扣除。"),
            _section("阅读理解", _repeat("single_choice", 15, 2.5), shared_material=True),
            _section("七选五", _repeat("banked_cloze", 5, 2.5), shared_material=True, bank_size=7),
            _section("完形填空", _repeat("cloze_choice", 15, 1), shared_material=True),
            _section("语法填空", _repeat("fill_blank", 10, 1.5), shared_material=True),
            _section("应用文写作", [_item("writing", 15)], writing_practice=True),
            _section("读后续写", [_item("writing", 25)], writing_practice=True),
        ],
    )


def _cq_select(subject: str) -> dict:
    common = "依据 2024 年版《重庆市普通高中学业水平选择性考试试卷结构》，并用 2025 年公开真题结构印证。2026 年招生办法仍为每科 100 分、75 分钟。若当年卷首不同，请改后再生成。"
    if subject == "物理":
        sections = [
            _section("单项选择题", _repeat("single_choice", 7, 4)),
            _section("多项选择题", _repeat("multiple_choice", 3, 5), partial_points=3),
            _section("非选择题", [_item("problem_solving", score) for score in (6, 9, 10, 14, 18)]),
        ]
        rule = "cq_partial"
        notes = ["多项选择题按公开卷面评分说明转述：全部选对得 5 分，选对但不全得 3 分，有选错得 0 分。若与当年卷首不一致，以卷首为准，可改。"]
    elif subject == "化学":
        sections = [
            _section("单项选择题", _repeat("single_choice", 14, 3)),
            _section("非选择题", [_item("problem_solving", score) for score in (14, 15, 14, 15)]),
        ]
        rule, notes = "proportional", []
    elif subject == "生物学":
        sections = [
            _section("单项选择题", _repeat("single_choice", 15, 3)),
            _section("非选择题", [_item("problem_solving", score) for score in (12, 10, 11, 10, 12)]),
        ]
        rule, notes = "proportional", []
    elif subject == "历史":
        sections = [
            _section("单项选择题", _repeat("single_choice", 15, 3)),
            _section("非选择题", [_item("problem_solving", score) for score in (20, 23, 12)]),
        ]
        rule, notes = "proportional", ["2025 年公开真题为 3 道非选择题。可以改回 4 道，满分仍应合计 55 分。"]
    elif subject == "地理":
        sections = [
            _section("单项选择题", _repeat("single_choice", 15, 3)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(55, 3)], score_pending=True, pending_note="各题分值待用卷首核对，当前先均分 55 分，请确认或修改。"),
        ]
        rule, notes = "proportional", ["非选择题各题分值待用卷首核对。"]
    else:
        sections = [
            _section("单项选择题", _repeat("single_choice", 16, 3)),
            _section("非选择题", [_item("problem_solving", 42), _item("problem_solving", 10)]),
        ]
        rule, notes = "proportional", ["2025 年公开摘要为 2 道非选择题，其中一题含多小问、合计 42 分。可以修改。"]
    return _pack(
        preset_id=f"hs-cq-{subject}",
        stage="高中",
        subject=subject,
        variant="重庆卷",
        year_label="2024 年版结构，2025 年真题印证",
        source_note=common,
        total_score=100,
        duration_minutes=75,
        completeness="partial" if subject == "地理" else "verified",
        multiple_rule=rule,
        scoring_notes=notes,
        sections=sections,
    )


def _sn_select(subject: str) -> dict:
    note = "依据陕西省教育考试院 2024 年 11 月公布的选择性考试试卷结构。官方给出的是区间，这里是区间内的默认取值，可以修改。不要把重庆卷的题量和分值套过来。"
    pending = "各题分值待补，请确认拆分。"
    if subject == "物理":
        sections = [
            _section("单项选择题", _repeat("single_choice", 7, 4)),
            _section("多项选择题", _repeat("multiple_choice", 3, 6)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(54, 5)], score_pending=True, pending_note=pending),
        ]
        rule = "proportional"
        notes = ["多选部分分规则未在结构文件写明，默认与全国卷数学相同：无错选按比例、有错选得 0，每题满分 6 分，可以修改。", pending]
    elif subject == "历史":
        sections = [
            _section("单项选择题", _repeat("single_choice", 16, 3)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(52, 4)], score_pending=True, pending_note=pending),
        ]
        rule, notes = "proportional", [pending]
    elif subject == "化学":
        sections = [
            _section("单项选择题", _repeat("single_choice", 14, 3)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(58, 4)], score_pending=True, pending_note=pending),
        ]
        rule, notes = "proportional", [pending]
    elif subject == "生物学":
        sections = [
            _section("单项选择题", _repeat("single_choice", 15, 3)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(55, 5)], score_pending=True, pending_note=pending),
        ]
        rule, notes = "proportional", [pending]
    elif subject == "思想政治":
        sections = [
            _section("单项选择题", _repeat("single_choice", 16, 3)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(52, 4)], score_pending=True, pending_note=pending),
        ]
        rule, notes = "proportional", [pending]
    else:
        sections = [
            _section("单项选择题", _repeat("single_choice", 15, 3)),
            _section("非选择题", [_item("problem_solving", score, score_pending=True) for score in _split(55, 3)], score_pending=True, pending_note=pending),
        ]
        rule, notes = "proportional", [pending]
    return _pack(
        preset_id=f"hs-sn-{subject}",
        stage="高中",
        subject=subject,
        variant="陕西卷",
        year_label="2024 年发布的区间结构",
        source_note=note,
        total_score=100,
        duration_minutes=75,
        completeness="partial",
        multiple_rule=rule,
        scoring_notes=notes,
        sections=sections,
    )


def _junior_cq(subject: str) -> dict | None:
    banner = "重庆预设以 2025 年试卷卷首或可印证的公开真题结构为默认，并允许按当年卷首修改。不是永久官方结构。"
    if subject == "数学":
        return _pack(
            preset_id="jh-cq-math",
            stage="初中",
            subject="数学",
            variant="重庆",
            year_label="2025",
            source_note="2025 年试卷卷首：选择题 10 题、填空题 6 题、解答题 9 题，满分 150。" + banner,
            total_score=150,
            duration_minutes=None,
            completeness="verified",
            multiple_rule="proportional",
            scoring_notes=[],
            sections=[
                _section("选择题", _repeat("single_choice", 10, 4)),
                _section("填空题", _repeat("fill_blank", 6, 4)),
                _section("解答题（一）", _repeat("problem_solving", 2, 8)),
                _section("解答题（二）", _repeat("problem_solving", 7, 10)),
            ],
        )
    if subject == "物理":
        return _pack(
            preset_id="jh-cq-physics",
            stage="初中",
            subject="物理",
            variant="重庆",
            year_label="2025",
            source_note="2025 年试卷卷首，满分 80 分，与化学共用 120 分钟。" + banner,
            total_score=80,
            duration_minutes=120,
            completeness="verified",
            multiple_rule="proportional",
            scoring_notes=["填空作图题里的作图小问本期改为文字作答。"],
            sections=[
                _section("选择题", _repeat("single_choice", 8, 3)),
                _section("填空作图题", _repeat("fill_blank", 6, 2, text_instead=True), text_instead=True),
                _section("实验探究题", [_item("problem_solving", score) for score in (6, 8, 8)]),
                _section("计算论述题", [_item("problem_solving", score) for score in (6, 8, 8)]),
            ],
        )
    if subject == "语文":
        return _pack(
            preset_id="jh-cq-chinese",
            stage="初中",
            subject="语文",
            variant="重庆",
            year_label="2025",
            source_note="2025 年公开真题结构摘要。各小题再细分若与卷首不同，生成前可以改。" + banner,
            total_score=150,
            duration_minutes=None,
            completeness="partial",
            multiple_rule="proportional",
            scoring_notes=["作文是写作练习，非正式阅卷，可以去掉。"],
            sections=[
                _section("语文知识及运用", _repeat("single_choice", 10, 2) + _repeat("fill_blank", 5, 2)),
                _section("古诗文积累", _repeat("fill_blank", 5, 2)),
                _section("文言文阅读", _repeat("short_answer", 3, 5), shared_material=True),
                _section("文学类阅读", [_item("short_answer", 11), _item("short_answer", 11)], shared_material=True, score_pending=True, pending_note="文学类阅读合计 22 分，小题分值可改。"),
                _section("实用类阅读", [_item("short_answer", 9), _item("short_answer", 9)], shared_material=True, score_pending=True, pending_note="实用类阅读合计 18 分，小题分值可改。"),
                _section("作文", [_item("writing", 55)], writing_practice=True),
            ],
        )
    if subject == "英语":
        return _pack(
            preset_id="jh-cq-english",
            stage="初中",
            subject="英语",
            variant="重庆",
            year_label="2025",
            source_note="2025 年公开结构摘要，满分 150。听力默认不生成。口语应用是书面对话补全，会生成。" + banner,
            total_score=None,
            duration_minutes=None,
            completeness="partial",
            multiple_rule="proportional",
            scoring_notes=["听力 35 分本期不生成，本套按 115 分计。", "书面表达是写作练习，可以去掉。"],
            sections=[
                _section("听力", _repeat("single_choice", 1, 35), excluded=True, exclude_reason="一期不生成听力。正式卷听力 35 分，已从本套满分扣除。"),
                _section("语法选择", _repeat("single_choice", 10, 1)),
                _section("完形填空", _repeat("cloze_choice", 15, 1), shared_material=True),
                _section("阅读理解", _repeat("single_choice", 10, 3), shared_material=True),
                _section("口语应用", _repeat("banked_cloze", 5, 2), shared_material=True, bank_size=7),
                _section("任务型阅读", _repeat("short_answer", 2, 5), shared_material=True),
                _section("完成句子", _repeat("fill_blank", 5, 2)),
                _section("概要补全", _repeat("fill_blank", 5, 2), shared_material=True),
                _section("书面表达", [_item("writing", 20)], writing_practice=True),
            ],
        )
    if subject == "化学":
        return _pack(
            preset_id="jh-cq-chem",
            stage="初中",
            subject="化学",
            variant="重庆",
            year_label="2025",
            source_note="2025 年公开摘要，满分 70。填空题各题分值待用卷首核对。" + banner,
            total_score=70,
            duration_minutes=120,
            completeness="partial",
            multiple_rule="proportional",
            scoring_notes=["填空题合计 23 分，各题分值待用卷首核对。"],
            sections=[
                _section("选择题", _repeat("single_choice", 15, 2)),
                _section("填空题", [_item("fill_blank", score, score_pending=True) for score in (5, 5, 5, 4, 4)], score_pending=True, pending_note="合计 23 分，各题分值待用卷首核对，可以拆分。"),
                _section("实验题", _repeat("problem_solving", 2, 6)),
                _section("计算题", [_item("problem_solving", 5)]),
            ],
        )
    if subject == "道德与法治":
        return _pack(
            preset_id="jh-cq-politics",
            stage="初中",
            subject="道德与法治",
            variant="重庆",
            year_label="2025",
            source_note="2025 年公开摘要，满分 50，开卷。软件不模拟带书。" + banner,
            total_score=50,
            duration_minutes=None,
            completeness="partial",
            multiple_rule="proportional",
            scoring_notes=["开卷：仅可带规定教科书。非选择题各题分值待补。"],
            sections=[
                _section("选择题", _repeat("single_choice", 10, 2)),
                _section("非选择题", [_item("short_answer", 10, score_pending=True) for _ in range(3)], score_pending=True, pending_note="非选择题合计 30 分，各题分值待补。"),
            ],
        )
    if subject == "历史":
        return _custom_shell(
            stage="初中",
            subject="历史",
            variant="重庆",
            year_label="2025",
            source_note="公开材料提到判断题、材料题、小论文，但不同摘要加总对不上 50 分。这里只提供满分 50 分、开卷，请自己添加大题。",
            total_score=50,
            scoring_notes=["开卷。细项待补，不内置一组加总错误的官方题量。"],
        )
    return None


def _xian(subject: str) -> dict:
    totals = {"语文": 120, "数学": 120, "英语": 120, "物理": 80, "道德与法治": 80, "化学": 60, "历史": 60}
    notes = ["语文一卷制，其余六科两卷制。各科题型题量在已核对来源中不完整，请按满分自己填写，系统不代填其他城市的题量。"]
    if subject == "英语":
        notes.append("满分 120 含听力 30 分。听力本期不生成，自定义时请按你要的笔试部分计分。")
    if subject == "道德与法治":
        notes.append("开卷。")
    return _custom_shell(
        stage="初中",
        subject=subject,
        variant="西安",
        year_label="2025",
        source_note=f"2025 年{subject}满分 {totals[subject]} 分可以核对。具体题量和每题分值未完整核对，结构按满分自定义。",
        total_score=totals[subject],
        scoring_notes=notes,
    )


def _primary(subject: str) -> dict:
    note = "这是产品提供的练习框架，不是某地教育局统一卷。道数和分值都可以改。"
    if subject == "语文":
        sections = [
            _section("积累与运用", _repeat("fill_blank", 10, 2) + _repeat("single_choice", 5, 2)),
            _section("阅读", _repeat("short_answer", 4, 10), shared_material=True),
            _section("习作", [_item("writing", 30)], writing_practice=True),
        ]
    elif subject == "数学":
        sections = [
            _section("选择", _repeat("single_choice", 10, 3)),
            _section("填空", _repeat("fill_blank", 8, 2)),
            _section("计算", _repeat("fill_blank", 4, 6)),
            _section("解决问题", _repeat("problem_solving", 3, 10)),
        ]
    else:
        sections = [
            _section("词汇与语法", _repeat("single_choice", 10, 2) + _repeat("fill_blank", 10, 2)),
            _section("阅读", _repeat("short_answer", 4, 10), shared_material=True),
            _section("写作", [_item("writing", 20)], writing_practice=True),
        ]
    packed = _pack(
        preset_id=f"primary-{subject}",
        stage="小学",
        subject=subject,
        variant="练习示例",
        year_label="练习示例",
        source_note=note,
        total_score=100,
        duration_minutes=None,
        completeness="example",
        multiple_rule="proportional",
        scoring_notes=["示例不是官方规定。未填年级时按小学中段把握。"],
        sections=sections,
    )
    return packed


def _grad(subject: str) -> dict:
    year = "2025 年结构与近年稳定结构一致，预览标明年份，允许修改。"
    if subject == "思想政治理论":
        return _pack(
            preset_id="grad-politics",
            stage="研究生",
            subject=subject,
            variant="考研公共课",
            year_label="2025",
            source_note="依据全国硕士研究生招生考试公开试卷结构。默认多选全对才得分，可以改成少选且无错选给部分分。" + year,
            total_score=100,
            duration_minutes=180,
            completeness="verified",
            multiple_rule="exact",
            scoring_notes=["多项选择题默认：全对才得 2 分，否则 0 分。可以改成少选且无错选给部分分。"],
            sections=[
                _section("单项选择题", _repeat("single_choice", 16, 1)),
                _section("多项选择题", _repeat("multiple_choice", 17, 2)),
                _section("材料分析题", _repeat("short_answer", 5, 10), shared_material=True),
            ],
        )
    if subject == "英语（一）":
        writing = [("小作文", 10), ("大作文", 20)]
        translation = 10
    elif subject == "英语（二）":
        writing = [("小作文", 10), ("大作文", 15)]
        translation = 15
    else:
        scope = "含高等数学、线性代数、概率统计。" if subject != "数学（二）" else "不含概率统计。"
        return _pack(
            preset_id=f"grad-{subject}",
            stage="研究生",
            subject=subject,
            variant="考研公共课",
            year_label="2025",
            source_note=f"数学（一）（二）（三）题型结构相同，满分 150，180 分钟。{scope}解答题各题分值待用卷首核对，合计须为 70 分。" + year,
            total_score=150,
            duration_minutes=180,
            completeness="partial",
            multiple_rule="proportional",
            scoring_notes=["解答题各题分值待用卷首核对，合计 70 分。"],
            sections=[
                _section("单项选择题", _repeat("single_choice", 10, 5)),
                _section("填空题", _repeat("fill_blank", 6, 5)),
                _section("解答题", [_item("problem_solving", score, score_pending=True) for score in _split(70, 6)], score_pending=True, pending_note="各题分值待用卷首核对，合计须为 70 分。"),
            ],
        )
    return _pack(
        preset_id=f"grad-{subject}",
        stage="研究生",
        subject=subject,
        variant="考研公共课",
        year_label="2025",
        source_note=f"{subject}按公开试卷结构。考研英语不单独设听力。写作标明非正式阅卷。" + year,
        total_score=100,
        duration_minutes=180,
        completeness="verified",
        multiple_rule="proportional",
        scoring_notes=["写作是写作练习，非正式阅卷。"],
        sections=[
            _section("完形填空", _repeat("cloze_choice", 20, 0.5), shared_material=True),
            _section("阅读 A", _repeat("single_choice", 20, 2), shared_material=True),
            _section("新题型", _repeat("banked_cloze", 5, 2), shared_material=True, bank_size=7),
            _section("翻译", [_item("short_answer", translation)]),
            *[_section(name, [_item("writing", score)], writing_practice=True) for name, score in writing],
        ],
    )


def _custom_shell(*, stage: str, subject: str, variant: str, year_label: str, source_note: str, total_score: float | None, scoring_notes: list[str]) -> dict:
    return _pack(
        preset_id=f"custom-{stage}-{subject}-{variant}",
        stage=stage,
        subject=subject,
        variant=variant,
        year_label=year_label,
        source_note=source_note,
        total_score=total_score,
        duration_minutes=None,
        completeness="custom_only",
        multiple_rule="proportional",
        scoring_notes=scoring_notes,
        sections=[],
    )


def _pack(**kwargs) -> dict:
    paper = dict(kwargs)
    paper["sections"] = _number(paper["sections"])
    included = [item for section in paper["sections"] if not section.get("excluded") for item in section["items"]]
    paper["total_score"] = _sum(included) if included else paper.get("total_score") or 0
    paper["batch_count"] = len(plan_batches(paper["sections"]))
    return paper


def _sum(items: list[dict]) -> float:
    total = round(sum(float(item["max_score"]) for item in items), 2)
    return int(total) if float(total).is_integer() else total


def _number(sections: list[dict]) -> list[dict]:
    numbered = []
    cursor = 1
    for section in sections:
        copied = deepcopy(section)
        if copied.get("excluded"):
            numbered.append(copied)
            continue
        for item in copied["items"]:
            item["id"] = cursor
            cursor += 1
        numbered.append(copied)
    return numbered


def plan_batches(sections: list[dict]) -> list[dict]:
    batches = []
    for section in sections:
        if section.get("excluded"):
            continue
        items = section.get("items") or []
        if not items:
            continue
        if section.get("shared_material"):
            batches.append(_batch(section, items))
            continue
        chunk: list[dict] = []
        chunk_heavy = None
        for item in items:
            heavy = item["type"] in {"problem_solving", "writing", "short_answer"}
            if heavy:
                if chunk:
                    batches.append(_batch(section, chunk))
                    chunk = []
                batches.append(_batch(section, [item]))
                chunk_heavy = None
                continue
            if chunk and (chunk_heavy or len(chunk) >= 4):
                batches.append(_batch(section, chunk))
                chunk = []
            chunk.append(item)
            chunk_heavy = False
        if chunk:
            batches.append(_batch(section, chunk))
    for index, batch in enumerate(batches, start=1):
        batch["index"] = index
        batch["status"] = "pending"
    return batches


def _batch(section: dict, items: list[dict]) -> dict:
    return {
        "section": section["name"],
        "shared_material": bool(section.get("shared_material")),
        "bank_size": section.get("bank_size") or 0,
        "text_instead": bool(section.get("text_instead")),
        "writing_practice": bool(section.get("writing_practice")),
        "items": [
            {
                "id": item["id"],
                "type": item["type"],
                "max_score": item["max_score"],
                "text_instead": bool(item.get("text_instead") or section.get("text_instead")),
            }
            for item in items
        ],
    }


def lookup_preset(stage: str, subject: str, variant: str) -> dict:
    if stage == "高中" and subject == "数学" and variant in {"全国二卷", "全国一卷"}:
        return _math_gaokao(variant)
    if stage == "高中" and subject == "语文" and variant in {"全国二卷", "全国一卷"}:
        return _chinese(variant)
    if stage == "高中" and subject == "英语" and variant in {"全国二卷", "全国一卷"}:
        return _english_gaokao(variant)
    if stage == "高中" and subject in HS_SELECT and variant == "重庆卷":
        return _cq_select(subject)
    if stage == "高中" and subject in HS_SELECT and variant == "陕西卷":
        return _sn_select(subject)
    if stage == "高中" and variant == "自定义结构":
        return _custom_shell(stage=stage, subject=subject or "自定义科目", variant=variant, year_label="", source_note="没有使用正式卷预设。请自己添加大题、题型、道数和分值。", total_score=0, scoring_notes=["这是自定义结构，不是正式大纲卷。"])
    if stage == "初中" and variant == "重庆":
        found = _junior_cq(subject)
        if found:
            return found
    if stage == "初中" and variant == "西安" and subject in {"语文", "数学", "英语", "物理", "道德与法治", "化学", "历史"}:
        return _xian(subject)
    if stage == "初中" and variant in {"", "自定义结构"}:
        return _custom_shell(stage="初中", subject=subject or "自定义科目", variant="自定义结构", year_label="", source_note="未选择地区时不套用某一市的中考结构。请自己添加大题。", total_score=0, scoring_notes=["这是自定义结构，不是某一市的正式卷。"])
    if stage == "小学" and subject in PRIMARY_SUBJECTS:
        return _primary(subject)
    if stage == "大学":
        return _custom_shell(stage="大学", subject=subject or "自定义科目", variant="自定义结构", year_label="", source_note="大学各专业没有统一的正式大纲卷。请自定大题、题型、道数和分值，不要写成大学官方考试卷。", total_score=0, scoring_notes=["自定义结构，不是某校期末原卷。"])
    if stage == "研究生" and subject in GRAD_SUBJECTS:
        return _grad(subject)
    if stage == "研究生":
        return _custom_shell(stage="研究生", subject=subject or "自定义科目", variant="自定义结构", year_label="", source_note="除考研公共课外，专业课没有全国统一卷。请自定结构。", total_score=0, scoring_notes=["自定义结构。"])
    if stage == "自定义":
        return _custom_shell(stage="自定义", subject=subject or "自定义科目", variant="自定义结构", year_label="", source_note="请按对象说明自定结构。", total_score=0, scoring_notes=["自定义结构。"])
    return _custom_shell(stage=stage or "自定义", subject=subject or "自定义科目", variant=variant or "自定义结构", year_label="", source_note="没有可靠的正式卷预设。请自己添加大题。", total_score=0, scoring_notes=["这是自定义结构，不是正式大纲卷。"])


def apply_exam_type(paper: dict, exam_type: str) -> dict:
    result = deepcopy(paper)
    result["exam_type"] = exam_type
    if result["completeness"] == "custom_only" or not any(not section.get("excluded") for section in result["sections"]):
        result["framework_note"] = "没有可缩短的正式栏目。请自己添加大题。"
        result["batch_count"] = len(plan_batches(result["sections"]))
        return result
    if exam_type in FORMAL or exam_type == "":
        result["framework_note"] = ""
        return _refresh(result)
    if exam_type in TERM:
        if result["stage"] == "小学":
            result["framework_note"] = "这是产品提供的期末练习框架，不是某地教育局统一卷，可以修改。"
        elif result["stage"] in {"大学", "研究生"} and result["variant"] != "考研公共课":
            result["framework_note"] = "请自定结构。这不是大学官方期末卷。"
        elif exam_type == "补考":
            result["framework_note"] = "补考按期末综合范围把握，难度与期末相当。结构可以修改。"
        else:
            result["framework_note"] = "学校期末模拟框架，不是中考或高考原卷。题型栏目来自对应正式卷预设，确认或改道数后再生成。"
        return _refresh(result)
    ratio = 1 / 3 if exam_type == "单元测验" else 1 / 2
    result["duration_minutes"] = None
    result["framework_note"] = "常见练习框架，非官方结构，可改。时长不沿用正式卷。"
    if exam_type not in SHORT:
        result["framework_note"] = "自填的考试类型按月考缩短：常见练习框架，非官方结构，可改。时长不沿用正式卷。"
    for section in result["sections"]:
        if section.get("excluded") or not section.get("items"):
            continue
        count = len(section["items"])
        kept = max(1, math.ceil(count * ratio))
        heavy = [item for item in section["items"] if item["type"] in {"problem_solving", "writing"}]
        if heavy and exam_type == "单元测验":
            heavy_kept = [item for item in section["items"] if item["type"] in {"problem_solving", "writing"}][:2]
            light = [item for item in section["items"] if item["type"] not in {"problem_solving", "writing"}]
            light_kept = light[: max(0, kept - len(heavy_kept))] if light else []
            if not light:
                section["items"] = heavy_kept or section["items"][:1]
            else:
                section["items"] = (light_kept or light[:1]) + heavy_kept
            continue
        section["items"] = section["items"][:kept]
    return _refresh(result)


def _refresh(paper: dict) -> dict:
    paper["sections"] = _number(paper["sections"])
    included = [item for section in paper["sections"] if not section.get("excluded") for item in section["items"]]
    paper["total_score"] = _sum(included) if included else 0
    paper["batch_count"] = len(plan_batches(paper["sections"]))
    return paper


def present(stage: str, subject: str, variant: str, exam_type: str) -> dict:
    paper = apply_exam_type(lookup_preset(stage, subject, variant), exam_type)
    return paper
