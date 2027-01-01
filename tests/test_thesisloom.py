"""Automated tests for ThesisLoom (stdlib unittest only)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from lxml import etree

from thesisloom import __version__
from thesisloom.cli import main as cli_main
from thesisloom.formatter import format_thesis, inspect_document
from thesisloom.mcp import _handle as mcp_handle
from thesisloom.model import FormatOptions
from thesisloom.numbering import NumberingResolver, format_number
from thesisloom.ooxml import w, w_el
from thesisloom.references import format_reference_list, format_reference_text
from thesisloom.sample import create_builtin_template, create_sample_draft
from thesisloom.verify import verify_docx
from thesisloom.web import Handler
from http.server import ThreadingHTTPServer


class NumberingTests(unittest.TestCase):
    def test_number_formats(self):
        self.assertEqual(format_number(3, "decimal"), "3")
        self.assertEqual(format_number(3, "decimalZero"), "03")
        self.assertEqual(format_number(4, "upperRoman"), "IV")
        self.assertEqual(format_number(4, "lowerRoman"), "iv")
        self.assertEqual(format_number(11, "chineseCountingThousand"), "十一")
        self.assertEqual(format_number(21, "chineseCountingThousand"), "二十一")
        self.assertEqual(format_number(105, "chineseCountingThousand"), "一百零五")
        self.assertEqual(format_number(2, "upperLetter"), "B")

    def test_resolver_restart(self):
        root = w_el("numbering")
        abstract = w_el("abstractNum", abstractNumId="1")
        for ilvl, fmt, text in ((0, "chineseCountingThousand", "第%1章"), (1, "decimal", "%1.%2")):
            lvl = w_el("lvl", ilvl=str(ilvl))
            lvl.append(w_el("start", val="1"))
            lvl.append(w_el("numFmt", val=fmt))
            lvl.append(w_el("lvlText", val=text))
            abstract.append(lvl)
        root.append(abstract)
        num = w_el("num", numId="7")
        ref = w_el("abstractNumId", val="1")
        num.append(ref)
        root.append(num)
        r = NumberingResolver(root)
        self.assertEqual(r.resolve(7, 0).text, "第一章")
        # Word formats %1 using level 0's numFmt, so 一.1 is the faithful result.
        self.assertEqual(r.resolve(7, 1).text, "一.1")
        self.assertEqual(r.resolve(7, 1).text, "一.2")
        self.assertEqual(r.resolve(7, 0).text, "第二章")
        self.assertEqual(r.resolve(7, 1).text, "二.1")


class ReferenceTests(unittest.TestCase):
    def test_2015_vs_2025_western_names(self):
        line = "[1] LeCun Y, Bottou L, Bengio Y, Hinton G. Gradient-based learning[J]. Proceedings of the IEEE, 1998, 86(11): 2278-2324."
        r2015 = format_reference_text(line, edition="2015", access_date="2027-01-01")
        r2025 = format_reference_text(line, edition="2025", access_date="2027-01-01")
        self.assertIn("LECUN Y, BOTTOU L, BENGIO Y, et al.", r2015.lines()[0])
        self.assertIn("LeCun Y, Bottou L, Bengio Y, et al.", r2025.lines()[0])
        self.assertIn("1998, 86(11): 2278-2324", r2015.lines()[0])

    def test_online_access_date_and_doi_dedupe(self):
        lines = [
            "[1] 王明亮. 关于中国学术期刊标准化数据库系统工程的进展[EB/OL]. (1998-08-16)[2027-01-01]. http://www.cajcd.edu.cn/pub/wml.txt/980810-2.html.",
            "[2] Smith J, Jones A. Deep learning[J]. Pattern Recognition, 2020, 100: 107-118. https://doi.org/10.1016/j.patcog.2019.107118.",
        ]
        result = format_reference_list(lines, edition="2025", access_date="2027-01-01")
        self.assertEqual(result.formatted_count, 2)
        self.assertIn("1998-08-16[2027-01-01]", result.items[0].formatted)
        self.assertIn("DOI: 10.1016/j.patcog.2019.107118", result.items[1].formatted)
        self.assertNotIn("https://doi.org/.", result.items[1].formatted)

    def test_content_guard_keeps_original(self):
        bad = "[1] 张三. 某研究[J]. 期刊, 2024, 1(2): 3-4. 这个数字 99999 不能被丢掉."
        result = format_reference_text(bad, edition="2025")
        self.assertEqual(result.unchanged_count, 1)
        self.assertIn("保留原文", result.items[0].reason)
        # Directly verify the number-preservation guard.
        from unittest.mock import patch
        from thesisloom import references

        with patch.object(references, "_format_journal", return_value="张三. 某研究[J]. 期刊, 2024."):
            guarded = format_reference_text(
                "[1] 张三. 某研究[J]. 期刊, 2024, 1(2): 3-4.", edition="2025"
            )
        self.assertEqual(guarded.unchanged_count, 1)
        self.assertIn("内容核对未通过", guarded.items[0].reason)

    def test_apa_conversion(self):
        apa = "[1] Smith, J., & Jones, A. (2020). Deep learning for documents. Pattern Recognition, 100(2), 107-118."
        result = format_reference_text(apa, edition="2025")
        self.assertEqual(result.formatted_count, 1)
        self.assertIn("[J]", result.items[0].formatted)
        self.assertIn("2020, 100(2): 107-118", result.items[0].formatted)


class FormatterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="thesisloom-test-")
        cls.base = Path(cls.tmp.name)
        cls.template = create_builtin_template(cls.base / "template.docx")
        cls.draft = create_sample_draft(cls.base / "sample.docx", figure_path=cls.base / "fig.png")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_sample_format_and_verify(self):
        out = self.base / "out-default.docx"
        report = format_thesis(self.template, self.draft, out, FormatOptions())
        self.assertTrue(report.success, report.message)
        self.assertTrue(out.is_file())
        self.assertEqual(report.summary["toc_entries"], 15)
        self.assertEqual(report.summary["sections"], 8)
        self.assertEqual(report.summary["references_formatted"], 5)
        self.assertGreaterEqual(report.summary["fields"], 15)
        self.assertTrue(verify_docx(out).passed)
        self.assertTrue(verify_docx(self.draft).passed)

    def test_options(self):
        out = self.base / "out-options.docx"
        opts = FormatOptions(
            edition="2015",
            caption_numbering="continuous",
            caption_separator=".",
            chapter_start="oddPage",
            header="template",
            toc=False,
            toc_levels=2,
            modules={"headings", "body"},
        )
        report = format_thesis(self.template, self.draft, out, opts)
        self.assertTrue(report.success, report.message)
        self.assertEqual(report.toc["entries"], 0)
        self.assertEqual(report.summary["caption_changes"], 0)
        self.assertEqual(report.summary["references_formatted"], 0)

    def test_roles_override(self):
        info = inspect_document(self.draft, self.template)
        candidate = next(
            p for p in info["paragraphs"] if p["role"] == "body" and p["text"].strip() == "本章小结"
        )
        out = self.base / "out-roles.docx"
        report = format_thesis(
            self.template,
            self.draft,
            out,
            FormatOptions(roles={candidate["id"]: "h2"}),
            include_structure=False,
        )
        self.assertTrue(report.success, report.message)
        self.assertEqual(report.summary["toc_entries"], 16)

    def test_real_scut_template_if_present(self):
        folder = Path(r"D:\DeepSeek Harness\work\thesis_format")
        candidates = list(folder.glob("*格式范例*.docx"))
        if not candidates:
            self.skipTest("本地没有华南理工大学模板，跳过")
        tpl = candidates[0]
        out = self.base / "out-scut.docx"
        report = format_thesis(tpl, self.draft, out, FormatOptions())
        self.assertTrue(report.success, report.message)
        # Self-format as well to exercise automatic numbering conversion.
        out2 = self.base / "out-scut-self.docx"
        report2 = format_thesis(tpl, tpl, out2, FormatOptions())
        self.assertTrue(report2.success, report2.message)
        self.assertGreater(report2.summary["numbering_converted"], 20)


class CliTests(unittest.TestCase):
    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory(prefix="thesisloom-cli-") as td:
            base = Path(td)
            self.assertEqual(cli_main(["sample", "--dir", str(base)]), 0)
            self.assertEqual(
                cli_main(["format", "--draft", str(base / "sample-thesis.docx"),
                          "--template", str(base / "template-generic.docx"),
                          "--out", str(base / "out.docx"), "--edition", "2015"]),
                0,
            )
            self.assertEqual(cli_main(["verify", "--file", str(base / "out.docx")]), 0)
            self.assertEqual(cli_main(["inspect", "--draft", str(base / "sample-thesis.docx")]), 0)
            self.assertEqual(cli_main(["template", "--template", str(base / "template-generic.docx")]), 0)

    def test_cli_refs_stdin(self):
        payload = "[1] 张三. 论文题名[J]. 计算机学报, 2020, 43(2): 1-10."
        proc = subprocess.run(
            [sys.executable, "-m", "thesisloom", "refs", "--file", "-", "--json"],
            input=payload,
            text=True,
            capture_output=True,
            encoding="utf-8",
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["formatted"], 1)


class McpTests(unittest.TestCase):
    def test_initialize_and_tools(self):
        init = mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init["result"]["serverInfo"]["name"], "thesisloom")
        self.assertEqual(init["result"]["serverInfo"]["version"], __version__)
        tools = mcp_handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in tools["result"]["tools"]}
        self.assertIn("format_thesis_file", names)
        self.assertIn("format_references", names)
        call = mcp_handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "format_references", "arguments": {"text": "[1] 张三. 题名[J]. 学报, 2020, 1: 1-2."}},
            }
        )
        self.assertFalse(call["result"]["isError"])
        self.assertIn("题名[J]", call["result"]["content"][0]["text"])


class WebTests(unittest.TestCase):
    def test_http_api(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(base + "/") as resp:
                html = resp.read().decode("utf-8")
                self.assertIn("ThesisLoom", html)
            req = urllib.request.Request(
                base + "/api/refs",
                data=json.dumps({"text": "[1] 张三. 题名[J]. 学报, 2020, 1: 1-2.", "edition": "2025"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["result"]["formatted"], 1)
            req = urllib.request.Request(
                base + "/api/sample",
                data=b"{}",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req) as resp:
                sample = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(sample["ok"])
                self.assertIn("draft_url", sample)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
