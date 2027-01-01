# ThesisFit 仓库分析与开源免费版本设计

分析日期：2027-01-01
分析对象：`https://github.com/gifts1912/thesis-format-word-template-thesisfit`（main @ `291951a`），以及 npm 包 `thesis-format-word-template-thesisfit-mcp@0.1.32`。

## 1. 仓库实际包含什么

克隆仓库后共有 21 个文件，主要有：

- `README.md`（21 KB）、`SKILL.md`（6.6 KB）、`CHANGELOG.md`（16 KB）、`LICENSE.md`（359 B）
- 各宿主发布清单：`plugin.json`、`listing.json`、`server.json`、`mcp.json`、`glama.json`、`cordis.patch.yml`、`.claude-plugin/`、`.cursor-plugin/`、`.agents/plugins/`、`packages/harness/package.json`
- 演示动图与截图：`assets/*.gif`、`packages/harness/screenshots/*.png`
- 技能入口：`skills/thesisfit/SKILL.md`（与根目录 `SKILL.md` 相同）

**关键结论：仓库没有排版引擎源码。** 全部排版逻辑通过 npm 包与 DSH 插件包分发。

## 2. 授权与商业边界

`LICENSE.md` 原文（完整）：

> MIT License. Copyright (c) 2026 Zhiyuan Vision. Permission is hereby granted, free of charge, to any person obtaining a copy of the ThesisFit **plugin manifests, skills, and documentation files in this repository** to use, copy, modify, merge, publish, and distribute them, **subject to the ThesisFit Terms of Service** at https://zhiyuanv.com/software.html#privacy.

即：MIT 许可范围被限定在“插件清单、技能与文档”，且附加服务条款；不能据此把上游文档/清单当成可闭源重打包的引擎源码。npm 包 `dist/thesisfit.cjs` 为 2,057,714 字节的压缩单文件，是实际引擎，属于上游未公开的源码。包内包含 `proRequired`、`paywall`、`telemetry`、`track`、`zhiyuanv` 等标记，说明其收费与统计逻辑内置于引擎中。

`SKILL.md` 第 68 行明确写着：

> "Checking the thesis against the template is free, without sign-in: the problems found, with the first three in detail. The complete result and the formatted .docx file are paid per thesis; one payment covers every re-format of the same thesis for a year, also after edits. ... When `build_formatted_thesis` answers that no file was written, or a tool refuses with `proRequired`: ... tell them ... that the file ... needs a payment ... and stop. Do not do the work by hand instead."

`CHANGELOG.md` 记录了商业模式演进：0.1.11 起导出按篇收费（¥29.9 终身 / $5），0.1.14 改为按篇 ¥9.9 / $2.99、一年内改稿免费再排，0.1.25 起记录推荐安装，0.1.26–0.1.32 加入场景推荐卡片与展示统计。

因此，一个诚实的“开源免费版本”应当是**独立实现**，而不是解包上游引擎、去掉付费判断或绕过鉴权（那既违反服务条款，也不可审计）。

## 3. 上游功能拆解（按价值与实现难度）

| 功能 | 上游做法 | 开源版实现策略 |
| --- | --- | --- |
| 模板识别 | 按样式名识别各级标题/正文/题注，兼容中文数字样式 ID | `styles.py`：名称别名表 + 样式闭包 + 回退样式 + `docDefaults`/主题合并 |
| 结构识别 | 标题样式、大纲级别、编号模式、封面/摘要/旧目录/参考文献/致谢 | `classify.py`：纯规则识别；不确定短段落列入人工确认清单，不调用模型 |
| 自动编号 | 模板有编号时去掉手写编号；模板无编号时写出自动编号 | `numbering.py`：按 `w:num` 实例维护多级计数器，支持 decimal/chinese/roman/letter 与 `lvlOverride` |
| 分节页码 | 封面不编页码、前置罗马、正文阿拉伯、每章另起页 | `formatter.py`：按结构生成 `sectPr` 与 `pgNumType`，可选 `oddPage` |
| 页眉 | 奇偶页不同，一侧模板文字，一侧 `STYLEREF` 章标题 | `formatter.py` + `settings.xml` 的 `evenAndOddHeaders`；`STYLEREF 1` 为 Word 原生写法 |
| 目录 | TOC 内容控件 + 书签 + `PAGEREF` 域 + 引导点缓存 | `toc.py`：生成与 Word 自动目录一致的 `sdt` 结构 |
| 题注 | `SEQ` 域按章或全文连续，扫描正文旧编号 | `captions.py` |
| 参考文献 | GB/T 7714—2015/2025，超过 3 人截断，内容核对，引用顺序检查 | `references.py`：保守解析 + 数字留存核对 + 引用顺序/未引用检查 |
| 校验 | 正文/表格内容比对，写出后解压回读部件/关系/样式/编号/分节/域 | `verify.py`：15 项检查，失败不写最终文件 |
| 模型确认 | 把不确定段落与参考文献交模型，脱敏后发送 | 开源版不做任何模型调用与网络请求，改用 `--roles` 人工确认与报告清单 |
| 收费/账号/遥测 | 按篇收费、指纹上报、推荐卡片 | 全部移除，不实现 |

## 4. 实测样本

工作区中已有华南理工大学 2025 版 Word 模板（`格式范例` 与 `撰写规范`），其特点：

- 样式 ID 为英文（`Heading1`、`Caption`、`TOC1`…），样式名含中文（如 `TOC 标题`）
- `Heading1` 样式带 `numId=1`（`fmt=none`），但正文段落通过 `numId=5`（`第%1章`，`chineseCountingThousand`）、`numId=9/2/4/6/7`（`%1.%2` 等）覆盖，形成按章自动编号
- 多个 `headerReference`/`footerReference` 与 `sectPr`
- 手写目录位于 `w:sdt` 内容控件中

开源版对该模板与以它为稿件的自排版均通过测试：33 个自动编号标题正确转换为文字，9 节分节、34 条目录缓存条目、43 个域，16 项回读校验全部通过。

## 5. 设计取舍与风险

1. **不复用上游代码或文档**：仓库 MIT 范围受限，npm 引擎闭源且含付费逻辑；独立重写可保证真正的 MIT 与可审计性。
2. **以论文稿为包底，导入模板样式/主题/编号/设置**：模板作为包底会牵涉大量图片、超链接、内容控件关系重建，风险高；以稿件为底保留全部内容关系，同时完整注入模板的样式、页面与页眉，实测稳定。
3. **目录页码缓存**：纯 Python 无法精确分页，缓存页码默认为占位值并标记 `dirty="true"`；额外提供 `--word-fields` 调用本机 Word 刷新域，实测 Word 导出 PDF 中目录页码准确（摘要 I、正文 1–6）。
4. **STYLEREF 兼容性**：`STYLEREF 1` 是 Word 原生、语言无关写法，Word 与 WPS 正确显示；LibreOffice 对数字简写支持有限，已在 README 说明。
5. **保守参考文献处理**：宁可保留原文并列入确认清单，也不臆造年份、页码或 DOI；数字留存核对阻止内容丢失。
6. **无模型调用**：避免隐私外发与额外依赖，把不确定性显式暴露为可操作的确认项。

## 6. 交付物

见同目录 `README.md`、`LICENSE` 与 `tests/test_thesisloom.py`。所有功能在 `outputs/thesisloom` 下独立可运行，五种入口（CLI、浏览器界面、MCP、DSH 插件、Python API）共享同一套核心引擎。DSH 插件包为 `packages/harness/`，按当前运行版本 `0.4.0-rc.2` 声明 `engines.dsh: ^0.4.0-rc.2`，通过 `@deepseek-ai/dsh-mcp-client` 的 stdio 传输连接。
