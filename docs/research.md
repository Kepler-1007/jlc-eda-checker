# 规则与格式核实记录（2026-12-16 查证）

> 官方活动页 https://oshwhub.com/activities/ai-hardware-tool-ecosystem
> 本次抓取失败，以下赛事信息来自公开报道交叉核对，**提交前须以官方页
> 原文复核**；技术格式来自嘉立创EDA官方文档 prodocs.lceda.cn。

## 赛事（多源一致部分）

- 名称：AI驱动硬件开发工具生态热身赛；报名立项及作品提交
  2026-12-03 至 **2027-02-12**；评审公示计划 2027-03-01 至 03-08。
- 两赛道：① AI Agent 赛道（须接入大模型；独立 Agent / Skill / Workflow）
  ② 工具生态赛道（EDA 插件 / CLI / SDK / MCP / 脚本 / 转换器，模型可选）。
- 作品须实质接入嘉立创EDA CLI 接口或 `.eprj3` 工程数据（二选一以上）。
- 35 个名次奖；特等奖 ¥100,000；另有金/银/铜/优胜奖，特等/金/银可获
  嘉立创 Offer 且须本人在 2027 年 5–6 月星火会现场领奖（差旅主办方承担，
  缺席视为放弃）。另有里程碑奖、完赛奖（前 60% 二选一 ¥150 京东E卡 /
  ¥300 SMT 券；达完赛标准 ¥100 彩色 PCB 券，可叠加）。
  ⚠️ 与任务简报「奖金人民币30万共35名额（优胜¥2,500×20起）」不一致：
  报道称奖池合计超百万。**各奖级金额/名额未确认**，以官方页为准。
- 参赛：本人嘉立创账号，每人限报一次、一个项目、一条赛道；赛期内新
  立项原创项目；嘉立创集团员工不得参赛。报名前需装最新版嘉立创EDA
  专业版并按官方练习提示词体验 CLI，再填赛道/项目名/目标提交立项。
- 立项通过后：GitHub 新建**公开**仓库、公开源码、保留真实连续开发记录。
- 提交物：**中文 README、目标验收表、至少 3 个可运行测试案例、复现说明、
  项目演示视频**；用模型的还须可复现运行记录并至少验证一家模型厂商。
  README 与演示视频话题/简介须完整保留 `#嘉立创EDA AI生态热身赛`，
  评审期间仓库与视频须可访问。

来源：AET 电子技术应用 2026-12-11 报道、凤凰网/中关村在线转载稿、
ainrk 英文整理（均转述官方规则）。

## .eprj3 格式（官方文档确认）

- `.eprj3` 是**文件夹化工程**，不是 SQLite/zip：`<工程名>.eprj3` 为工程
  索引与元数据（创建时唯一生成的文件），另有 `sch/<原理图>/<图页>.esch2`、
  `sch/<原理图>/<原理图>.ecfg`（设计规则）、`.evar`（装配变量）、
  `pcb/<PCB>.epcb2`、`panel/<面板>.epan2`。文件名即文档名。
  旧 `.eprj`/`.eprj2` 单文件格式才是 SQLite 数据库。
- `.esch2`/`.epcb2`/`.epan2` 统一行记录格式：
  `{"type":"COMPONENT","id":"<16位小写hex>"}||{载荷}|` + LF（非 CRLF）。
  原理图常见类型 DOCHEAD/META/COMPONENT/ATTR/WIRE/LINE/TEXT；
  PCB 常见 DOCHEAD/META/COMPONENT/ATTR/PAD_NET/NET/POLY/LINE/LAYER/RULE。
- `.esch2` 是多文档串：SYMBOL（图框/器件符号）→ FOOTPRINT → DEVICE →
  BLOB → SCH_PAGE（图页实际内容）；器件库内嵌于文件，无独立工程库。
- `.eprj3` 与编辑器双向同步（保存即落盘、改盘即重读）；官方建议优先经
  CLI/API 操作，直接改文件可能与编辑器竞态——本工具只读，规避此风险。
- **未确认**：各记录载荷的具体字段名（位号/封装/网络等）随版本演进，
  官方要求以本机 `lceda-pro doc format` 查询为准。本工具用中英文键名
  别名防御式提取，真实工程字段校准列为待办（需参赛者本机导出一份
  真实 .eprj3 验证）。

来源：prodocs.lceda.cn《命令行客户端》《简介/文件类型介绍》、
API 参考 fileFormat 属性页（EPRJ2=单文件数据库，EPRJ3=文件夹+多文件）。

## CLI / API / MCP（官方文档确认）

- 桌面客户端 v4.1.70+ 内置命令行客户端：大陆版 `lceda-pro`，
  国际版 `easyeda-pro`，同一 CLI/API/格式。网页版不支持。
- 能力：打开/创建工程与会话管理（`open --path <.eprj/.eprj2/.eprj3/.elib>
  [--headless]`）、`invoke` 在编辑器内执行 JS 调用扩展 API、
  `doc api|external|format` 查询 API 与格式参考、
  `format validate` 校验 eprj3 源码、统一 JSON 信封 `{ok,value,logs,durationMs}`、
  `doctor` 探测端点、`--mcp stdio|http` 作为 MCP server。
- 扩展 API：`eda.*` 命名空间（如 `eda.sch_Document.save()`、
  `eda.sys_Environment.getEditorCurrentVersion()`）；扩展开发用
  easyeda-api-sdk（TypeScript/Node ≥20.5），产物 `.eext`。
- **未确认**：本机未装客户端，以上命令未实测；具体 API 签名须以
  `lceda-pro --help` / `doc api` 为准，不凭记忆编造。
