"""Read-back verification of a generated DOCX package."""

from __future__ import annotations

import posixpath
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from lxml import etree

from .ooxml import (
    CT_NS,
    REL_NS,
    R_NS,
    W_NS,
    local_name,
    paragraph_text,
    val,
    w,
)
from .styles import index_styles, read_zip_xml


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "passed": self.passed, "detail": self.detail}


@dataclass
class VerificationResult:
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def add(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append(Check(name=name, passed=passed, detail=detail))

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
        }


def _xml(data: bytes) -> etree._Element | None:
    try:
        return etree.fromstring(data)
    except etree.XMLSyntaxError:
        return None


def _collect_tables(body: etree._Element) -> list[str]:
    tables: list[str] = []
    for tbl in body.findall(w("tbl")):
        text = " | ".join(
            paragraph_text(p).strip()
            for p in tbl.iter(w("p"))
            if paragraph_text(p).strip()
        )
        tables.append(text)
    return tables


def collect_tables(body: etree._Element) -> list[str]:
    """Public helper for the formatter's before/after table check."""
    return _collect_tables(body)


def verify_docx(
    path: str | Path,
    *,
    expected_texts: list[str] | None = None,
    expected_tables: list[str] | None = None,
    require_toc: bool = False,
) -> VerificationResult:
    path = Path(path)
    result = VerificationResult()
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        result.add("zip_open", False, str(exc))
        return result
    with z:
        result.add("zip_open", True, f"{path.stat().st_size} bytes")
        bad = z.testzip()
        result.add("zip_integrity", bad is None, "所有 ZIP 成员均可读取" if bad is None else f"损坏成员：{bad}")
        names = set(z.namelist())

        xml_roots: dict[str, etree._Element] = {}
        bad_xml: list[str] = []
        for name in names:
            if name.endswith((".xml", ".rels")):
                root = _xml(z.read(name))
                if root is None:
                    bad_xml.append(name)
                else:
                    xml_roots[name] = root
        result.add("xml_parse", not bad_xml, "所有 XML 部件均可解析" if not bad_xml else "无法解析：" + "、".join(bad_xml))

        required = [
            "[Content_Types].xml",
            "_rels/.rels",
            "word/document.xml",
            "word/styles.xml",
        ]
        missing = [name for name in required if name not in names]
        result.add("required_parts", not missing, "必需部件齐全" if not missing else "缺少：" + "、".join(missing))

        # Relationships point at existing package parts.
        bad_rels: list[str] = []
        for name, root in xml_roots.items():
            if not name.endswith(".rels"):
                continue
            if name == "_rels/.rels":
                base_dir = ""
            else:
                rel_dir = posixpath.dirname(name)
                if posixpath.basename(rel_dir) != "_rels":
                    continue
                base_dir = posixpath.dirname(rel_dir)
            for rel in root:
                if rel.get("TargetMode") == "External":
                    continue
                target = rel.get("Target", "")
                if target.startswith("/"):
                    resolved = target.lstrip("/")
                else:
                    resolved = posixpath.normpath(posixpath.join(base_dir, target))
                if resolved not in names:
                    bad_rels.append(f"{name} → {target}")
        result.add("relationships", not bad_rels, "关系目标全部存在" if not bad_rels else "缺失目标：" + "；".join(bad_rels[:5]))

        # Content types overrides point at existing parts.
        content_types = xml_roots.get("[Content_Types].xml")
        bad_overrides: list[str] = []
        if content_types is not None:
            for node in content_types:
                if local_name(node) != "Override":
                    continue
                part = node.get("PartName", "").lstrip("/")
                if part not in names:
                    bad_overrides.append(part)
        result.add("content_types", not bad_overrides, "内容类型与部件一致" if not bad_overrides else "缺少部件：" + "、".join(bad_overrides[:5]))

        document = xml_roots.get("word/document.xml")
        styles = xml_roots.get("word/styles.xml")
        if document is None or styles is None:
            return result
        body = document.find(w("body"))
        if body is None:
            result.add("document_body", False, "document.xml 缺少 body")
            return result
        result.add("document_body", True, "document.xml 结构存在")

        style_ids = {
            node.get(w("styleId"), "") for node in styles.findall(w("style"))
        }
        bad_styles: list[str] = []
        for node in document.iter(w("pStyle"), w("rStyle"), w("tblStyle")):
            style_id = node.get(w("val"), "")
            if style_id and style_id not in style_ids:
                bad_styles.append(style_id)
        result.add("style_references", not bad_styles, "所有段落/字符样式均存在" if not bad_styles else "未定义样式：" + "、".join(sorted(set(bad_styles))[:8]))

        numbering = xml_roots.get("word/numbering.xml")
        num_ids: set[int] = set()
        if numbering is not None:
            for node in numbering.findall(w("num")):
                try:
                    num_ids.add(int(node.get(w("numId"), "-1")))
                except ValueError:
                    continue
        bad_nums: list[str] = []
        for root in (document, styles):
            for node in root.iter(w("numId")):
                try:
                    num_id = int(node.get(w("val"), "0"))
                except ValueError:
                    bad_nums.append(node.get(w("val"), "?"))
                    continue
                if num_id != 0 and num_id not in num_ids:
                    bad_nums.append(str(num_id))
        result.add("numbering_references", not bad_nums, "编号引用全部可解析" if not bad_nums else "未定义 numId：" + "、".join(sorted(set(bad_nums))[:8]))

        bookmark_ids: list[str] = []
        bookmark_names: list[str] = []
        for node in document.iter(w("bookmarkStart")):
            bookmark_ids.append(node.get(w("id"), ""))
            bookmark_names.append(node.get(w("name"), ""))
        duplicate_ids = [key for key, count in Counter(bookmark_ids).items() if count > 1]
        duplicate_names = [key for key, count in Counter(bookmark_names).items() if count > 1]
        result.add("bookmarks", not duplicate_ids and not duplicate_names, "书签 ID 与名称唯一" if not duplicate_ids and not duplicate_names else "重复书签：" + "、".join(duplicate_ids + duplicate_names))

        field_problems: list[str] = []
        for name, root in xml_roots.items():
            if not (name == "word/document.xml" or name.startswith("word/header") or name.startswith("word/footer")):
                continue
            begins = ends = 0
            for node in root.iter(w("fldChar")):
                kind = node.get(w("fldCharType"))
                if kind == "begin":
                    begins += 1
                elif kind == "end":
                    ends += 1
            if begins != ends:
                field_problems.append(f"{name}: begin={begins}, end={ends}")
        result.add("field_balance", not field_problems, "域起止成对" if not field_problems else "；".join(field_problems))

        sections = list(body.findall(w("sectPr")))
        for node in body.iter(w("pPr")):
            sect = node.find(w("sectPr"))
            if sect is not None:
                sections.append(sect)
        result.add("sections", len(sections) >= 1, f"共 {len(sections)} 节")

        toc_entries = 0
        for sdt in body.findall(w("sdt")):
            gallery = sdt.find(".//" + w("docPartGallery"))
            if gallery is not None and val(gallery) == "Table of Contents":
                toc_entries += len(sdt.findall(".//" + w("hyperlink")))
        result.add(
            "toc_entries",
            (toc_entries > 0) if require_toc else True,
            f"目录缓存条目 {toc_entries} 条",
        )

        # Content-level checks using python-docx for reliable paragraph text.
        try:
            parsed = Document(str(path))
            actual_texts = [p.text for p in parsed.paragraphs if p.text.strip()]
            actual_tables = _collect_tables(parsed.element.body)
            if expected_texts is not None:
                expected_nonempty = [text for text in expected_texts if text.strip()]
                expected_counter = Counter(expected_nonempty)
                actual_counter = Counter(actual_texts)
                missing_texts = list((expected_counter - actual_counter).elements())
                extra_texts = list((actual_counter - expected_counter).elements())
                passed = not missing_texts and not extra_texts
                detail = "段落文字与预期一致"
                if missing_texts:
                    detail = "缺少/变化段落：" + " | ".join(missing_texts[:3])
                if extra_texts:
                    detail += "；多出段落：" + " | ".join(extra_texts[:3])
                result.add("paragraph_content", passed, detail)
            if expected_tables is not None:
                passed = Counter(actual_tables) == Counter(expected_tables)
                result.add("table_content", passed, "表格文字保持一致" if passed else "表格文字发生变化")
        except Exception as exc:
            result.add("python_docx_reopen", False, str(exc))
        else:
            result.add("python_docx_reopen", True, "python-docx 可重新打开并读取")

    return result
