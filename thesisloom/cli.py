"""Command-line interface for ThesisLoom."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .formatter import format_thesis, inspect_document
from .model import FormatOptions
from .references import format_reference_text
from .sample import create_builtin_template, create_sample_draft
from .styles import analyze_template
from .verify import verify_docx


def _json_dump(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def _parse_roles(values: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values or []:
        for pair in value.split(","):
            if not pair.strip():
                continue
            if "=" not in pair:
                raise ValueError(f"--roles 格式应为 P001=h2，收到：{pair}")
            key, role = pair.split("=", 1)
            key, role = key.strip(), role.strip()
            valid = {"h1", "h2", "h3", "h4", "body", "caption", "cover",
                     "front_heading", "references_heading", "back_heading", "appendix_heading"}
            if role not in valid:
                raise ValueError(f"不支持的角色：{role}（可选：{', '.join(sorted(valid))}）")
            result[key] = role
    return result


def _format_options(args: argparse.Namespace) -> FormatOptions:
    modules = None
    if getattr(args, "modules", None):
        modules = {part.strip() for part in args.modules.split(",") if part.strip()}
    return FormatOptions(
        edition=args.edition,
        caption_numbering=args.caption_numbering,
        caption_separator=args.caption_separator,
        chapter_start=args.chapter_start,
        header=args.header,
        chapter_header_on=args.chapter_header_on,
        header_text=args.header_text,
        toc=not args.no_toc,
        toc_levels=args.toc_levels,
        modules=modules or FormatOptions().modules,
        citations=args.citations,
        roles=_parse_roles(getattr(args, "roles", None)),
        access_date=args.access_date,
        output=args.out,
        word_fields=args.word_fields,
    )


def _add_format_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--edition", choices=["2015", "2025"], default="2025", help="GB/T 7714 版本")
    parser.add_argument("--caption-numbering", choices=["chapter", "continuous"], default="chapter")
    parser.add_argument("--caption-separator", choices=["-", "."], default="-")
    parser.add_argument("--chapter-start", choices=["nextPage", "oddPage"], default="nextPage")
    parser.add_argument("--header", choices=["chapter", "template"], default="chapter")
    parser.add_argument("--chapter-header-on", choices=["odd", "even"], default="odd")
    parser.add_argument("--header-text", default=None, help="覆盖模板页眉文字")
    parser.add_argument("--no-toc", action="store_true", help="不生成目录（会移除旧目录）")
    parser.add_argument("--toc-levels", type=int, choices=[1, 2, 3], default=3)
    parser.add_argument("--modules", default=None, help="只排指定部分：headings,body,captions,references")
    parser.add_argument("--citations", choices=["keep", "superscript"], default="keep")
    parser.add_argument("--roles", action="append", default=None, help="覆盖段落角色，如 P039=h2")
    parser.add_argument("--access-date", default=None, help="网络文献引用日期 YYYY-MM-DD")
    parser.add_argument("--word-fields", action="store_true", help="用本机 Word 刷新域与目录页码（Windows）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="thesisloom",
        description="开源免费的本地论文排版工具：把论文稿套入学校 Word 模板",
    )
    parser.add_argument("--version", action="version", version=f"thesisloom {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="识别模板样式与论文稿结构，不生成文件")
    p_inspect.add_argument("--draft", required=True, help="论文稿 .docx")
    p_inspect.add_argument("--template", default=None, help="学校模板 .docx（可选）")
    p_inspect.add_argument("--roles", action="append", default=None)
    p_inspect.add_argument("--toc-levels", type=int, choices=[1, 2, 3], default=3)
    p_inspect.add_argument("--json", action="store_true")

    p_format = sub.add_parser("format", help="按模板排版并生成新的 .docx")
    p_format.add_argument("--draft", required=True)
    p_format.add_argument("--template", default=None, help="学校模板 .docx；省略时使用内置通用模板")
    p_format.add_argument("--out", default=None, help="输出文件；默认写在论文稿旁边的 <论文稿>-排版.docx")
    _add_format_options(p_format)
    p_format.add_argument("--json", action="store_true")

    p_tpl = sub.add_parser("template", help="查看学校模板里的样式映射与页眉")
    p_tpl.add_argument("--template", required=True)
    p_tpl.add_argument("--json", action="store_true")

    p_refs = sub.add_parser("refs", help="把参考文献列表统一为 GB/T 7714")
    p_refs.add_argument("--file", required=True, help="文本文件路径，- 表示标准输入")
    p_refs.add_argument("--edition", choices=["2015", "2025"], default="2025")
    p_refs.add_argument("--access-date", default=None)
    p_refs.add_argument("--out", default=None, help="将整理结果写入文件")
    p_refs.add_argument("--json", action="store_true")

    p_verify = sub.add_parser("verify", help="回读校验一个 .docx 文件")
    p_verify.add_argument("--file", required=True)
    p_verify.add_argument("--json", action="store_true")

    p_sample = sub.add_parser("sample", help="生成内置通用模板与示例论文稿")
    p_sample.add_argument("--dir", default="examples")
    p_sample.add_argument("--json", action="store_true")

    p_serve = sub.add_parser("serve", help="启动本机浏览器界面")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--open", action="store_true", help="自动打开浏览器")

    p_mcp = sub.add_parser("mcp", help="以 stdio 方式运行 MCP 服务")
    return parser


def _cmd_inspect(args) -> int:
    data = inspect_document(
        args.draft,
        args.template,
        toc_levels=args.toc_levels,
        overrides=_parse_roles(args.roles),
    )
    if args.json:
        _json_dump(data)
    else:
        print(f"论文稿：{data['draft_path']}")
        print(f"模板样式：{data['template']['style_names']}")
        print("结构统计：" + "，".join(f"{k}={v}" for k, v in data["summary"].items()))
        for warning in data["warnings"]:
            print(f"  [提醒] {warning['code']}: {warning['message']}")
        for plan in data["paragraphs"]:
            if plan["role"] not in {"body", "cover", "empty"}:
                print(f"  {plan['id']} {plan['role']} {plan['text'][:70]}")
    return 0


def _cmd_format(args) -> int:
    report = format_thesis(
        args.template,
        args.draft,
        args.out,
        _format_options(args),
        include_structure=False,
    )
    if args.json:
        _json_dump(report.to_dict())
    else:
        print(report.message)
        if report.output_path:
            print(f"输出文件：{report.output_path}")
        print("统计：" + "，".join(f"{k}={v}" for k, v in report.summary.items()))
        for warning in report.warnings:
            print(f"  [需人工确认/{warning['code']}] {warning['message']}")
        failed = [c for c in report.verification["checks"] if not c["passed"]]
        if failed:
            for check in failed:
                print(f"  [校验失败/{check['name']}] {check['detail']}")
    return 0 if report.success else 2


def _cmd_template(args) -> int:
    profile = analyze_template(args.template)
    if args.json:
        _json_dump(profile.to_dict())
    else:
        print(f"模板：{profile.path}")
        for role, style_id in profile.style_ids.items():
            name = profile.style_names.get(role, "")
            number = profile.heading_numbering_visible.get(role)
            extra = f" | 自动编号={'显示' if number else '隐藏'}" if number is not None else ""
            print(f"  {role:14} -> {style_id} ({name}){extra}")
        print(f"  页眉文字：{profile.header_text or '（未识别）'}")
    return 0


def _cmd_refs(args) -> int:
    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    result = format_reference_text(text, edition=args.edition, access_date=args.access_date)
    lines = result.lines()
    output = "\n".join(lines)
    if args.out:
        Path(args.out).write_text(output + "\n", encoding="utf-8")
    if args.json:
        _json_dump(result.to_dict())
    else:
        print(output)
        print(
            f"# 共 {result.formatted_count + result.unchanged_count} 条，"
            f"已按 GB/T 7714—{args.edition} 规范化 {result.formatted_count} 条，"
            f"保留原文 {result.unchanged_count} 条。",
            file=sys.stderr,
        )
    return 0


def _cmd_verify(args) -> int:
    result = verify_docx(args.file)
    if args.json:
        _json_dump(result.to_dict())
    else:
        print("回读校验：" + ("通过" if result.passed else "失败"))
        for check in result.checks:
            print(f"  [{'OK' if check.passed else 'FAIL'}] {check.name}: {check.detail}")
    return 0 if result.passed else 2


def _cmd_sample(args) -> int:
    directory = Path(args.dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    template = create_builtin_template(directory / "template-generic.docx")
    draft = create_sample_draft(directory / "sample-thesis.docx")
    data = {"template": str(template), "draft": str(draft)}
    if args.json:
        _json_dump(data)
    else:
        print(f"内置模板：{template}")
        print(f"示例论文稿：{draft}")
    return 0


def _cmd_serve(args) -> int:
    from .web import serve

    serve(host=args.host, port=args.port, open_browser=args.open)
    return 0


def _cmd_mcp(args) -> int:
    from .mcp import serve_stdio

    return serve_stdio()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    commands = {
        "inspect": _cmd_inspect,
        "format": _cmd_format,
        "template": _cmd_template,
        "refs": _cmd_refs,
        "verify": _cmd_verify,
        "sample": _cmd_sample,
        "serve": _cmd_serve,
        "mcp": _cmd_mcp,
    }
    try:
        return commands[args.command](args)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
