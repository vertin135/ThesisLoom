"""Built-in generic Chinese thesis template and a self-contained demo draft."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def _set_run_font(run, *, ascii_font: str, east_asia: str, size: float, bold: bool = False) -> None:
    run.font.name = ascii_font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:eastAsia"), east_asia)
    rfonts.set(qn("w:cs"), ascii_font)


def _set_style_font(style, *, ascii_font: str, east_asia: str, size: float, bold: bool = False) -> None:
    style.font.name = ascii_font
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor(0, 0, 0)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:eastAsia"), east_asia)
    rfonts.set(qn("w:cs"), ascii_font)
    sz_cs = rpr.find(qn("w:szCs"))
    if sz_cs is None:
        sz_cs = OxmlElement("w:szCs")
        rpr.append(sz_cs)
    sz_cs.set(qn("w:val"), str(int(size * 2)))


def _set_outline(style, level: int) -> None:
    ppr = style.element.get_or_add_pPr()
    outline = ppr.find(qn("w:outlineLvl"))
    if outline is None:
        outline = OxmlElement("w:outlineLvl")
        ppr.append(outline)
    outline.set(qn("w:val"), str(level))


def _clear_first_line(style) -> None:
    ppr = style.element.get_or_add_pPr()
    ind = ppr.get_or_add_ind()
    ind.set(qn("w:firstLine"), "0")
    ind.set(qn("w:firstLineChars"), "0")


def _add_tab_stop(style, pos: int = 8300) -> None:
    ppr = style.element.get_or_add_pPr()
    tabs = ppr.find(qn("w:tabs"))
    if tabs is None:
        tabs = OxmlElement("w:tabs")
        ppr.append(tabs)
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "right")
    tab.set(qn("w:leader"), "dot")
    tab.set(qn("w:pos"), str(pos))
    tabs.append(tab)


def create_builtin_template(path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    styles = doc.styles

    normal = styles["Normal"]
    _set_style_font(normal, ascii_font="Times New Roman", east_asia="宋体", size=12)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.first_line_indent = Pt(24)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    ppr = normal.element.get_or_add_pPr()
    ind = ppr.get_or_add_ind()
    ind.set(qn("w:firstLine"), "480")
    ind.set(qn("w:firstLineChars"), "200")

    for level, size, align in (
        (1, 18, WD_ALIGN_PARAGRAPH.CENTER),
        (2, 15, WD_ALIGN_PARAGRAPH.LEFT),
        (3, 14, WD_ALIGN_PARAGRAPH.LEFT),
        (4, 12, WD_ALIGN_PARAGRAPH.LEFT),
    ):
        style = styles[f"Heading {level}"]
        _set_style_font(style, ascii_font="Times New Roman", east_asia="黑体", size=size, bold=True)
        style.paragraph_format.alignment = align
        style.paragraph_format.line_spacing = 1.0
        style.paragraph_format.space_before = Pt(18 if level == 1 else 12)
        style.paragraph_format.space_after = Pt(18 if level == 1 else 6)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.first_line_indent = Pt(0)
        _set_outline(style, level - 1)

    caption = styles["Caption"]
    _set_style_font(caption, ascii_font="Times New Roman", east_asia="宋体", size=10.5)
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.line_spacing = 1.0
    caption.paragraph_format.space_before = Pt(3)
    caption.paragraph_format.space_after = Pt(3)
    _clear_first_line(caption)

    def get_or_add(name: str):
        try:
            return styles[name]
        except KeyError:
            return styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)

    toc_heading = get_or_add("TOC Heading")
    toc_heading.base_style = normal
    _set_style_font(toc_heading, ascii_font="Times New Roman", east_asia="黑体", size=18, bold=True)
    toc_heading.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_heading.paragraph_format.space_before = Pt(18)
    toc_heading.paragraph_format.space_after = Pt(18)
    _clear_first_line(toc_heading)

    for level in (1, 2, 3):
        style = get_or_add(f"toc {level}")
        style.base_style = normal
        _set_style_font(
            style,
            ascii_font="Times New Roman",
            east_asia="黑体" if level == 1 else "宋体",
            size=12,
            bold=level == 1,
        )
        style.paragraph_format.line_spacing = 1.5
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(0)
        style.paragraph_format.left_indent = Pt(0 if level == 1 else 24 * (level - 1))
        _clear_first_line(style)
        _add_tab_stop(style)

    bibliography = get_or_add("Bibliography")
    bibliography.base_style = normal
    _set_style_font(bibliography, ascii_font="Times New Roman", east_asia="宋体", size=10.5)
    bibliography.paragraph_format.line_spacing = 1.5
    bibliography.paragraph_format.space_before = Pt(0)
    bibliography.paragraph_format.space_after = Pt(3)
    ppr = bibliography.element.get_or_add_pPr()
    ind = ppr.get_or_add_ind()
    ind.set(qn("w:left"), "420")
    ind.set(qn("w:hanging"), "420")
    ind.set(qn("w:firstLine"), "0")
    ind.set(qn("w:firstLineChars"), "0")

    for name in ("Header", "Footer"):
        style = styles[name]
        _set_style_font(style, ascii_font="Times New Roman", east_asia="宋体", size=9)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _clear_first_line(style)

    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(2.54)
    section.right_margin = Cm(2.54)
    section.header_distance = Cm(1.5)
    section.footer_distance = Cm(1.75)
    header = section.header.paragraphs[0]
    header.text = "XX大学本科毕业论文"
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in header.runs:
        _set_run_font(run, ascii_font="Times New Roman", east_asia="宋体", size=9)

    doc.add_paragraph("ThesisLoom 内置通用模板：请在“模板”处换成学校官方模板。")
    doc.save(str(path))
    return path


def _make_demo_figure(path: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1400, 520
    image = Image.new("RGB", (width, height), "#fbfaf6")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 34)
        small = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 26)
    except OSError:
        font = ImageFont.load_default()
        small = font

    boxes = [
        (70, 150, 390, 340, "#e8efe7", "论文稿", "标题 · 正文 · 图表"),
        (540, 150, 860, 340, "#f4e5d8", "学校模板", "样式 · 页面 · 页眉"),
        (1010, 150, 1330, 340, "#e2e9ef", "排版结果", "目录 · 分节 · 域"),
    ]
    for x1, y1, x2, y2, fill, title, subtitle in boxes:
        draw.rounded_rectangle((x1, y1, x2, y2), radius=22, fill=fill, outline="#2c3a42", width=3)
        draw.text((x1 + 26, y1 + 36), title, fill="#1d2a33", font=font)
        draw.text((x1 + 26, y1 + 92), subtitle, fill="#526069", font=small)
    for x1, x2 in ((400, 530), (870, 1000)):
        y = 245
        draw.line((x1, y, x2, y), fill="#b6452c", width=8)
        draw.polygon([(x2, y), (x2 - 22, y - 16), (x2 - 22, y + 16)], fill="#b6452c")
    draw.text((540, 60), "ThesisLoom · 本地论文排版", fill="#1d2a33", font=font)
    draw.text((70, 430), "示例图：论文稿 + 学校模板 → 可编辑的 Word 结果", fill="#526069", font=small)
    image.save(path)
    return path


def _add_caption(doc, text: str) -> None:
    p = doc.add_paragraph(style="Normal")
    run = p.add_run(text)
    run.font.size = Pt(12)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _add_table(doc, rows: list[list[str]]) -> None:
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.text = value
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in p.runs:
                    run.font.size = Pt(10.5)


def create_sample_draft(path: str | Path, *, figure_path: str | Path | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure = Path(figure_path) if figure_path else path.with_name("thesisloom-demo-figure.png")
    _make_demo_figure(figure)
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(3.0)
    section.right_margin = Cm(2.5)

    # Cover (kept as-is by the formatter).
    for _ in range(3):
        doc.add_paragraph("")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("本科毕业设计（论文）")
    _set_run_font(run, ascii_font="Times New Roman", east_asia="黑体", size=22, bold=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("基于本地规则的学位论文排版方法研究")
    _set_run_font(run, ascii_font="Times New Roman", east_asia="黑体", size=18, bold=True)
    for _ in range(4):
        doc.add_paragraph("")
    for label, value in (
        ("学　　院", "计算机科学与工程学院"),
        ("专　　业", "计算机科学与技术"),
        ("学生姓名", "张同学"),
        ("学　　号", "2023000001"),
        ("指导教师", "李教授"),
    ):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(f"{label}：{value}")
        _set_run_font(run, ascii_font="Times New Roman", east_asia="宋体", size=14)
    doc.add_paragraph("")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("二〇二七年六月")
    _set_run_font(run, ascii_font="Times New Roman", east_asia="宋体", size=14)

    doc.add_paragraph("")
    doc.add_paragraph("摘  要", style="Heading 1")
    p = doc.add_paragraph(
        "学位论文通常需要同时满足学校模板、章节编号、页眉页码、目录与参考文献等多套规则。"
        "本文设计一种本地优先的论文排版流程：解析论文稿的结构，把标题、正文、题注与参考文献映射到学校模板样式，"
        "再按章分节并生成 Word 域。整个过程不依赖云端服务。"
    )
    p.add_run(" 实验表明，该方法能够保留论文正文与表格内容，并减少重复手工调整。")
    p = doc.add_paragraph()
    p.add_run("关键词：").bold = True
    p.add_run("论文排版；Word 模板；OOXML；GB/T 7714；本地处理")

    doc.add_paragraph("")
    doc.add_paragraph("Abstract", style="Heading 1")
    doc.add_paragraph(
        "Thesis formatting often requires a school template, chapter numbering, headers, "
        "a table of contents and a GB/T 7714 bibliography at the same time. This paper presents "
        "a local-first pipeline that maps a draft onto template styles, builds sections and "
        "Word fields, and verifies the generated package before writing the result."
    )
    p = doc.add_paragraph()
    p.add_run("Keywords: ").bold = True
    p.add_run("thesis formatting; Word template; OOXML; GB/T 7714; local processing")

    doc.add_paragraph("")
    doc.add_paragraph("目  录", style="Heading 1")
    for line in (
        "第1章 绪论 ................................................ 1",
        "第2章 系统设计 ............................................ 2",
        "第3章 实验结果与分析 ...................................... 3",
        "结论 ...................................................... 4",
        "参考文献 .................................................. 5",
        "致谢 ...................................................... 6",
    ):
        doc.add_paragraph(line)
    doc.add_page_break()

    doc.add_paragraph("第1章 绪论", style="Heading 1")
    doc.add_paragraph("1.1 研究背景", style="Heading 2")
    doc.add_paragraph(
        "高等学校通常会给出一份 Word 模板，规定各级标题、正文、图表题注与参考文献的格式。"
        "手工套用模板时，标题编号、分节页码和目录往往需要反复检查。已有研究提出了文档结构识别与样式映射的方法[1]。"
    )
    # Deliberately messy direct formatting; the formatter should replace it
    # with the template's Normal style while keeping bold/italic semantics.
    p = doc.add_paragraph()
    run = p.add_run("本文关注一个具体问题：如何在不修改论文稿和模板的前提下，生成可编辑、可回读校验的 Word 结果[2]。")
    run.font.name = "黑体"
    run.font.size = Pt(28)
    run.font.color.rgb = RGBColor(0xC0, 0x20, 0x20)
    p = doc.add_paragraph()
    p.add_run("本章小结").bold = True  # short bold line, intentionally ambiguous

    doc.add_paragraph("1.2 研究内容", style="Heading 2")
    doc.add_paragraph(
        "本文的主要工作包括：识别论文结构，导入学校模板的样式、主题与编号定义，按章建立分节，"
        "生成目录与题注域，并对参考文献进行顺序编码制整理。"
    )
    doc.add_paragraph("1.2.1 技术路线", style="Heading 3")
    doc.add_paragraph(
        "技术路线分为解析、映射、生成与校验四个阶段。解析阶段读取 WordprocessingML 部件；"
        "映射阶段把论文段落与模板样式对应起来[3]；生成阶段写入分节、页眉与域；校验阶段重新打开输出文件并比对文字。"
    )
    doc.add_page_break()

    doc.add_paragraph("第2章 系统设计", style="Heading 1")
    doc.add_paragraph("2.1 总体架构", style="Heading 2")
    doc.add_paragraph(
        "系统采用本地优先的流水线结构，输入为论文稿与学校模板，输出为新的 .docx 文件。"
        "论文稿中的图片、表格与公式保留在输出中，模板提供样式、页面设置和页眉文字。"
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    run.add_picture(str(figure), width=Cm(14))
    _add_caption(doc, "图2-1 系统总体架构")
    doc.add_paragraph(
        "图2-1 给出了系统的总体架构。论文稿与学校模板分别提供内容与样式，排版结果以新的文件写出。"
    )
    _add_caption(doc, "表2-1 系统参数配置")
    _add_table(
        doc,
        [
            ["参数", "取值", "说明"],
            ["正文字号", "小四", "12 pt"],
            ["行距", "1.5 倍", "模板 Normal 样式"],
            ["章节起始", "另起一页", "可分节设置"],
        ],
    )
    doc.add_paragraph("2.2 样式映射", style="Heading 2")
    doc.add_paragraph(
        "样式映射以样式名称为主、样式 ID 为辅。中文版 Word 的样式 ID 可能是数字，因此不能只依赖 ID。"
        "当模板标题样式自带编号时，论文稿中的手写编号会被去掉；当模板不显示编号时，自动编号会被写成文字。"
        "网络资源的著录还需保留访问日期[4]。"
    )

    doc.add_paragraph("第3章 实验结果与分析", style="Heading 1")
    doc.add_paragraph("3.1 实验设置", style="Heading 2")
    doc.add_paragraph(
        "实验在一台普通笔记本电脑上完成，使用内置通用模板与一份包含封面、摘要、目录、三章正文、"
        "图片、表格与参考文献的示例论文稿。评价指标包括内容保持、域完整性与样式一致性。"
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    run.add_picture(str(figure), width=Cm(12))
    _add_caption(doc, "图3-1 不同模型准确率对比")
    doc.add_paragraph("如图3-1所示，排版前后正文与表格文字保持一致；表3-1给出了主要检查项。")
    _add_caption(doc, "表3-1 实验结果对比")
    _add_table(
        doc,
        [
            ["检查项", "排版前", "排版后"],
            ["段落文字", "已核对", "保持一致"],
            ["表格内容", "已核对", "保持一致"],
            ["目录与题注", "手工维护", "Word 域"],
        ],
    )
    doc.add_paragraph("3.2 结果讨论", style="Heading 2")
    doc.add_paragraph(
        "结果表明，基于 OOXML 的本地排版可以在不依赖云端服务的情况下完成大部分重复工作。"
        "对于无法可靠判断的短标题和无法拆分的参考文献，系统保留原文并列入人工确认清单，而不是猜测或改写内容。"
        "与基于深度学习的文档理解方法[5]相比，本流程更强调可复核性与本机处理。"
    )

    doc.add_paragraph("结论", style="Heading 1")
    doc.add_paragraph(
        "本文实现了一个开源、免费、本地运行的论文排版工具。它能够把论文稿套入学校模板，生成分节页码、"
        "章标题页眉、目录与题注域，并按 GB/T 7714 整理常见参考文献[5]。"
    )
    doc.add_paragraph(
        "后续工作包括：支持更多参考文献类型、模板封面复用、跨平台分页预览，以及更细粒度的样式映射配置。"
    )

    doc.add_paragraph("参考文献", style="Heading 1")
    references = [
        "[1] 刘国钧, 陈绍业, 王凤翥. 图书馆目录[M]. 北京: 高等教育出版社, 1957: 15-18.",
        "[2] LeCun Y, Bottou L, Bengio Y, et al. Gradient-based learning applied to document recognition[J]. Proceedings of the IEEE, 1998, 86(11): 2278-2324.",
        "[3] 张慧档. 笔迹鉴别方法研究[D]. 郑州: 郑州大学, 2002.",
        "[4] 王明亮. 关于中国学术期刊标准化数据库系统工程的进展[EB/OL]. (1998-08-16)[2027-01-01]. http://www.cajcd.edu.cn/pub/wml.txt/980810-2.html.",
        "[5] Smith J, Jones A. Deep learning for document analysis[J]. Pattern Recognition, 2020, 100: 107-118. https://doi.org/10.1016/j.patcog.2019.107118.",
    ]
    for reference in references:
        doc.add_paragraph(reference)

    doc.add_paragraph("致谢", style="Heading 1")
    doc.add_paragraph(
        "感谢指导教师在论文结构与研究方法上的建议，感谢同学在示例文档与测试用例方面提供的帮助。"
    )
    doc.save(str(path))
    return path
