# Changelog

## 0.1.0 — 2027-01-01

首个开源免费版本：

- 模板与论文稿解析：样式名/ID 映射、主题与默认字体合并、Word 多级自动编号解析
- 结构识别：标题、封面、摘要、旧目录、参考文献、致谢、图表题注；支持 `--roles` 人工覆盖
- 排版：样式套用、按章分节、封面/前置/正文分节页码、奇偶页页眉（STYLEREF 域）、目录内容控件与 PAGEREF 域、题注 SEQ 域
- 参考文献：GB/T 7714—2015 / 2025 顺序编码制著录、数字留存核对与正文引用顺序检查
- 校验：15 项回读检查，排版前后段落与表格文字逐项比对
- 接口：Python API、CLI、本机浏览器界面、MCP stdio 服务
- 可选 `--word-fields`：Windows 上用本机 Word 刷新目录页码与域
- 14 项自动化测试；真实华南理工大学模板与 Word PDF 导出验证通过

## 0.1.1 — 2027-01-01

- 新增 DeepSeek Harness 插件包 `dsh-plugin/`：stdio MCP 连接、技能文档、中英文元数据与图标，支持 `dsh plugin --profile web add ./dsh-plugin` 安装
- 仓库改名为 `ThesisLoom`
- 修复 `python -m thesisloom.mcp` 直接启动入口

## 0.1.2 — 2027-01-01

- 将 DSH 插件包迁移到 `packages/harness/`，删除 `examples/` 目录（示例由 `thesisloom sample` 按需生成）
- 新增由 GitHub API 驱动的 Star 趋势图（`docs/stars.svg`）、生成脚本与自动更新 workflow
