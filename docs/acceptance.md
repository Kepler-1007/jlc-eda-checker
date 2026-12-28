# 目标验收表（草稿，立项时与官方表单对齐）

| # | 目标 | 验收方式 | 状态 |
|---|---|---|---|
| 1 | 解析 .eprj3 文件夹工程（esch2/epcb2 行记录） | demo/check 样本工程，输出器件/网络/记录类型计数 | ✅ MVP |
| 2 | ≥5 条带证据数值的检查规则 | `rules` 列出 12 条；报告每条含 evidence | ✅ MVP |
| 3 | BOM/坐标 CSV/XLSX 一致性核查（中英文表头；2026-12-16 已用真实工作区 BOM_LED.xlsx 校准：英文表头、Name 作值、稀疏空单元格） | case2/case3 命中 R05–R07 | ✅ MVP |
| 4 | Markdown/HTML/JSON 报告 + 健康分 | `--format md/html/json`，examples 有示例 | ✅ MVP |
| 5 | MCP stdio server 供 Agent 调用 | initialize/tools/list/tools/call 实测 | ✅ MVP |
| 6 | ≥3 个可运行测试案例 + 单元测试 | examples 三案例；unittest 11 项全过 | ✅ MVP |
| 7 | CI 门禁退出码 | check 有 error 返回 2 | ✅ MVP |
| 8 | 真实嘉立创EDA工程字段校准 | 2026-12-16 用真实工程 TI单面（.eprj3+BOM.xlsx+坐标.csv 打包）校准：UTF-16 坐标、zip 按表头识别 BOM/坐标、图框/电源符号剔除、partId 提型号、Device 兜底封装、NET/PAD_NET 壳 id 还原网络与端点；结果 9 器件/6 网络/健康分 100，unittest 14 项全过 | ✅ 已校准 |
| 9 | 与官方 CLI 联动（doctor 实测/导出 BOM） | 装专业版后 `lceda-pro doctor` + 练习提示词 | ⏳ 待参赛者本机 |
| 10 | 演示视频 + 公开仓库 + 话题标签 | 按提交清单发布并保留 #嘉立创EDA AI生态热身赛 | ⏳ 待参赛者 |
