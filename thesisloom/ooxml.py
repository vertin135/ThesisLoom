"""Small OOXML helpers used by the formatter.

The module deliberately works on lxml elements and only uses python-docx for
high-level document access.  Keeping the XML helpers explicit makes the
generated fields, bookmarks and section properties easy to inspect and test.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Iterable

from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS = "http://www.w3.org/XML/1998/namespace"

NS = {"w": W_NS, "r": R_NS}


def w(local: str) -> str:
    return f"{{{W_NS}}}{local}"


def r(local: str) -> str:
    return f"{{{R_NS}}}{local}"


def rel(local: str) -> str:
    return f"{{{REL_NS}}}{local}"


def ct(local: str) -> str:
    return f"{{{CT_NS}}}{local}"


def w_el(local: str, **attrs: str) -> etree._Element:
    node = etree.Element(w(local), nsmap={"w": W_NS})
    for key, value in attrs.items():
        node.set(w(key), value)
    return node


def add(parent: etree._Element, local: str, **attrs: str) -> etree._Element:
    node = etree.SubElement(parent, w(local))
    for key, value in attrs.items():
        node.set(w(key), value)
    return node


def val(node: etree._Element | None) -> str:
    if node is None:
        return ""
    return node.get(w("val"), "")


def paragraph_text(p: etree._Element) -> str:
    """Visible paragraph text, excluding field instructions."""
    return "".join(t.text or "" for t in p.iter(w("t")))


def paragraph_has_drawing(p: etree._Element) -> bool:
    return any(
        True
        for _ in p.iter(
            w("drawing"),
            w("pict"),
            w("object"),
        )
    )


def paragraph_has_page_break(p: etree._Element) -> bool:
    for br in p.iter(w("br")):
        if br.get(w("type")) == "page":
            return True
    return False


def paragraph_is_blank(p: etree._Element) -> bool:
    if paragraph_text(p).strip():
        return False
    if paragraph_has_drawing(p) or paragraph_has_page_break(p):
        return False
    if p.find(".//" + w("fldChar")) is not None:
        return False
    if p.find(".//" + w("bookmarkStart")) is not None:
        return False
    return True


def p_style(p: etree._Element) -> str:
    return val(p.find(w("pPr") + "/" + w("pStyle")))


def set_p_style(p: etree._Element, style_id: str) -> None:
    ppr = p.find(w("pPr"))
    if ppr is None:
        ppr = etree.Element(w("pPr"))
        p.insert(0, ppr)
    ps = ppr.find(w("pStyle"))
    if ps is None:
        ps = etree.Element(w("pStyle"))
        ppr.insert(0, ps)
    ps.set(w("val"), style_id)


def ensure_ppr(p: etree._Element) -> etree._Element:
    ppr = p.find(w("pPr"))
    if ppr is None:
        ppr = etree.Element(w("pPr"))
        p.insert(0, ppr)
    return ppr


def make_run(text: str = "", *, preserve_space: bool = True) -> etree._Element:
    run = etree.Element(w("r"))
    if text:
        node = etree.SubElement(run, w("t"))
        node.text = text
        if preserve_space and (text[:1].isspace() or text[-1:].isspace()):
            node.set(f"{{{XML_NS}}}space", "preserve")
    return run


def make_text_run(text: str) -> etree._Element:
    return make_run(text)


def make_tab_run() -> etree._Element:
    run = etree.Element(w("r"))
    etree.SubElement(run, w("tab"))
    return run


def make_field_runs(
    instruction: str,
    cached: str = "",
    *,
    dirty: bool = False,
) -> list[etree._Element]:
    """Return a complex field as begin / instr / separate / result / end."""
    runs: list[etree._Element] = []
    begin = etree.Element(w("r"))
    fld = etree.SubElement(begin, w("fldChar"))
    fld.set(w("fldCharType"), "begin")
    if dirty:
        fld.set(w("dirty"), "true")
    runs.append(begin)

    instr_run = etree.Element(w("r"))
    instr = etree.SubElement(instr_run, w("instrText"))
    instr.set(f"{{{XML_NS}}}space", "preserve")
    instr.text = f" {instruction.strip()} "
    runs.append(instr_run)

    sep = etree.Element(w("r"))
    etree.SubElement(sep, w("fldChar")).set(w("fldCharType"), "separate")
    runs.append(sep)

    if cached:
        runs.append(make_run(cached))

    end = etree.Element(w("r"))
    etree.SubElement(end, w("fldChar")).set(w("fldCharType"), "end")
    runs.append(end)
    return runs


def append_field(
    parent: etree._Element,
    instruction: str,
    cached: str = "",
    *,
    dirty: bool = False,
) -> None:
    for run in make_field_runs(instruction, cached, dirty=dirty):
        parent.append(run)


def strip_ppr_for_style(p: etree._Element, *, keep_numpr: bool = False) -> None:
    """Remove direct paragraph formatting while keeping the paragraph style."""
    ppr = p.find(w("pPr"))
    if ppr is None:
        return
    for child in list(ppr):
        local = etree.QName(child).localname
        if local in {"pStyle", "sectPr"}:
            continue
        if local == "numPr" and keep_numpr:
            continue
        ppr.remove(child)


def strip_run_formatting(run: etree._Element) -> None:
    """Remove fonts, sizes, colours and other direct character formatting."""
    rpr = run.find(w("rPr"))
    if rpr is None:
        return
    keep = {"b", "i", "u", "vertAlign", "strike", "caps", "smallCaps"}
    for child in list(rpr):
        if etree.QName(child).localname not in keep:
            rpr.remove(child)
    if len(rpr) == 0:
        run.remove(rpr)


def strip_paragraph_run_formatting(p: etree._Element) -> None:
    for run in p.iter(w("r")):
        strip_run_formatting(run)


def first_run(p: etree._Element) -> etree._Element | None:
    for child in p:
        if child.tag == w("r"):
            return child
    return None


def insert_text_before_runs(p: etree._Element, text: str) -> None:
    if not text:
        return
    new_run = make_run(text)
    ppr = p.find(w("pPr"))
    insert_at = 0 if ppr is None else list(p).index(ppr) + 1
    # Keep bookmarks wrapping the new text when the paragraph begins with one.
    for i, child in enumerate(p):
        if i < insert_at:
            continue
        if child.tag in {w("bookmarkStart"), w("proofErr")}:
            insert_at = i + 1
        else:
            break
    p.insert(insert_at, new_run)


def trim_leading_text(p: etree._Element, count: int) -> None:
    """Remove *count* characters of visible text from the start of a paragraph."""
    remaining = count
    for t in p.iter(w("t")):
        if remaining <= 0:
            break
        text = t.text or ""
        take = min(len(text), remaining)
        t.text = text[take:]
        remaining -= take


def replace_paragraph_content(
    p: etree._Element,
    new_children: Iterable[etree._Element],
    *,
    preserve_bookmarks: bool = True,
) -> None:
    """Replace paragraph runs with *new_children*, optionally keeping bookmarks."""
    ppr = p.find(w("pPr"))
    bookmarks: list[etree._Element] = []
    if preserve_bookmarks:
        bookmarks = [
            child
            for child in p
            if child.tag in {w("bookmarkStart"), w("bookmarkEnd")}
        ]
    for child in list(p):
        if child is ppr:
            continue
        p.remove(child)
    for child in new_children:
        p.append(child)
    for bm in bookmarks:
        p.append(bm)


def clone(node: etree._Element) -> etree._Element:
    return deepcopy(node)


def xml_bytes(node: etree._Element) -> bytes:
    return etree.tostring(node, xml_declaration=True, encoding="UTF-8", standalone=True)


def xml_text(node: etree._Element) -> str:
    return etree.tostring(node, encoding="unicode")


def local_name(node: etree._Element) -> str:
    return etree.QName(node).localname
