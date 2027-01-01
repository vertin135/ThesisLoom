"""GB/T 7714 reference formatting for common thesis bibliography entries.

The formatter is intentionally conservative: an entry is rebuilt only when
its type marker and bibliographic parts can be parsed with confidence.  A
content guard then requires every number in the original entry to survive in
the result; otherwise the original text is kept and the entry is reported.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from typing import Iterable


_LABEL_RE = re.compile(r"^\s*[\[［]\s*(\d+)\s*[\]］]\s*")
_TYPE_RE = re.compile(r"\[(?P<type>[A-Z]{1,2}(?:/[A-Z]{1,2})?)\]")
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s，。；;]+", re.I)
_DOI_RE = re.compile(r"(?:doi:\s*)?(10\.\d{4,}/\S+)", re.I)
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_ORG_WORDS = (
    "大学",
    "学院",
    "委员会",
    "研究所",
    "研究院",
    "公司",
    "协会",
    "学会",
    "出版社",
    "中心",
    "集团",
    "政府",
    "部",
    "局",
    "University",
    "Institute",
    "Committee",
    "Association",
    "Organization",
    "Organisation",
    "Press",
    "Ministry",
    "Agency",
    "Department",
    "Corporation",
    "Company",
)
_EDITION_RE = re.compile(
    r"^(?P<edition>(?:第\s*[0-9一二三四五六七八九十]+\s*版|[0-9]+(?:st|nd|rd|th)\s+ed\.?|修订版|增订版)[.．]?\s*)",
    re.I,
)


@dataclass
class ReferenceItem:
    index: int
    label: str
    original: str
    formatted: str
    status: str  # formatted | unchanged
    reason: str = ""
    type: str = ""

    @property
    def line(self) -> str:
        return f"[{self.label}] {self.formatted}"


@dataclass
class ReferenceResult:
    items: list[ReferenceItem] = field(default_factory=list)

    @property
    def formatted_count(self) -> int:
        return sum(1 for item in self.items if item.status == "formatted")

    @property
    def unchanged_count(self) -> int:
        return sum(1 for item in self.items if item.status != "formatted")

    def lines(self) -> list[str]:
        return [item.line for item in self.items]

    def to_dict(self) -> dict:
        return {
            "count": len(self.items),
            "formatted": self.formatted_count,
            "unchanged": self.unchanged_count,
            "items": [
                {
                    "index": item.index,
                    "label": item.label,
                    "status": item.status,
                    "reason": item.reason,
                    "type": item.type,
                    "original": item.original,
                    "formatted": item.formatted,
                }
                for item in self.items
            ],
        }


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.\-]\d+)*", text or "")


def _strip_url_doi(text: str, *, keep_dates: bool = False) -> tuple[str, str, str]:
    url = ""
    doi = ""
    rest = text
    match = _DOI_RE.search(rest)
    if match:
        doi = match.group(1).rstrip(".,;。；")
        rest = (rest[: match.start()] + " " + rest[match.end() :]).strip()
    match = _URL_RE.search(rest)
    if match:
        url = match.group(0).rstrip(".,;。；")
        rest = (rest[: match.start()] + " " + rest[match.end() :]).strip()
    if not keep_dates:
        rest = re.sub(r"[\[［(（]\s*(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*[\]］)）]", " ", rest)
    rest = re.sub(r"\s+", " ", rest).strip(" .．")
    return rest, url, doi


def _looks_like_authors(prefix: str) -> bool:
    prefix = prefix.strip().strip(",，;；")
    if not prefix:
        return False
    if re.search(r"et\s+al\.?$|等$", prefix, re.I):
        return True
    tokens = [t.strip() for t in re.split(r"[,，;；、]", prefix) if t.strip()]
    if not tokens:
        return False
    for token in tokens:
        token = token.strip("& ")
        if not token:
            continue
        if _CJK_RE.search(token):
            compact = re.sub(r"\s+", "", token)
            if len(compact) <= 6 or any(word in token for word in _ORG_WORDS):
                continue
            return False
        if any(word in token for word in _ORG_WORDS):
            continue
        # Surname + initials, initials + surname, or a single surname.
        if re.fullmatch(r"[A-Z][A-Za-z'’\-]+(?:\s+[A-Z]\.?){1,5}", token):
            continue
        if re.fullmatch(r"(?:[A-Z]\.\s*)+[A-Z][A-Za-z'’\-]+", token):
            continue
        if re.fullmatch(r"[A-Z][A-Za-z'’\-]+", token):
            continue
        if re.fullmatch(r"[A-Z]{2,}(?:\s+[A-Z]{2,})*", token):
            continue
        return False
    return True


def split_authors_title(before: str) -> tuple[str, str]:
    before = before.strip().strip(" .．")
    if not before:
        return "", ""
    # Common "et al." / "等" ending.
    match = re.match(r"^(?P<authors>.+?(?:et\s+al\.?|等))[.．]?\s*(?P<title>.+)$", before, re.I)
    if match:
        return match.group("authors").strip(), match.group("title").strip()
    candidates = [m.start() for m in re.finditer(r"[.．]\s+", before)]
    # Also consider a full stop directly before Chinese text (no space).
    candidates += [m.start() for m in re.finditer(r"[.．](?=[\u3400-\u9fff])", before)]
    for pos in sorted(set(candidates), reverse=True):
        prefix = before[:pos].strip()
        title = before[pos + 1 :].strip()
        if not title or title[:1] in ",，;；.．":
            continue
        if _looks_like_authors(prefix):
            return prefix, title
    return "", before


def _strip_et_al(raw: str) -> tuple[str, bool]:
    match = re.search(r"(?:,?\s*et\s+al\.?|,?\s*等)\s*$", raw, re.I)
    if match:
        return raw[: match.start()].strip(" ,，;；"), True
    return raw, False


def _split_author_tokens(raw: str) -> list[str]:
    raw = re.sub(r"\s+and\s+", ", ", raw, flags=re.I)
    raw = raw.replace("&", ",")
    tokens = [t.strip(" ,，;；、") for t in re.split(r"[,，;；、]", raw) if t.strip(" ,，;；、")]
    merged: list[str] = []
    for token in tokens:
        if re.fullmatch(r"(?:[A-Z]\.?\s*)+", token) and merged:
            merged[-1] = merged[-1] + " " + token
        else:
            merged.append(token)
    return merged


def _is_organisation(name: str) -> bool:
    if any(word in name for word in _ORG_WORDS):
        return True
    if name.isupper() and len(name) > 6 and " " in name:
        return True
    return False


def _title_case_surname(name: str) -> str:
    if not name.isupper():
        return name
    return " ".join(part[:1].upper() + part[1:].lower() for part in name.split(" "))


def _parse_western_author(name: str) -> tuple[str, str] | None:
    name = name.strip().strip(",")
    if not name or _is_organisation(name):
        return None
    match = re.fullmatch(
        r"(?P<surname>[A-Z][A-Za-z'’\-]+(?:\s+[A-Z][A-Za-z'’\-]+)*)\s+(?P<given>(?:[A-Z]\.?\s*)+)",
        name,
    )
    if match:
        return match.group("surname"), match.group("given")
    match = re.fullmatch(
        r"(?P<given>(?:[A-Z]\.\s*)+)(?P<surname>[A-Z][A-Za-z'’\-]+)",
        name,
    )
    if match:
        return match.group("surname"), match.group("given")
    match = re.fullmatch(
        r"(?P<given>[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+(?P<surname>[A-Z][A-Za-z'’\-]+)",
        name,
    )
    if match:
        return match.group("surname"), match.group("given")
    match = re.fullmatch(r"(?P<surname>[A-Z][A-Za-z'’\-]+)", name)
    if match:
        return match.group("surname"), ""
    return None


def _initials(given: str) -> str:
    words = re.findall(r"[A-Za-z]+", given)
    return " ".join(word[0].upper() for word in words)


def _format_author(name: str, edition: str) -> str:
    if _CJK_RE.search(name):
        return re.sub(r"\s+", "", name)
    if _is_organisation(name):
        return name
    parsed = _parse_western_author(name)
    if parsed is None:
        return name
    surname, given = parsed
    if edition == "2015":
        surname = surname.upper()
        initials = _initials(given)
        return f"{surname} {initials}".strip()
    surname = _title_case_surname(surname)
    if not given:
        return surname
    # 2025 keeps full given names when the source supplies them; initials are
    # retained as initials.
    words = re.findall(r"[A-Za-z]+\.?", given)
    if all(re.fullmatch(r"[A-Za-z]\.?", word) for word in words):
        given_out = _initials(given)
    else:
        given_out = " ".join(word.rstrip(".") for word in words)
    return f"{surname} {given_out}".strip()


def format_author_list(raw: str, edition: str) -> str:
    raw = (raw or "").strip().strip(",，;；")
    if not raw:
        return ""
    body, _had_et_al = _strip_et_al(raw)
    tokens = _split_author_tokens(body)
    if not tokens:
        return ""
    formatted = [_format_author(token, edition) for token in tokens]
    chinese = any(_CJK_RE.search(token) for token in tokens)
    if len(formatted) > 3:
        formatted = formatted[:3]
        suffix = "等" if chinese else "et al."
    else:
        suffix = ""
    joined = ", ".join(formatted)
    return f"{joined}, {suffix}" if suffix else joined


def _join_title(type_code: str, title: str, *, online: bool = False) -> str:
    code = type_code.upper()
    if online and "/" not in code:
        code = code + "/OL"
    return f"{title}[{code}]"


def _online_suffix(url: str, doi: str, access_date: str, *, suppress_date: bool = False) -> str:
    parts: list[str] = []
    if url:
        parts.append(url)
    if doi:
        parts.append(f"DOI: {doi}")
    if not parts:
        return ""
    prefix = "" if suppress_date else f"[{access_date}]. "
    return prefix + ". ".join(parts) + "."


def _dedupe_url_doi(url: str, doi: str) -> tuple[str, str]:
    if url and doi:
        compact = doi.lower().replace(" ", "")
        if compact in url.lower().replace(" ", ""):
            return url, ""
        if url.lower().startswith("https://doi.org/"):
            return "", doi
    return url, doi


def _parse_journal(after: str) -> dict | None:
    tail, url, doi = _strip_url_doi(after)
    tail = re.sub(r"^[.．]\s*", "", tail)
    match = re.match(
        r"^(?P<container>.+?)[,，]\s*(?P<year>(?:19|20)\d{2})[a-z]?"
        r"(?:\s*[,，]\s*(?P<volume>[^,，:：()（）]+?))?"
        r"(?:\s*[（(]\s*(?P<issue>[^)）]+?)\s*[)）])?"
        r"(?:\s*[:：]\s*(?P<pages>[^,，.。]+?))?\s*[.。]?\s*$",
        tail,
    )
    if not match:
        return None
    data = match.groupdict()
    if not data["container"] or not data["year"]:
        return None
    data["url"], data["doi"] = _dedupe_url_doi(url, doi)
    return data


def _parse_book_tail(after: str) -> dict | None:
    tail, url, doi = _strip_url_doi(after)
    tail = re.sub(r"^[.．]\s*", "", tail)
    edition = ""
    match = _EDITION_RE.match(tail)
    if match:
        edition = match.group("edition").strip().rstrip(".．")
        tail = tail[match.end() :].strip()
    match = re.match(
        r"^(?:(?P<place>[^:：.。]+?)\s*[:：]\s*)?"
        r"(?P<publisher>[^,，]+?)\s*[,，]\s*(?P<year>(?:19|20)\d{2})"
        r"(?:\s*[:：]\s*(?P<pages>.+?)|[.．](?P<pages2>\d[\d\-–—]+))?\s*[.。]?\s*$",
        tail,
    )
    if not match:
        return None
    data = match.groupdict()
    data["pages"] = data.get("pages") or data.get("pages2") or ""
    data["edition"] = edition
    data["url"], data["doi"] = _dedupe_url_doi(url, doi)
    if not data["publisher"]:
        return None
    return data


def _publication_tail(data: dict) -> str:
    publisher = data["publisher"].strip()
    place = (data.get("place") or "").strip()
    year = data["year"]
    if place:
        base = f"{place}: {publisher}, {year}"
    else:
        base = f"{publisher}, {year}"
    pages = (data.get("pages") or "").strip(" .．")
    if pages:
        base += f": {pages}"
    edition = (data.get("edition") or "").strip(" .．")
    if edition:
        base = f"{edition}. {base}"
    return base


def _format_journal(
    authors: str,
    title: str,
    type_code: str,
    after: str,
    edition: str,
    access_date: str,
) -> str | None:
    data = _parse_journal(after)
    if data is None:
        return None
    online = bool(data["url"] or data["doi"] or "/OL" in type_code.upper())
    prefix = f"{authors}. " if authors else ""
    volume = (data.get("volume") or "").strip()
    issue = (data.get("issue") or "").strip()
    pages = (data.get("pages") or "").strip(" .．")
    locator = f"{data['container']}, {data['year']}"
    if volume:
        locator += f", {volume}"
    if issue:
        locator += f"({issue})"
    if pages:
        locator += f": {pages}"
    result = f"{prefix}{_join_title(type_code, title, online=online)}. {locator}."
    if online:
        suffix = _online_suffix(data["url"], data["doi"], access_date)
        if suffix:
            result += " " + suffix
    return result


def _format_book_like(
    authors: str,
    title: str,
    type_code: str,
    after: str,
    access_date: str,
) -> str | None:
    tail = after
    container = ""
    if tail.lstrip().startswith("//"):
        body = tail.lstrip()[2:]
        match = re.match(r"^(?P<container>.+?)[.．]\s*(?P<rest>.+)$", body)
        if match:
            container = match.group("container").strip()
            tail = match.group("rest").strip()
        else:
            return None
    data = _parse_book_tail(tail)
    if data is None:
        return None
    prefix = f"{authors}. " if authors else ""
    code = type_code.upper()
    if container:
        result = f"{prefix}{_join_title(code, title)}//{container}. {_publication_tail(data)}."
    else:
        result = f"{prefix}{_join_title(code, title)}. {_publication_tail(data)}."
    if data["url"] or data["doi"]:
        result += " " + _online_suffix(data["url"], data["doi"], access_date)
    return result


def _format_newspaper(authors: str, title: str, type_code: str, after: str) -> str | None:
    tail, _url, _doi = _strip_url_doi(after)
    tail = re.sub(r"^[.．]\s*", "", tail)
    match = re.match(
        r"^(?P<container>.+?)[,，]\s*(?P<date>(?:19|20)\d{2}[-/年]\d{1,2}[-/月]\d{1,2}日?)"
        r"(?:\s*[（(](?P<edition>[^)）]+)[)）])?\s*[.。]?\s*$",
        tail,
    )
    if not match:
        return None
    data = match.groupdict()
    prefix = f"{authors}. " if authors else ""
    loc = f"{data['container']}, {data['date']}"
    if data.get("edition"):
        loc += f"({data['edition']})"
    return f"{prefix}{_join_title(type_code, title)}. {loc}."


def _format_patent(authors: str, title: str, type_code: str, after: str) -> str | None:
    tail = re.sub(r"^[.．]\s*", "", after).strip()
    if not tail:
        return None
    tail = tail.rstrip(" .。") + "."
    prefix = f"{authors}. " if authors else ""
    return f"{prefix}{_join_title(type_code, title)}. {tail}"


def _format_online(
    authors: str,
    title: str,
    type_code: str,
    after: str,
    access_date: str,
) -> str | None:
    tail, url, doi = _strip_url_doi(after, keep_dates=True)
    tail = re.sub(r"^[.．]\s*", "", tail)
    # EB/OL entries frequently consist only of a URL and dates.
    prefix = f"{authors}. " if authors else ""
    code = type_code.upper()
    if "/" not in code:
        code += "/OL"
    pub_date = re.search(r"[（(]\s*(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*[）)]", tail)
    cited_date = re.search(r"[\[［]\s*(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*[\]］]", tail)
    date_bits: list[str] = []
    if pub_date:
        date_bits.append(pub_date.group(0).strip("()（）"))
    cited = (cited_date.group(0) if cited_date else f"[{access_date}]").strip("[]［］")
    date_text = f"{date_bits[0]}[{cited}]" if pub_date else f"[{cited}]"
    if url or doi:
        result = f"{prefix}{title}[{code}]."
        result += f" {date_text}."
        suffix = _online_suffix(url, doi, access_date, suppress_date=True)
        if suffix:
            result += " " + suffix
        return result
    return None


def _format_apa(body: str, edition: str, access_date: str) -> tuple[str, str] | None:
    match = re.match(r"^(?P<authors>.+?)\s*\((?P<year>(?:19|20)\d{2})\)\.\s*(?P<rest>.+)$", body)
    if not match:
        return None
    rest = match.group("rest").strip()
    # Title ends at the first full stop followed by a capital/Chinese char.
    parts = re.split(r"(?<=[.．])\s+", rest, maxsplit=1)
    if len(parts) != 2:
        return None
    title = parts[0].strip().rstrip(".．")
    tail = parts[1].strip()
    tail_clean, url, doi = _strip_url_doi(tail)
    url, doi = _dedupe_url_doi(url, doi)
    # Journal, volume(issue), pages.
    journal = re.match(
        r"^(?P<container>[^,，]+?)[,，]\s*(?P<volume>[0-9]+)\s*"
        r"(?:\((?P<issue>[^)]+)\))?\s*[,，]\s*(?P<pages>[A-Za-z]?\d+(?:\s*[-–—]\s*[A-Za-z]?\d+)?)\s*[.。]?$",
        tail_clean,
    )
    if not journal:
        return None
    authors = format_author_list(match.group("authors"), edition)
    prefix = f"{authors}. " if authors else ""
    data = journal.groupdict()
    online = bool(url or doi)
    code = "J/OL" if online else "J"
    loc = f"{data['container']}, {match.group('year')}, {data['volume']}"
    if data.get("issue"):
        loc += f"({data['issue']})"
    if data.get("pages"):
        loc += f": {data['pages']}"
    result = f"{prefix}{title}[{code}]. {loc}."
    if online:
        suffix = _online_suffix(url, doi, access_date)
        if suffix:
            result += " " + suffix
    return result, "J"


def _format_one(body: str, edition: str, access_date: str) -> tuple[str, str, str]:
    """Return (formatted, type_code, reason)."""
    type_match = _TYPE_RE.search(body)
    if type_match is None:
        apa = _format_apa(body, edition, access_date)
        if apa is not None:
            return apa[0], apa[1], ""
        return body, "", "未找到文献类型标识（如 [J]、[M]），保留原文"
    type_code = type_match.group("type").upper()
    before = body[: type_match.start()].strip()
    after = body[type_match.end() :].strip()
    if not before:
        return body, type_code, "缺少作者与题名，保留原文"
    authors_raw, title = split_authors_title(before)
    if not title:
        return body, type_code, "无法拆分作者与题名，保留原文"
    authors = format_author_list(authors_raw, edition)
    base = type_code.split("/")[0]
    formatted: str | None = None
    try:
        if base == "J":
            formatted = _format_journal(authors, title, type_code, after, edition, access_date)
        elif base in {"M", "D", "R", "S", "C", "G", "A"}:
            formatted = _format_book_like(authors, title, type_code, after, access_date)
        elif base == "N":
            formatted = _format_newspaper(authors, title, type_code, after)
        elif base == "P":
            formatted = _format_patent(authors, title, type_code, after)
        elif base in {"EB", "DB", "DS", "PP"} or "/OL" in type_code:
            formatted = _format_online(authors, title, type_code, after, access_date)
        else:
            return body, type_code, f"暂不支持 [{type_code}] 类型，保留原文"
    except Exception:
        formatted = None
    if not formatted:
        return body, type_code, "著录项无法可靠拆分，保留原文"
    # Content guard: no number may disappear.
    original_numbers = _numbers(body)
    formatted_numbers = set(_numbers(formatted))
    missing = [number for number in original_numbers if number not in formatted_numbers]
    if missing:
        return body, type_code, "内容核对未通过（缺少数字：" + "、".join(missing[:5]) + "），保留原文"
    return formatted, type_code, ""


def format_reference_list(
    texts: Iterable[str],
    *,
    edition: str = "2025",
    access_date: str | None = None,
) -> ReferenceResult:
    edition = "2015" if str(edition) == "2015" else "2025"
    access_date = access_date or _dt.date.today().isoformat()
    result = ReferenceResult()
    index = 0
    for raw in texts:
        if raw is None:
            continue
        original = str(raw).strip()
        if not original:
            continue
        index += 1
        label_match = _LABEL_RE.match(original)
        label = label_match.group(1) if label_match else str(index)
        body = original[label_match.end() :].strip() if label_match else original
        formatted, type_code, reason = _format_one(body, edition, access_date)
        status = "unchanged" if reason else "formatted"
        result.items.append(
            ReferenceItem(
                index=index,
                label=label,
                original=original,
                formatted=formatted,
                status=status,
                reason=reason,
                type=type_code,
            )
        )
    return result


def format_reference_text(
    text: str,
    *,
    edition: str = "2025",
    access_date: str | None = None,
) -> ReferenceResult:
    lines = [line for line in text.splitlines() if line.strip()]
    return format_reference_list(lines, edition=edition, access_date=access_date)
