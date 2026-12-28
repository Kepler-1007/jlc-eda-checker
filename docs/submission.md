# 提交材料草稿 — jlc-eda-checker

#嘉立创EDA AI生态热身赛

## 项目介绍（中文）

**一句话**：投板前 10 秒，查清工程、BOM、坐标文件是否还是同一个版本。

jlc-eda-checker 是面向嘉立创EDA专业版 `.eprj3` 文件夹工程的离线预检
工具（工具生态赛道，CLI + MCP）。它直接解析 `sch/*.esch2`、`pcb/*.epcb2`
行记录，并与 BOM、贴片坐标 CSV 交叉核对，运行 12 条确定性规则：重复
位号、缺封装、缺值/料号、单端网络、BOM 与工程不一致、BOM 数量不符、
坐标不一致/重叠、库存风险、同料不同封装、Gerber 包完整性、未命名网络
占比、位号序号缺口。每条结论附证据数值与修复建议，汇总为健康分和
Markdown/HTML/JSON 报告；有 error 时退出码为 2，可做 CI 门禁。同一套
检查通过 MCP stdio server 暴露给 AI Agent（check_project / demo_check /
list_rules），Agent 基于结构化证据解释风险、给出改版建议。

作者背景为无人机地面站（监控/日志分析）：把「日志回放 + 规则判定 +
证据报告」的方法迁移到 EDA 工程质检。样本工程即以无人机飞控板为主题
（合成数据）。

## English abstract

jlc-eda-checker is an offline preflight tool (Tool Ecosystem track, CLI +
MCP) for JLCEDA/EasyEDA Pro `.eprj3` folder projects. It parses schematic
and PCB line records, cross-checks them against BOM and pick-and-place
exports with 12 deterministic, evidence-backed rules (duplicate
designators, missing footprints, dangling nets, stale BOM/PnP revisions,
stock risk, Gerber completeness, …), and emits a health score with
Markdown/HTML/JSON reports. An MCP stdio server lets AI agents invoke the
checks as tools and explain risks from structured evidence. Zero
dependencies, read-only, no account required.

## 创新点

1. **规则判定与模型解释分工**：确定性规则给结论与证据数值，AI 只基于
   证据解释——避免大模型对工程数据「看图说话」式误判，结论可复现。
2. **跨资料一致性**而非单点 DRC：工程 ↔ BOM ↔ 坐标 ↔ Gerber 四方核对，
   直击「改了原理图忘更新 BOM」这类最高频返工。
3. **双入口**：人用 CLI/报告，Agent 用 MCP；同一核心、同一证据格式。
4. **零依赖离线**：纯 Python 标准库，只读解析，不需账号、不联网，
   可进 CI、可在评审机直接复现。

## 与赛道要求的对应

| 要求 | 对应 |
|---|---|
| 工具生态赛道（CLI/SDK/MCP/转换器） | CLI + MCP server，模型可选（本工具不依赖模型） |
| 实质接入 CLI 或 .eprj3 工程数据 | 直接解析 .eprj3 文件夹工程格式；doctor 探测官方 lceda-pro CLI |
| 中文 README | README.md（附英文摘要与 README_EN.md） |
| 目标验收表 | docs/acceptance.md |
| ≥3 个可运行测试案例 | examples/ 三案例 + demo 一键运行 |
| 复现说明 | README 快速开始（零依赖，3 条命令） |
| 演示视频 | 脚本要点见下，待录制 |
| 话题标签 | README/视频简介保留 #嘉立创EDA AI生态热身赛 |
| 公开仓库+连续开发记录 | 待参赛者建仓后持续提交（勿一次性导入全部历史） |

## 演示脚本要点（3–5 分钟）

1. 痛点开场（30s）：改版后 BOM 没更新，投板才发现——展示 case3 报告。
2. 一键演示（60s）：`demo --case case2-faulty`，逐条讲证据数值
   （R2 重复、GPS_TX 单端、库存 0、BOM 数量 2≠3）。
3. 干净工程（30s）：case1 PASS 100 分；改一处位号再跑，健康分变化。
4. 真实工程（60s，待本机校准后）：嘉立创EDA导出 .eprj3 + BOM，
   `check` 出报告；`doctor` 显示官方 CLI 状态。
5. Agent 调用（60s）：在 MCP 客户端里让 Agent 调 check_project，
   基于证据给出修复顺序。
6. 收尾（20s）：CI 门禁退出码、规则可扩展、话题标签。

## 待办 / 风险

- 真实工程字段校准（载荷字段名以本机 `lceda-pro doc format` 为准）。
- 官方活动页原文复核（奖级金额、表单字段、视频平台要求）。
- 许可证确认（暂定 MIT）、仓库名与项目名定稿。
