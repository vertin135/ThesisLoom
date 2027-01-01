"""Local-first browser UI backed by Python's standard library HTTP server."""

from __future__ import annotations

import base64
import json
import mimetypes
import threading
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from . import __version__
from .formatter import format_thesis, inspect_document
from .model import FormatOptions
from .references import format_reference_text
from .sample import create_builtin_template, create_sample_draft
from .styles import analyze_template


STATIC_DIR = Path(__file__).parent / "static"


class _ServerState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.downloads: dict[str, tuple[str, str]] = {}
        self.temp_root = TemporaryDirectory(prefix="thesisloom-web-")

    def save_download(self, path: Path, name: str) -> str:
        token = uuid.uuid4().hex
        with self.lock:
            self.downloads[token] = (str(path), name)
        return token

    def get_download(self, token: str) -> tuple[str, str] | None:
        with self.lock:
            return self.downloads.get(token)


STATE = _ServerState()


def _decode_upload(payload: dict, key: str, dest_dir: Path, suffix: str) -> Path | None:
    if not payload.get(key):
        return None
    try:
        data = base64.b64decode(payload[key], validate=True)
    except (ValueError, base64.binascii.Error):
        raise ValueError(f"{key} 不是有效的 Base64 数据")
    path = dest_dir / f"{key}{suffix}"
    path.write_bytes(data)
    return path


def _options_from_payload(payload: dict) -> FormatOptions:
    opts = payload.get("options") or {}
    modules = opts.get("modules")
    options = FormatOptions(
        edition=str(opts.get("edition", "2025")),
        caption_numbering=str(opts.get("caption_numbering", "chapter")),
        caption_separator=str(opts.get("caption_separator", "-")),
        chapter_start=str(opts.get("chapter_start", "nextPage")),
        header=str(opts.get("header", "chapter")),
        chapter_header_on=str(opts.get("chapter_header_on", "odd")),
        header_text=opts.get("header_text") or None,
        toc=bool(opts.get("toc", True)),
        toc_levels=int(opts.get("toc_levels", 3)),
        cover="draft",
        citations=str(opts.get("citations", "keep")),
        roles=dict(payload.get("roles") or {}),
        access_date=opts.get("access_date") or None,
        word_fields=bool(opts.get("word_fields", False)),
    )
    if isinstance(modules, list) and modules:
        options.modules = {str(item) for item in modules}
    return options


class Handler(BaseHTTPRequestHandler):
    server_version = f"ThesisLoom/{__version__}"

    def log_message(self, format: str, *args) -> None:
        # Keep the terminal clean; only log errors.
        if args and str(args[1]).startswith("5"):
            super().log_message(format, *args)

    def _send_json(self, data, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, name: str, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", f'attachment; filename*=UTF-8\'\'{name}')
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 80 * 1024 * 1024:
            raise ValueError("上传内容超过 80 MB 限制")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求不是有效的 JSON") from exc

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path
        try:
            if route == "/" or route == "/index.html":
                path = STATIC_DIR / "index.html"
                self._send_file(path, "index.html", "text/html; charset=utf-8")
                return
            if route.startswith("/static/"):
                name = route[len("/static/"):]
                if ".." in name or "/" in name or "\\" in name:
                    self._send_json({"ok": False, "message": "非法路径"}, HTTPStatus.BAD_REQUEST)
                    return
                path = STATIC_DIR / name
                if not path.is_file():
                    self._send_json({"ok": False, "message": "文件不存在"}, HTTPStatus.NOT_FOUND)
                    return
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                self._send_file(path, name, mime)
                return
            if route.startswith("/api/download/"):
                token = route[len("/api/download/"):]
                item = STATE.get_download(token)
                if item is None:
                    self._send_json({"ok": False, "message": "下载链接已失效"}, HTTPStatus.NOT_FOUND)
                    return
                path, name = item
                if not Path(path).is_file():
                    self._send_json({"ok": False, "message": "文件已不存在"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_file(Path(path), name, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                return
            if route == "/api/version":
                self._send_json({"ok": True, "version": __version__})
                return
            self._send_json({"ok": False, "message": "未知路径"}, HTTPStatus.NOT_FOUND)
        except (OSError, ValueError) as exc:
            self._send_json({"ok": False, "message": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        route = urlparse(self.path).path
        try:
            payload = self._read_json()
            if route == "/api/inspect":
                with TemporaryDirectory(dir=STATE.temp_root.name) as td:
                    draft = _decode_upload(payload, "draft", Path(td), ".docx")
                    template = _decode_upload(payload, "template", Path(td), ".docx")
                    if draft is None:
                        raise ValueError("请先选择论文稿 .docx")
                    data = inspect_document(
                        draft,
                        template,
                        toc_levels=int(payload.get("toc_levels", 3)),
                        overrides=dict(payload.get("roles") or {}),
                    )
                    self._send_json(data)
                    return
            if route == "/api/template":
                with TemporaryDirectory(dir=STATE.temp_root.name) as td:
                    template = _decode_upload(payload, "template", Path(td), ".docx")
                    if template is None:
                        raise ValueError("请先选择学校模板 .docx")
                    profile = analyze_template(template)
                    self._send_json({"ok": True, "template": profile.to_dict()})
                    return
            if route == "/api/format":
                with TemporaryDirectory(dir=STATE.temp_root.name) as td:
                    draft = _decode_upload(payload, "draft", Path(td), ".docx")
                    template = _decode_upload(payload, "template", Path(td), ".docx")
                    if draft is None:
                        raise ValueError("请先选择论文稿 .docx")
                    options = _options_from_payload(payload)
                    out_dir = Path(STATE.temp_root.name) / "results"
                    out_dir.mkdir(exist_ok=True)
                    stem = uuid.uuid4().hex[:12]
                    output = out_dir / f"{stem}-排版.docx"
                    report = format_thesis(template, draft, output, options, include_structure=False)
                    data = report.to_dict()
                    if report.success and report.output_path:
                        original_name = payload.get("draft_name") or "thesis.docx"
                        name = Path(str(original_name)).stem + "-排版.docx"
                        data["download_url"] = "/api/download/" + STATE.save_download(Path(report.output_path), name)
                    self._send_json(data)
                    return
            if route == "/api/refs":
                text = str(payload.get("text", ""))
                edition = str(payload.get("edition", "2025"))
                result = format_reference_text(text, edition=edition, access_date=payload.get("access_date"))
                self._send_json({"ok": True, "result": result.to_dict(), "output": "\n".join(result.lines())})
                return
            if route == "/api/sample":
                out_dir = Path(STATE.temp_root.name) / "samples"
                out_dir.mkdir(exist_ok=True)
                template = create_builtin_template(out_dir / "template-generic.docx")
                draft = create_sample_draft(out_dir / "sample-thesis.docx")
                self._send_json(
                    {
                        "ok": True,
                        "template": template.name,
                        "draft": draft.name,
                        "template_url": "/api/download/" + STATE.save_download(template, "thesisloom-template.docx"),
                        "draft_url": "/api/download/" + STATE.save_download(draft, "thesisloom-sample-thesis.docx"),
                    }
                )
                return
            self._send_json({"ok": False, "message": "未知接口"}, HTTPStatus.NOT_FOUND)
        except (FileNotFoundError, ValueError, OSError) as exc:
            self._send_json({"ok": False, "message": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json({"ok": False, "message": f"处理失败：{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def serve(*, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"ThesisLoom 本机界面：{url}")
    print("所有文件仅在本机处理；按 Ctrl+C 退出。")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出。")
    finally:
        httpd.server_close()
