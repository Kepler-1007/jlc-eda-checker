# jlc-eda-checker — EDA Project Preflight for JLCEDA / EasyEDA Pro

#嘉立创EDA AI生态热身赛 · Tool Ecosystem track (CLI / MCP)

An offline, zero-dependency Python checker that cross-validates a
`.eprj3` folder project (schematic `.esch2` + PCB `.epcb2` line records)
against BOM and pick-and-place CSV exports before you order boards or SMT.

**Why:** most pre-order rework is not DRC failure but *data inconsistency* —
a revised schematic with a stale BOM, missing placements, duplicate
designators, unassigned footprints, single-endpoint nets. Twelve
deterministic rules report each issue with numeric evidence (which
designators, how many, what ratio), a 0–100 health score, and a fix
suggestion, as Markdown / HTML / JSON. The same checks are exposed as an
MCP stdio server (`check_project`, `demo_check`, `list_rules`) so AI agents
can run preflight as a tool and explain risks from structured evidence
instead of guessing.

## Quick start (Python ≥ 3.10, no dependencies)

```bash
PYTHONPATH=src python3 -m jlc_eda_checker demo --case case2-faulty
PYTHONPATH=src python3 -m jlc_eda_checker check /path/to/MyBoard \
    --bom bom.csv --pnp pnp.csv --boards 20 --format md --out report.md
PYTHONPATH=src python3 -m jlc_eda_checker mcp      # MCP stdio server
PYTHONPATH=src python3 -m jlc_eda_checker doctor   # detect official lceda-pro CLI
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Exit code 2 on errors makes it usable as a CI gate (`--fail-on`).

## Sample cases (synthetic, offline)

`case1-clean` passes with 100/100; `case2-faulty` triggers rules R01–R09
(duplicate designator, missing footprint, dangling nets, BOM quantity and
stock errors, …); `case3-mismatch` simulates stale BOM/PnP exports.
Sample part numbers and stock figures are fictional.

## Scope & limits

Read-only: never writes to the project, needs no EDA install or account.
Payload field names evolve between client versions (official docs: query
`lceda-pro doc format` on the installed client), so the parser extracts
fields defensively via English/Chinese key aliases and reports record-type
counts and parse warnings for calibration. This is a preflight aid, not a
replacement for DRC/ERC, simulation, or engineer review. Stock checks use
only the stock column you provide; nothing is fetched online.

MIT license (provisional).
