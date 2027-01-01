"""Template inspection and style merging."""

from __future__ import annotations

import re
import zipfile
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from lxml import etree

from .numbering import NumberingResolver
from .ooxml import (
    W_NS,
    clone,
    local_name,
    paragraph_text,
    val,
    w,
    w_el,
    xml_bytes,
)


ROLE_ALIASES: dict[str, list[str]] = {
    "normal": ["normal", "正文", "正文文本"],
    "h1": ["heading 1", "标题 1", "标题1", "一级标题", "章标题", "1级标题"],
    "h2": ["heading 2", "标题 2", "标题2", "二级标题", "节标题", "2级标题"],
    "h3": ["heading 3", "标题 3", "标题3", "三级标题", "3级标题"],
    "h4": ["heading 4", "标题 4", "标题4", "四级标题", "4级标题"],
    "caption": ["caption", "题注", "图题", "表题", "图注", "表注"],
    "toc_title": ["toc heading", "toc 标题", "目录标题", "目录题", "contents heading"],
    "toc1": ["toc 1", "toc1", "目录 1", "目录1", "toc一级"],
    "toc2": ["toc 2", "toc2", "目录 2", "目录2", "toc二级"],
    "toc3": ["toc 3", "toc3", "目录 3", "目录3", "toc三级"],
    "reference": ["bibliography", "参考文献", "书目", "references", "reference"],
}


def _norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower().replace("\u3000", " "))


@dataclass
class TemplateProfile:
    path: str | None = None
    style_ids: dict[str, str] = field(default_factory=dict)
    style_names: dict[str, str] = field(default_factory=dict)
    heading_numbering_visible: dict[str, bool] = field(default_factory=dict)
    header_text: str = ""
    page_setup_xml: str = ""
    source: str = "file"
    toc_levels_available: int = 3

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "source": self.source,
            "style_ids": dict(self.style_ids),
            "style_names": dict(self.style_names),
            "heading_numbering_visible": dict(self.heading_numbering_visible),
            "header_text": self.header_text,
            "toc_levels_available": self.toc_levels_available,
        }


def read_zip_xml(z: zipfile.ZipFile, name: str) -> etree._Element | None:
    try:
        data = z.read(name)
    except KeyError:
        return None
    try:
        return etree.fromstring(data)
    except etree.XMLSyntaxError:
        return None


def index_styles(styles_root: etree._Element) -> dict[str, dict]:
    records: dict[str, dict] = {}
    for node in styles_root.findall(w("style")):
        if node.get(w("type")) != "paragraph":
            continue
        style_id = node.get(w("styleId"))
        if not style_id:
            continue
        name_node = node.find(w("name"))
        records[style_id] = {
            "id": style_id,
            "name": val(name_node),
            "basedOn": val(node.find(w("basedOn"))),
            "link": val(node.find(w("link"))),
            "element": node,
            "default": node.get(w("default")) in {"1", "true", "on"},
        }
    return records


def style_numpr_resolver(styles_root: etree._Element):
    records = index_styles(styles_root)

    def resolve(style_id: str) -> tuple[int, int] | None:
        seen: set[str] = set()
        current = style_id
        while current and current not in seen:
            seen.add(current)
            record = records.get(current)
            if record is None:
                return None
            numpr = record["element"].find(w("pPr") + "/" + w("numPr"))
            if numpr is not None:
                num_node = numpr.find(w("numId"))
                ilvl_node = numpr.find(w("ilvl"))
                try:
                    num_id = int(val(num_node) or 0)
                except ValueError:
                    num_id = 0
                try:
                    ilvl = int(val(ilvl_node) or 0)
                except ValueError:
                    ilvl = 0
                return (num_id, ilvl)
            current = record["basedOn"]
        return None

    return resolve


def _visible_heading_numbering(
    style_id: str,
    styles_root: etree._Element,
    numbering_root: etree._Element | None,
) -> bool:
    resolver = NumberingResolver(numbering_root, style_numpr_resolver(styles_root))
    numpr = style_numpr_resolver(styles_root)(style_id)
    if not numpr:
        return False
    num_id, ilvl = numpr
    if num_id <= 0 or numbering_root is None:
        return False
    level = resolver.level_definition(num_id, ilvl)
    if not level:
        return False
    return level["fmt"] != "none" and bool(level["text"])


def _header_plain_text(header_root: etree._Element) -> str:
    lines: list[str] = []
    for p in header_root.iter(w("p")):
        instr = "".join(node.text or "" for node in p.iter(w("instrText")))
        if "PAGE" in instr.upper() or "STYLEREF" in instr.upper():
            continue
        text = paragraph_text(p).strip()
        if text:
            lines.append(text)
    return " ".join(lines)


def extract_header_text(z: zipfile.ZipFile, document_root: etree._Element | None) -> str:
    # Prefer the default header referenced by the final section.
    targets: list[str] = []
    if document_root is not None:
        sect = document_root.find(w("body") + "/" + w("sectPr"))
        if sect is not None:
            rels = read_zip_xml(z, "word/_rels/document.xml.rels")
            rel_map: dict[str, str] = {}
            if rels is not None:
                for rel in rels:
                    rel_map[rel.get("Id", "")] = rel.get("Target", "")
            for kind in ("default", "even", "first"):
                for ref in sect.findall(w("headerReference")):
                    if ref.get(w("type")) != kind:
                        continue
                    target = rel_map.get(ref.get(f"{{http://schemas.openxmlformats.org/officeDocument/2006/relationships}}id"), "")
                    if target:
                        targets.append("word/" + target.lstrip("/").replace("word/", ""))
    # Fall back to every header part in the package.
    for name in sorted(z.namelist()):
        if re.fullmatch(r"word/header\d*\.xml", name):
            targets.append(name)
    seen: set[str] = set()
    for target in targets:
        if target in seen:
            continue
        seen.add(target)
        root = read_zip_xml(z, target)
        if root is not None:
            text = _header_plain_text(root)
            if text:
                return text
    return ""


def extract_page_setup(z: zipfile.ZipFile, document_root: etree._Element | None) -> etree._Element:
    sect = None
    if document_root is not None:
        sect = document_root.find(w("body") + "/" + w("sectPr"))
    if sect is None:
        sect = w_el("sectPr")
        pg_sz = w_el("pgSz", w="11906", h="16838")
        pg_mar = w_el("pgMar", top="1440", right="1800", bottom="1440", left="1800", header="851", footer="992", gutter="0")
        sect.append(pg_sz)
        sect.append(pg_mar)
    result = deepcopy(sect)
    for child in list(result):
        if local_name(child) in {"headerReference", "footerReference", "pgNumType", "titlePg", "type"}:
            result.remove(child)
    return result


def analyze_template(template_path: str | Path) -> TemplateProfile:
    template_path = Path(template_path)
    with zipfile.ZipFile(template_path) as z:
        styles_root = read_zip_xml(z, "word/styles.xml")
        if styles_root is None:
            raise ValueError("模板缺少 word/styles.xml，无法读取样式")
        numbering_root = read_zip_xml(z, "word/numbering.xml")
        document_root = read_zip_xml(z, "word/document.xml")
        records = index_styles(styles_root)
        by_name: dict[str, list[str]] = {}
        for record in records.values():
            by_name.setdefault(_norm_name(record["name"]), []).append(record["id"])

        profile = TemplateProfile(
            path=str(template_path),
            header_text=extract_header_text(z, document_root),
            page_setup_xml=etree.tostring(
                extract_page_setup(z, document_root), encoding="unicode"
            ),
        )

        used: set[str] = set()
        for role, aliases in ROLE_ALIASES.items():
            found: str | None = None
            for alias in aliases:
                ids = by_name.get(_norm_name(alias))
                if ids:
                    found = ids[0]
                    break
            if found is None:
                # Fall back to the conventional English style id.
                conventional = {
                    "normal": "Normal",
                    "h1": "Heading1",
                    "h2": "Heading2",
                    "h3": "Heading3",
                    "h4": "Heading4",
                    "caption": "Caption",
                    "toc_title": "TOC",
                    "toc1": "TOC1",
                    "toc2": "TOC2",
                    "toc3": "TOC3",
                    "reference": "Bibliography",
                }.get(role)
                if conventional in records:
                    found = conventional
            if found is not None:
                profile.style_ids[role] = found
                profile.style_names[role] = records[found]["name"]
                used.add(found)

        if "normal" not in profile.style_ids:
            for record in records.values():
                if record["default"]:
                    profile.style_ids["normal"] = record["id"]
                    profile.style_names["normal"] = record["name"]
                    break
        if "normal" not in profile.style_ids and records:
            first = next(iter(records))
            profile.style_ids["normal"] = first
            profile.style_names["normal"] = records[first]["name"]

        for role in ("h1", "h2", "h3", "h4"):
            style_id = profile.style_ids.get(role)
            if style_id:
                profile.heading_numbering_visible[role] = _visible_heading_numbering(
                    style_id, styles_root, numbering_root
                )
            else:
                profile.heading_numbering_visible[role] = False

        return profile


def _new_style(
    style_id: str,
    name: str,
    based_on: str,
    *,
    ppr_children: Iterable[etree._Element] = (),
    rpr_children: Iterable[etree._Element] = (),
) -> etree._Element:
    style = w_el("style", type="paragraph", styleId=style_id)
    style.append(w_el("name", val=name))
    if based_on:
        style.append(w_el("basedOn", val=based_on))
    style.append(w_el("next", val=based_on or style_id))
    style.append(w_el("qFormat"))
    ppr = etree.SubElement(style, w("pPr"))
    for child in ppr_children:
        ppr.append(child)
    if rpr_children:
        rpr = etree.SubElement(style, w("rPr"))
        for child in rpr_children:
            rpr.append(child)
    return style


def _fallback_toc_style(style_id: str, name: str, normal_id: str, level: int) -> etree._Element:
    ppr = w_el("pPr")
    tabs = etree.SubElement(ppr, w("tabs"))
    tabs.append(w_el("tab", val="right", leader="dot", pos="8300"))
    if level > 0:
        ppr.append(w_el("ind", left=str(level * 420)))
    ppr.append(w_el("spacing", before="0", after="0", line="360", lineRule="auto"))
    return _new_style(style_id, name, normal_id, ppr_children=[ppr])


def _fallback_heading_style(style_id: str, name: str, normal_id: str, level: int) -> etree._Element:
    ppr = w_el("pPr")
    ppr.append(w_el("keepNext"))
    ppr.append(w_el("keepLines"))
    ppr.append(w_el("outlineLvl", val=str(level - 1)))
    ppr.append(w_el("spacing", before="240", after="240", line="240", lineRule="auto"))
    if level == 1:
        ppr.append(w_el("jc", val="center"))
    rpr = w_el("rPr")
    rpr.append(w_el("rFonts", ascii="Times New Roman", hAnsi="Times New Roman", eastAsia="黑体"))
    rpr.append(w_el("b"))
    rpr.append(w_el("sz", val={1: "36", 2: "30", 3: "28", 4: "24"}[level]))
    rpr.append(w_el("szCs", val={1: "36", 2: "30", 3: "28", 4: "24"}[level]))
    return _new_style(style_id, name, normal_id, ppr_children=[ppr], rpr_children=[rpr])


def _fallback_caption_style(style_id: str, name: str, normal_id: str) -> etree._Element:
    ppr = w_el("pPr")
    ppr.append(w_el("jc", val="center"))
    ppr.append(w_el("spacing", before="60", after="60", line="240", lineRule="auto"))
    ppr.append(w_el("ind", firstLine="0", firstLineChars="0"))
    rpr = w_el("rPr")
    rpr.append(w_el("rFonts", ascii="Times New Roman", hAnsi="Times New Roman", eastAsia="宋体"))
    rpr.append(w_el("sz", val="21"))
    rpr.append(w_el("szCs", val="21"))
    return _new_style(style_id, name, normal_id, ppr_children=[ppr], rpr_children=[rpr])


def ensure_role_styles(
    profile: TemplateProfile,
    template_styles_root: etree._Element,
    draft_styles_root: etree._Element,
) -> TemplateProfile:
    """Fill roles a template lacks, using conservative built-in fallbacks."""
    template_records = index_styles(template_styles_root)
    draft_records = index_styles(draft_styles_root)
    normal_id = profile.style_ids.get("normal") or "Normal"
    if normal_id not in template_records:
        normal_id = next(iter(template_records), "Normal")
        profile.style_ids["normal"] = normal_id

    # Prefer a heading/caption style already present in the draft when the
    # template does not define one, but strip numbering that belongs to the
    # draft's numbering part.
    def import_draft_style(role: str, fallback_id: str, name: str) -> str:
        for candidate in (
            profile.style_ids.get(role),
            {"h1": "Heading1", "h2": "Heading2", "h3": "Heading3", "h4": "Heading4"}.get(role, ""),
        ):
            if candidate and candidate in draft_records and candidate not in template_records:
                node = deepcopy(draft_records[candidate]["element"])
                numpr = node.find(w("pPr") + "/" + w("numPr"))
                if numpr is not None:
                    numpr.getparent().remove(numpr)
                node.set(w("styleId"), fallback_id)
                template_styles_root.append(node)
                return fallback_id
        return fallback_id

    for role, level in (("h1", 1), ("h2", 2), ("h3", 3), ("h4", 4)):
        if role in profile.style_ids and profile.style_ids[role] in template_records:
            continue
        fallback_id = f"TLHeading{level}"
        import_draft_style(role, fallback_id, f"heading {level}")
        if fallback_id not in {r["id"] for r in index_styles(template_styles_root).values()}:
            template_styles_root.append(
                _fallback_heading_style(fallback_id, f"heading {level}", normal_id, level)
            )
        profile.style_ids[role] = fallback_id
        profile.style_names[role] = f"heading {level}"
        profile.heading_numbering_visible[role] = False

    if "caption" not in profile.style_ids or profile.style_ids["caption"] not in template_records:
        fallback_id = "TLCaption"
        import_draft_style("caption", fallback_id, "caption")
        if fallback_id not in {r["id"] for r in index_styles(template_styles_root).values()}:
            template_styles_root.append(_fallback_caption_style(fallback_id, "caption", normal_id))
        profile.style_ids["caption"] = fallback_id
        profile.style_names["caption"] = "caption"

    for level in (1, 2, 3):
        role = f"toc{level}"
        if role in profile.style_ids and profile.style_ids[role] in template_records:
            continue
        fallback_id = f"TLTOC{level}"
        import_draft_style(role, fallback_id, f"toc {level}")
        if fallback_id not in {r["id"] for r in index_styles(template_styles_root).values()}:
            template_styles_root.append(
                _fallback_toc_style(fallback_id, f"toc {level}", normal_id, level - 1)
            )
        profile.style_ids[role] = fallback_id
        profile.style_names[role] = f"toc {level}"

    if "toc_title" not in profile.style_ids or profile.style_ids["toc_title"] not in template_records:
        profile.style_ids["toc_title"] = profile.style_ids["h1"]
        profile.style_names["toc_title"] = profile.style_names.get("h1", "heading 1")
    if "reference" not in profile.style_ids or profile.style_ids["reference"] not in template_records:
        profile.style_ids["reference"] = normal_id
        profile.style_names["reference"] = profile.style_names.get("normal", "Normal")
    return profile


def collect_style_closure(
    records: dict[str, dict], root_ids: Iterable[str]
) -> list[str]:
    needed: list[str] = []
    seen: set[str] = set()
    queue = [style_id for style_id in root_ids if style_id]
    while queue:
        style_id = queue.pop(0)
        if style_id in seen or style_id not in records:
            continue
        seen.add(style_id)
        needed.append(style_id)
        record = records[style_id]
        for ref in (record["basedOn"], record["link"]):
            if ref and ref not in seen:
                queue.append(ref)
    return needed


def merge_styles(
    draft_styles_root: etree._Element,
    template_styles_root: etree._Element,
    profile: TemplateProfile,
) -> TemplateProfile:
    template_records = index_styles(template_styles_root)
    draft_records = index_styles(draft_styles_root)
    needed = collect_style_closure(template_records, profile.style_ids.values())

    # Replace document defaults so theme fonts and default paragraph spacing
    # come from the template.
    tpl_defaults = template_styles_root.find(w("docDefaults"))
    draft_defaults = draft_styles_root.find(w("docDefaults"))
    if tpl_defaults is not None:
        new_defaults = deepcopy(tpl_defaults)
        if draft_defaults is not None:
            draft_styles_root.replace(draft_defaults, new_defaults)
        else:
            draft_styles_root.insert(0, new_defaults)

    for style_id in needed:
        if style_id not in draft_records:
            draft_styles_root.append(deepcopy(template_records[style_id]["element"]))
        else:
            draft_styles_root.replace(
                draft_records[style_id]["element"],
                deepcopy(template_records[style_id]["element"]),
            )
    return profile


def load_styles_part(path: str | Path) -> etree._Element:
    with zipfile.ZipFile(path) as z:
        root = read_zip_xml(z, "word/styles.xml")
    if root is None:
        raise ValueError(f"{path} 缺少 styles.xml")
    return root
