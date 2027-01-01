"""Table of contents: bookmarks, cached entries and PAGEREF fields."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from lxml import etree

from .ooxml import (
    W_NS,
    add,
    ensure_ppr,
    make_field_runs,
    make_run,
    make_tab_run,
    p_style,
    paragraph_text,
    set_p_style,
    strip_paragraph_run_formatting,
    strip_ppr_for_style,
    val,
    w,
    w_el,
)


@dataclass
class TocEntry:
    text: str
    bookmark: str
    level: int
    page: str = "1"


class BookmarkAllocator:
    def __init__(self, root: etree._Element) -> None:
        highest = 0
        names: set[str] = set()
        for node in root.iter(w("bookmarkStart")):
            names.add(node.get(w("name"), ""))
            try:
                highest = max(highest, int(node.get(w("id"), "0")))
            except ValueError:
                continue
        self.next_id = highest + 1
        self.names = names
        self.counter = 0

    def new_name(self) -> str:
        while True:
            self.counter += 1
            name = f"_TocTL{self.counter:05d}"
            if name not in self.names:
                self.names.add(name)
                return name

    def add_to_paragraph(self, p: etree._Element, name: str) -> None:
        start = w_el("bookmarkStart", id=str(self.next_id), name=name)
        end = w_el("bookmarkEnd", id=str(self.next_id))
        self.next_id += 1
        ppr = p.find(w("pPr"))
        insert_at = 0 if ppr is None else list(p).index(ppr) + 1
        for i, child in enumerate(p):
            if i < insert_at:
                continue
            if child.tag in {w("bookmarkStart"), w("proofErr")}:
                insert_at = i + 1
            else:
                break
        p.insert(insert_at, start)
        p.append(end)


def apply_toc_title(p: etree._Element, style_id: str) -> None:
    set_p_style(p, style_id)
    strip_ppr_for_style(p, keep_numpr=False)
    ppr = ensure_ppr(p)
    # Never let the contents title list itself in the generated TOC.
    numpr = etree.SubElement(ppr, w("numPr"))
    etree.SubElement(numpr, w("ilvl")).set(w("val"), "0")
    etree.SubElement(numpr, w("numId")).set(w("val"), "0")
    etree.SubElement(ppr, w("outlineLvl")).set(w("val"), "9")
    strip_paragraph_run_formatting(p)


def make_toc_title(style_id: str, text: str = "目录") -> etree._Element:
    p = etree.Element(w("p"))
    p.append(make_run(text))
    apply_toc_title(p, style_id)
    return p


def _toc_entry_paragraph(
    entry: TocEntry,
    *,
    first: bool,
    last: bool,
    levels: int,
    style_id: str,
) -> etree._Element:
    p = etree.Element(w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    etree.SubElement(ppr, w("pStyle")).set(w("val"), style_id)
    tabs = etree.SubElement(ppr, w("tabs"))
    etree.SubElement(tabs, w("tab")).attrib.update(
        {w("val"): "right", w("leader"): "dot", w("pos"): "8300"}
    )
    if entry.level > 1:
        etree.SubElement(ppr, w("ind")).set(w("left"), str((entry.level - 1) * 420))

    if first:
        for run in make_field_runs(
            f'TOC \\o "1-{levels}" \\h \\z \\u', "", dirty=True
        )[:2]:
            p.append(run)
        # separate
        sep = etree.Element(w("r"))
        etree.SubElement(sep, w("fldChar")).set(w("fldCharType"), "separate")
        p.append(sep)

    hyperlink = etree.SubElement(p, w("hyperlink"))
    hyperlink.set(w("anchor"), entry.bookmark)
    hyperlink.set(w("history"), "1")
    hyperlink.append(make_run(entry.text))
    hyperlink.append(make_tab_run())
    for run in make_field_runs(
        f"PAGEREF {entry.bookmark} \\h", entry.page, dirty=True
    ):
        hyperlink.append(run)

    if last:
        end = etree.Element(w("r"))
        etree.SubElement(end, w("fldChar")).set(w("fldCharType"), "end")
        p.append(end)
    return p


def build_toc_sdt(entries: Iterable[TocEntry], *, levels: int, style_ids: dict[str, str]) -> etree._Element:
    entries = list(entries)
    sdt = etree.Element(w("sdt"))
    sdt_pr = etree.SubElement(sdt, w("sdtPr"))
    doc_part = etree.SubElement(sdt_pr, w("docPartObj"))
    gallery = etree.SubElement(doc_part, w("docPartGallery"))
    gallery.set(w("val"), "Table of Contents")
    etree.SubElement(doc_part, w("docPartUnique"))
    content = etree.SubElement(sdt, w("sdtContent"))

    if not entries:
        p = etree.Element(w("p"))
        ppr = etree.SubElement(p, w("pPr"))
        etree.SubElement(ppr, w("pStyle")).set(w("val"), style_ids.get("toc1", "TOC1"))
        for run in make_field_runs(
            f'TOC \\o "1-{levels}" \\h \\z \\u', "（请在 Word 中更新目录）", dirty=True
        ):
            p.append(run)
        content.append(p)
        return sdt

    for i, entry in enumerate(entries):
        level = max(1, min(3, entry.level))
        style_id = style_ids.get(f"toc{level}", style_ids.get("toc1", "TOC1"))
        content.append(
            _toc_entry_paragraph(
                entry,
                first=(i == 0),
                last=(i == len(entries) - 1),
                levels=levels,
                style_id=style_id,
            )
        )
    return sdt


def set_cached_page_numbers(sdt: etree._Element, pages: list[str]) -> None:
    """Optional hook for hosts that can paginate the document."""
    results = sdt.findall(".//" + w("instrText"))
    page_results = [
        node
        for node in results
        if "PAGEREF" in (node.text or "").upper()
    ]
    for node, page in zip(page_results, pages):
        run = node.getparent()
        # The cached result is the next w:t following the separate fldChar.
        parent = run.getparent() if run is not None else None
        if parent is None:
            continue
        seen_separate = False
        for sibling in list(parent):
            if sibling is run:
                continue
            fld = sibling.find(w("fldChar"))
            if fld is not None and fld.get(w("fldCharType")) == "separate":
                seen_separate = True
                continue
            if seen_separate:
                t = sibling.find(w("t"))
                if t is not None:
                    t.text = page
                    break
