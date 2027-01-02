# jlc-eda-checker — 嘉立创EDA工程健康检查（投板前预检）

#嘉立创EDA AI生态热身赛 · 工具生态赛道（CLI / MCP）

> English summary: an offline, zero-dependency Python preflight checker for
> JLCEDA / EasyEDA Pro `.eprj3` folder projects. It cross-checks schematic/PCB
> records against BOM and pick-and-place exports (duplicate designators,
> missing footprints, dangling nets, BOM/PnP revision mismatch, stock risk,
> Gerber completeness, …), emits evidence-backed Markdown/HTML/JSON reports
> with a health score, and exposes the same checks as an MCP stdio server so
> AI agents can call it. Full English docs: [README_EN.md](README_EN.md).

## 解决什么问题

投板/下 SMT 前最常见的返工不是 DRC 报错，而是**资料不一致**：原理图改了、
BOM 还是旧版、坐标文件漏器件、位号重复、封装没填、网络只连了一端。
嘉立创EDA专业版的 `.eprj3` 是文件夹化工程（`sch/*.esch2`、`pcb/*.epcb2`
均为 `{"type":...}||{payload}|` 行记录），天然适合脚本与 Git。本工具直接
解析工程目录 + BOM/坐标 CSV/XLSX，在本地离线跑 16 条确定性规则，每条结论都带
**可核验的证据数值**（涉及哪些位号、差多少、占比多少），并给出健康分与
修复建议；同时提供 MCP 接口，让 AI Agent 能把预检作为工具调用、再基于
结构化证据解释风险——规则负责判定，模型负责解释，不让模型猜。

## 快速开始（零依赖，Python ≥3.10）

```bash
# 1) 内置样本一键演示（合成数据，无需嘉立创账号/EDA安装）
PYTHONPATH=src python3 -m jlc_eda_checker demo --case case2-faulty
PYTHONPATH=src python3 -m jlc_eda_checker demo --case case1-clean --format html --out report.html

# 2) 检查真实工程（.eprj3 文件夹；BOM/坐标 CSV/XLSX 可自动发现或显式指定）
PYTHONPATH=src python3 -m jlc_eda_checker check /path/to/MyBoard \
    --bom bom.csv --pnp pnp.csv --boards 20 --format md --out report.md

# 2b) 也可以直接丢一个 zip：里面放 .eprj3 工程文件夹 + BOM + 坐标文件，
#     文件名随便（按表头识别 BOM/坐标，不靠文件名），嵌套 zip 也能解
PYTHONPATH=src python3 -m jlc_eda_checker check /path/to/MyBoard.zip
# 有 error 时退出码为 2，可直接做 CI 门禁：--fail-on error|warning|never

# 3) MCP server（stdio，供 Claude Code / Cursor 等 Agent 调用）
PYTHONPATH=src python3 -m jlc_eda_checker mcp

# 4) 检测官方 CLI 是否已安装（只读探测，不启动编辑器）
PYTHONPATH=src python3 -m jlc_eda_checker doctor
PYTHONPATH=src python3 -m jlc_eda_checker rules
```

也可 `pip install .` 后使用 `jlc-eda-checker` 命令。

## 检查规则（16 条）

| ID | 规则 | 级别 |
|---|---|---|
| R01 | 重复位号 / 无位号器件 | error/warning |
| R02 | 缺封装 | error |
| R03 | 缺值/型号、BOM 缺供应商料号 | warning |
| R04 | 单端/未连接网络 | error |
| R05 | BOM 与工程位号不一致、位号跨行重复 | error |
| R06 | BOM 数量 ≠ 位号数 | error |
| R07 | 坐标文件与 BOM/工程不一致、位号重复、同面坐标重叠/缺失（双面同 XY 不误报） | error/warning |
| R08 | 库存风险（BOM 含库存列时，按投板数核算） | warning |
| R09 | 同料号不同封装 | warning |
| R10 | Gerber 包完整性（铜层/钻孔/丝印/阻焊/板框） | warning |
| R11 | 未命名网络占比过高 | info |
| R12 | 位号序号缺口 | info |
| R13 | BOM 封装与工程封装不一致（旧版 BOM 如 0603/0805 对不上，大小写/分隔符差异不误报） | warning |
| R14 | 坐标文件旋转角缺失或层别不明（-90° 等等效角度不误报） | warning |
| R15 | BOM 料号（MPN/供应商料号）与工程型号不一致（旧版 BOM 换料未同步，大小写/空格差异不误报） | warning |
| R16 | 不贴（DNP）器件仍在 BOM/坐标文件中（DNP/不贴/Add into BOM=false 标记与导出不一致，DNP=false 不误报） | warning |

健康分：100 − 15×error − 5×warning − 1×info（下限 0）。

## 测试案例（≥3 个可运行案例）

内置合成样本（无人机飞控板主题，**非真实工程导出、料号/库存为虚构**），
位于 `examples/`，也可由 `demo --keep` 重新生成：

| 案例 | 内容 | 预期 |
|---|---|---|
| case1-clean | 干净工程，BOM/坐标一致 | PASS，100 分，0 findings |
| case2-faulty | 重复位号、缺封装、单端网络、BOM 数量错、库存为 0 等 | NEEDS_FIXES，命中 R01–R09 |
| case3-mismatch | 工程正常但 BOM/坐标是旧版本 | NEEDS_FIXES，命中 R05/R06/R07 |

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v   # 19 tests
```

## 与嘉立创EDA的接入方式

- **实质接入点**：直接解析官方 `.eprj3` 文件夹工程格式（`.esch2`/`.epcb2`
  行记录），并可与官方 CLI 配合：`doctor` 探测本机 `lceda-pro`
  （专业版桌面客户端 v4.1.70+ 内置，含 `lceda-pro --mcp stdio|http`）。
- 本工具**只读**工程文件，不写回、不启动编辑器、不需要账号登录；
  因此可离线演示、可进 CI。
- 字段名按版本演进：官方文档要求以本机客户端
  `lceda-pro doc format` 查询为准。本解析器采用多别名防御式提取
  （中英文键名），并在报告中给出记录类型计数与解析警告，便于对真实
  工程做字段校准（见 docs/submission.md 的待验证项）。

## 边界声明

本工具是投板前预检，**不替代**嘉立创EDA的 DRC/ERC、电气仿真与工程师
评审；库存判断仅基于用户提供的 BOM 库存列，不联网查询实时库存。

## 目录

```
src/jlc_eda_checker/  parser.py rules.py report.py cli.py mcp_server.py samples.py
examples/             3 个样本工程 + 示例报告
tests/                单元测试
docs/                 submission.md（提交材料草稿） acceptance.md（目标验收表） research.md（规则/格式核实）
```

License: MIT（暂定，提交前由参赛者确认）。
