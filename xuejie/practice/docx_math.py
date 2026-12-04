"""把题干里的 LaTeX 写成 Word 公式，避免把 \\(a_{n}\\) 原样塞进段落。"""

from __future__ import annotations

from lxml import etree

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

etree.register_namespace("m", M_NS)


def _m(tag: str) -> etree._Element:
    return etree.Element(f"{{{M_NS}}}{tag}")


def _w(tag: str) -> etree._Element:
    return etree.Element(f"{{{W_NS}}}{tag}")


def _set(element: etree._Element, name: str, value: str) -> None:
    element.set(f"{{{M_NS}}}{name}", value)


def omath_from_latex(tex: str, size_pt: float) -> etree._Element | None:
    from latex2mathml.converter import convert

    try:
        mathml = convert(tex)
        root = etree.fromstring(mathml.encode("utf-8"))
    except Exception:
        return None
    omath = _m("oMath")
    _consume(omath, root, size_pt)
    if len(omath) == 0:
        return None
    return omath


def _consume(parent: etree._Element, node: etree._Element, size_pt: float) -> None:
    tag = etree.QName(node).localname
    if tag in {"math", "mrow", "mstyle", "mpadded", "mphantom", "semantics"}:
        for child in node:
            if etree.QName(child).localname == "annotation":
                continue
            _consume(parent, child, size_pt)
        return
    if tag in {"mi", "mn", "mo", "mtext", "ms"}:
        _append_text(parent, node.text or "", tag, size_pt)
        return
    if tag == "mspace":
        _append_text(parent, " ", "mtext", size_pt)
        return
    if tag == "msub":
        _script(parent, node, size_pt, "sSub", "sub")
        return
    if tag == "msup":
        _script(parent, node, size_pt, "sSup", "sup")
        return
    if tag == "msubsup":
        _subsup(parent, node, size_pt)
        return
    if tag == "mfrac":
        _frac(parent, node, size_pt)
        return
    if tag == "msqrt":
        _rad(parent, node, size_pt, degree=None)
        return
    if tag == "mroot":
        children = list(node)
        degree = children[1] if len(children) > 1 else None
        base = children[0] if children else None
        _rad(parent, base, size_pt, degree=degree)
        return
    if tag == "mfenced":
        _fenced(parent, node, size_pt)
        return
    if tag in {"mover", "munder", "munderover"}:
        _limits(parent, node, size_pt, tag)
        return
    if tag == "mtable":
        _table(parent, node, size_pt)
        return
    for child in node:
        _consume(parent, child, size_pt)
    if node.text and not len(node):
        _append_text(parent, node.text, "mtext", size_pt)


def _script(parent: etree._Element, node: etree._Element, size_pt: float, tag: str, slot: str) -> None:
    children = list(node)
    if len(children) < 2:
        for child in children:
            _consume(parent, child, size_pt)
        return
    element = _m(tag)
    props = _m(f"{tag}Pr")
    props.append(_ctrl(size_pt))
    element.append(props)
    base = _m("e")
    _consume(base, children[0], size_pt)
    script = _m(slot)
    _consume(script, children[1], size_pt)
    element.append(base)
    element.append(script)
    parent.append(element)


def _subsup(parent: etree._Element, node: etree._Element, size_pt: float) -> None:
    children = list(node)
    if len(children) < 3:
        for child in children:
            _consume(parent, child, size_pt)
        return
    element = _m("sSubSup")
    props = _m("sSubSupPr")
    props.append(_ctrl(size_pt))
    element.append(props)
    base, sub, sup = _m("e"), _m("sub"), _m("sup")
    _consume(base, children[0], size_pt)
    _consume(sub, children[1], size_pt)
    _consume(sup, children[2], size_pt)
    element.extend((base, sub, sup))
    parent.append(element)


def _frac(parent: etree._Element, node: etree._Element, size_pt: float) -> None:
    children = list(node)
    if len(children) < 2:
        for child in children:
            _consume(parent, child, size_pt)
        return
    element = _m("f")
    props = _m("fPr")
    props.append(_ctrl(size_pt))
    element.append(props)
    num, den = _m("num"), _m("den")
    _consume(num, children[0], size_pt)
    _consume(den, children[1], size_pt)
    element.extend((num, den))
    parent.append(element)


def _rad(parent: etree._Element, node: etree._Element | None, size_pt: float, degree: etree._Element | None) -> None:
    element = _m("rad")
    props = _m("radPr")
    if degree is None:
        hide = _m("degHide")
        _set(hide, "val", "1")
        props.append(hide)
    props.append(_ctrl(size_pt))
    element.append(props)
    deg = _m("deg")
    if degree is not None:
        _consume(deg, degree, size_pt)
    body = _m("e")
    if node is not None:
        if etree.QName(node).localname == "msqrt":
            for child in node:
                _consume(body, child, size_pt)
        else:
            _consume(body, node, size_pt)
    element.extend((deg, body))
    parent.append(element)


def _fenced(parent: etree._Element, node: etree._Element, size_pt: float) -> None:
    open_char = node.get("open", "(")
    close_char = node.get("close", ")")
    element = _m("d")
    props = _m("dPr")
    begin = _m("begChr")
    _set(begin, "val", open_char)
    end = _m("endChr")
    _set(end, "val", close_char)
    props.extend((begin, end, _ctrl(size_pt)))
    element.append(props)
    body = _m("e")
    for child in node:
        _consume(body, child, size_pt)
    element.append(body)
    parent.append(element)


def _limits(parent: etree._Element, node: etree._Element, size_pt: float, tag: str) -> None:
    children = list(node)
    if not children:
        return
    if tag == "mover" and len(children) >= 2 and (children[1].text or "").strip() in {"^", "ˆ", "→", "⃗", "¯", "ˉ"}:
        element = _m("acc")
        props = _m("accPr")
        char = _m("chr")
        accent = "⃗" if (children[1].text or "").strip() in {"→", "⃗"} else "̂"
        _set(char, "val", accent)
        props.extend((char, _ctrl(size_pt)))
        element.append(props)
        base = _m("e")
        _consume(base, children[0], size_pt)
        element.append(base)
        parent.append(element)
        return
    for child in children:
        _consume(parent, child, size_pt)


def _table(parent: etree._Element, node: etree._Element, size_pt: float) -> None:
    matrix = _m("m")
    props = _m("mPr")
    props.append(_ctrl(size_pt))
    matrix.append(props)
    for row in node:
        if etree.QName(row).localname != "mtr":
            continue
        line = _m("mr")
        for cell in row:
            if etree.QName(cell).localname != "mtd":
                continue
            entry = _m("e")
            for child in cell:
                _consume(entry, child, size_pt)
            line.append(entry)
        matrix.append(line)
    parent.append(matrix)


def _ctrl(size_pt: float) -> etree._Element:
    ctrl = _m("ctrlPr")
    ctrl.append(_run_props(size_pt))
    return ctrl


def _run_props(size_pt: float) -> etree._Element:
    props = _w("rPr")
    fonts = _w("rFonts")
    fonts.set(f"{{{W_NS}}}ascii", "Cambria Math")
    fonts.set(f"{{{W_NS}}}hAnsi", "Cambria Math")
    fonts.set(f"{{{W_NS}}}cs", "Cambria Math")
    size = _w("sz")
    half = str(max(2, int(round(size_pt * 2))))
    size.set(f"{{{W_NS}}}val", half)
    size_cs = _w("szCs")
    size_cs.set(f"{{{W_NS}}}val", half)
    props.extend((fonts, size, size_cs))
    return props


def _append_text(parent: etree._Element, text: str, kind: str, size_pt: float) -> None:
    text = text.replace("\u2061", "").replace("\u2062", "")
    if text == "":
        return
    for piece, style in _styled_pieces(text, kind):
        run = _m("r")
        math_props = _m("rPr")
        if style != "i":
            sty = _m("sty")
            _set(sty, "val", style)
            math_props.append(sty)
            run.append(math_props)
        elif len(math_props):
            run.append(math_props)
        run.append(_run_props(size_pt))
        slot = _m("t")
        if piece[:1].isspace() or piece[-1:].isspace():
            slot.set(XML_SPACE, "preserve")
        slot.text = piece
        run.append(slot)
        parent.append(run)


def _styled_pieces(text: str, kind: str) -> list[tuple[str, str]]:
    default = "p" if kind != "mi" else "i"
    if kind == "mi" and len(text) > 1:
        default = "p"
    pieces: list[tuple[str, str]] = []
    for char in text:
        mapped, style = _math_letter(char)
        style = style or default
        if pieces and pieces[-1][1] == style:
            pieces[-1] = (pieces[-1][0] + mapped, style)
        else:
            pieces.append((mapped, style))
    return pieces


def _math_letter(char: str) -> tuple[str, str | None]:
    code = ord(char)
    blocks = (
        (0x1D400, 0x1D419, "A", "b"),
        (0x1D41A, 0x1D433, "a", "b"),
        (0x1D434, 0x1D44D, "A", "i"),
        (0x1D44E, 0x1D467, "a", "i"),
        (0x1D468, 0x1D481, "A", "bi"),
        (0x1D482, 0x1D49B, "a", "bi"),
    )
    for start, end, base, style in blocks:
        if start <= code <= end:
            return chr(ord(base) + code - start), style
    return char, None
