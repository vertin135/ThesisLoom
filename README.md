# ThesisLoom · 开源免费的本地论文排版工具

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](pyproject.toml)
[![Version 0.1.2](https://img.shields.io/badge/version-0.1.2-orange.svg)](CHANGELOG.md)

把论文稿（`.docx`）套进学校 Word 模板：自动识别各级标题、正文、图表题注与参考文献，套用模板样式与页面设置，按章分节、设置奇偶页页眉与分节页码，写入 Word 目录域与题注编号域，并按 GB/T 7714—2015 / 2025 整理参考文献。全程在本机完成，不上传论文内容。

> **完全免费、无付费墙、无账号、无遥测、无推荐卡片**，采用标准 [MIT 许可证](LICENSE)。
>
> 仓库地址：<https://github.com/vertin135/ThesisLoom>

## 缘起：与 ThesisFit 的关系

本项目是对 [ThesisFit 仓库](https://github.com/gifts1912/thesis-format-word-template-thesisfit) 的独立分析与重新实现。上游仓库只公开插件清单、技能说明和文档，其 `LICENSE.md` 仅授权这些文件且附加了第三方服务条款；真正的排版引擎以约 2 MB 的压缩单文件发布在 npm 包中，并包含按篇收费、付款拦截、账号和使用统计。因此 ThesisLoom **没有复制、解包或修改上游任何受限代码或文档**，而是从零实现一套可审计、可复用、可自由分发的开源排版引擎。

详细依据见 [ANALYSIS.md](ANALYSIS.md)。

## 能做什么

| 能力 | 说明 |
| --- | --- |
| **模板样式导入** | 以学校模板提供样式、文档默认字体、主题、页眉文字与页面设置；兼容中文版 Word 的数字样式 ID，按样式名识别角色 |
| **结构识别** | 按标题样式、大纲级别、`第1章 / 1.1 / 1.1.1 / 一、` 等规则识别标题；识别封面、摘要、Abstract、旧目录、参考文献、致谢、附录与“图2-1 / 表 3 / Figure 2”题注 |
| **自动编号转换** | 模板标题自带编号时去掉稿件手写编号；模板不编号而稿件使用 Word 自动编号时，解析多级编号计数器并转换成文字 |
| **样式套用** | 标题、正文、题注、参考文献换成模板样式；清除散乱字体/字号/颜色，保留加粗、斜体、上下标；图片段落改为单倍行距，表格单元格取消正文首行缩进 |
| **分节与页码** | 封面不编页码；摘要与目录等前置部分用罗马数字从 1 起；正文用阿拉伯数字从 1 起；每章另起一页，可选奇数页起（双面打印） |
| **页眉** | 奇偶页不同：一侧为模板页眉文字，另一侧为 `STYLEREF` 域自动显示本章标题；也可统一沿用模板页眉 |
| **目录与题注域** | 目录为 Word 原生 `TOC` 内容控件 + 标题书签 + `PAGEREF` 域，带缓存条目与引导点；题注编号为 `SEQ` 域，支持按章编号或全文连续；列出正文里疑似过时的旧编号引用 |
| **参考文献** | 按 GB/T 7714—2015 或 2025 顺序编码制整理常见 `[J][M][D][R][S][C][N][P][EB/OL]` 与 APA 英文条目；超出 3 人取前 3 人加“等 / et al.”；2015 版外文姓全大写、2025 版保留大小写与全名；内容核对不通过则保留原文并列入清单 |
| **内容校验** | 输出文件写出后解压回读：ZIP/XML 完整性、部件关系、内容类型、样式/编号引用、书签唯一性、域起止配对、分节、目录条目，并逐段逐表比对排版前后文字；不通过则不写出最终文件 |
| **人工确认清单** | 像标题但无编号的短段落、拆不开的参考文献、正文旧题注引用、文献引用顺序/未引用/不存在编号、横向页面、文本框、未处理修订等逐条报告 |

## 快速开始

要求：Python ≥ 3.10，依赖 `python-docx` 与 `lxml`（均为宽松开源许可）。

```bash
cd ThesisLoom
pip install -e .

# 生成内置通用模板与示例论文稿（可选）
thesisloom sample --dir sample

# 用学校模板排版论文稿
thesisloom format --template 学校模板.docx --draft 论文稿.docx
```

不安装也可以直接运行：`python -m thesisloom format --template 学校模板.docx --draft 论文稿.docx`。

输出默认写到论文稿旁边的 `<论文稿>-排版.docx`，**不会覆盖原稿或模板**。可用 `thesisloom sample` 生成一份内置模板与示例论文稿用于试跑。

## 四种使用方式

### 1. 命令行

```bash
# 查看学校模板里的样式与页眉
thesisloom template --template 学校模板.docx

# 先识别结构，不生成文件
thesisloom inspect --template 学校模板.docx --draft 论文稿.docx

# 排版（完整报告用 --json）
thesisloom format --template 学校模板.docx --draft 论文稿.docx --json

# 指定某几段角色（从 inspect 输出的 P 编号获取）
thesisloom format --template 学校模板.docx --draft 论文稿.docx --roles P039=h2,P057=caption

# 只整理参考文献列表
thesisloom refs --file refs.txt --edition 2015 --out refs-formatted.txt

# 回读校验任意 .docx
thesisloom verify --file 论文稿-排版.docx
```

排版选项：

| 选项 | 取值 | 默认 |
| --- | --- | --- |
| `--edition` | `2015` / `2025` | `2025` |
| `--caption-numbering` | `chapter` / `continuous` | `chapter` |
| `--caption-separator` | `-` / `.` | `-` |
| `--chapter-start` | `nextPage` / `oddPage` | `nextPage` |
| `--header` | `chapter` / `template` | `chapter` |
| `--chapter-header-on` | `odd` / `even` | `odd` |
| `--header-text` | 自定义文字 | 模板页眉 |
| `--no-toc` / `--toc-levels` | 关闭目录 / `1-3` | 开启 / `3` |
| `--modules` | `headings,body,captions,references` 的任意组合 | 全部 |
| `--cover` | `draft`（保留稿件封面） | `draft` |
| `--citations` | `keep`（`superscript` 尚未实现，见“局限”） | `keep` |
| `--access-date` | `YYYY-MM-DD` | 当天 |
| `--word-fields` | 用本机 Word 刷新目录页码与域（仅 Windows） | 关闭 |

### 2. 本机浏览器界面

```bash
thesisloom serve --port 8765 --open
```

打开 `http://127.0.0.1:8765/`：选择学校模板与论文稿（拖放即可）→ 设置选项 → 识别结构并按需修改段落角色 → 点击排版并下载 `.docx`。另设“参考文献整理”页签。上传的文件只在本机 Python 进程内处理，服务默认只监听回环地址。

### 3. MCP 服务（Claude Code / Cursor / Codex / DeepSeek Harness 等）

```bash
thesisloom mcp
```

在 MCP 客户端配置中登记：

```json
{
  "mcpServers": {
    "thesisloom": {
      "command": "thesisloom",
      "args": ["mcp"]
    }
  }
}
```

提供 5 个工具：`inspect_thesis_template`、`inspect_thesis_draft`、`format_thesis_file`、`format_references`、`verify_thesis_docx`。全部通过 stdio 上的 JSON-RPC 2.0 通信，不含任何外部网络请求。

### 4. DeepSeek Harness（DSH）插件

仓库内 `packages/harness/` 是一个完整的 DSH bundle：通过 `@deepseek-ai/dsh-mcp-client` 以 stdio 方式启动本机 ThesisLoom MCP 服务，工具名为 `mcp__thesisloom__*`，并附带技能说明 `skills/thesisloom/SKILL.md`。

安装（先克隆本仓库，再选 `packages/harness` 目录）：

```bash
git clone https://github.com/vertin135/ThesisLoom.git
dsh plugin --profile web add ./ThesisLoom/packages/harness
```

也可以在 DSH 界面打开 **Plugins → Add plugin**，直接选择本地 `packages/harness` 文件夹。安装后对模型说“把论文按学校模板排版”即可，模型会调用 `mcp__thesisloom__*` 工具完成排版并给出输出路径与人工确认清单。

插件使用本机 Python 运行（DSH 自带的主运行时已包含 `python-docx` 与 `lxml`），所有文件只在本机解析与生成；无需额外账号、付费或网络访问。也可把 `skills/thesisloom/` 复制到 `~/.dsh/skills/thesisloom/` 以在任意项目中启用技能。

安装后可用的 5 个工具：`mcp__thesisloom__inspect_thesis_template`、`mcp__thesisloom__inspect_thesis_draft`、`mcp__thesisloom__format_thesis_file`、`mcp__thesisloom__format_references`、`mcp__thesisloom__verify_thesis_docx`。该 bundle 按当前 DSH 版本 `0.4.0-rc.2` 声明兼容范围 `^0.4.0-rc.2`；已在本地验证 MCP stdio 启动与工具列表，尚未在真实 DSH profile 中做激活验证。

## 打开输出文件时

目录页码、页眉章标题和题注编号都是 Word 域：

- **Word**：打开时若提示“是否更新文档中的域”，选择“是”。
- **WPS**：右键目录选“更新域”，或全选（`Ctrl+A`）后按 `F9`。
- 在 Windows 上排版时加 `--word-fields`，可让本机 Word 直接刷新域并写入准确的目录页码，打开即已就绪。

## 校验与可靠性

每次排版都会生成一个临时文件并回读校验，包含 16 项检查：ZIP 完整性、所有 XML 部件可解析、必需部件齐全、关系目标存在、内容类型一致、样式引用完整、编号引用完整、书签 ID/名称唯一、域起止成对、分节存在、目录条目、段落文字前后一致、表格文字前后一致、`python-docx` 可重新打开。任何一项失败都不写出最终文件。

## 局限

- 只支持 `.docx`；旧版 `.doc` / `.wps` 请先另存为 `.docx`。
- 公式、文本框内部文字、表格内部格式（框线、字号、行距）不修改；宽表格的横向页面重新分节后需手工设回横向。
- 批注不带到输出文件；未处理的修订原样保留，建议先在 Word 中接受或拒绝。
- 正文里手写的“如图2-1所示”不会自动改成交叉引用，只列入提醒清单。
- 参考文献仅支持顺序编码制；学校若有自定义变体（如中文条目全角标点）请对照校规复核。
- 模板封面不自动复用（`--cover template` 未实现）：如需用学校封面，请把模板封面连同字段复制到论文稿开头，再按 `--cover draft` 排版。
- `--citations superscript` 尚未实现：正文中的 `[1]` 等引用编号保持原样，不会自动改为上标。
- 页眉章标题使用 `STYLEREF 1` 域：在 Microsoft Word 与 WPS 中表现正常；LibreOffice 对该数字简写支持有限，建议用 Word/WPS 更新域。
- 结果仅供参考，提交前请对照学校格式要求复核。

## 与上游 ThesisFit 的对比

| 维度 | ThesisFit（上游） | ThesisLoom（本项目） |
| --- | --- | --- |
| 授权 | 仓库 MIT 仅限清单/技能/文档并附服务条款；引擎闭源 | 全部代码标准 MIT |
| 费用 | 检查免费，导出/下载按篇收费（¥9.9 / $2.99） | 全部功能免费 |
| 账号/遥测 | 有登录、付款同步、匿名用量统计与推荐卡片 | 无账号、无统计、无推荐 |
| 源码形态 | npm 2 MB 压缩单文件 | 模块化 Python 源码，可审计 |
| 运行方式 | Node CLI / MCP / 本机页面 / DSH 插件 | Python CLI / MCP / 本机页面 / DSH 插件 |
| 使用场景 | 规则排版 + 不确定段落交模型确认 | 规则排版 + 人工确认清单（不调用模型） |

## 开发

```bash
python -m unittest discover -s tests -v
```

打包（无需 setuptools，仅用标准库）：

```bash
python scripts/build_wheel.py
python scripts/sync_dsh_plugin.py   # 核心源码变更后同步到 DSH 插件包
```

目录结构：

```text
thesisloom/
  ooxml.py        # OOXML 元素与域构造工具
  numbering.py    # Word 多级自动编号解析
  styles.py       # 模板样式分析、回退样式与样式合并
  docx_io.py      # 主题/样式/编号/设置的工作副本合并
  classify.py     # 论文结构规则识别
  captions.py     # 题注 SEQ 域与旧编号扫描
  toc.py          # 书签、目录内容控件与 PAGEREF 域
  references.py   # GB/T 7714 著录与内容核对
  model.py        # 数据模型
  formatter.py    # 主排版流水线
  verify.py       # 回读校验
  fields.py       # 可选 Word COM 域刷新
  sample.py       # 内置通用模板与示例论文
  cli.py          # 命令行
  web.py + static/index.html  # 本机浏览器界面
  mcp.py          # MCP stdio 服务
packages/harness/ # DeepSeek Harness bundle（MCP + 技能 + 图标 + 中英文元数据）
  cordis.patch.yml
  mcp-launcher.mjs
  python/thesisloom/          # 随插件打包的 Python 源码副本
  skills/thesisloom/SKILL.md
.dsh/skills/thesisloom/SKILL.md  # 在本仓库中自动发现的 DSH 技能
scripts/
  build_wheel.py  # 标准库打包 wheel 与源码包
  sync_dsh_plugin.py  # 同步源码到 DSH 插件包
  update_stars.py  # 从 GitHub API 生成 Star 趋势图
tests/            # 14 项自动化测试
```

## 许可证

[MIT](LICENSE) — 可自由使用、修改、分发、商用，无需付费或授权。

## Star 趋势

![GitHub Star 趋势](docs/stars.svg)

[查看交互式 Star History](https://star-history.com/#vertin135/ThesisLoom&Date) · 图表由 [scripts/update_stars.py](scripts/update_stars.py) 从 GitHub API 生成，并通过 `.github/workflows/stars.yml` 每日及有人 star 时自动更新；也可手动运行 `python scripts/update_stars.py` 刷新。
