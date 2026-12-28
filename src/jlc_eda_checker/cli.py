from __future__ import annotations
import argparse, json, shutil, sys, tempfile
from pathlib import Path
from .parser import load_project
from .rules import run_rules, RULES, health_score
from .report import to_json, to_markdown, to_html, result_dict
from .samples import CASES, materialize
from . import mcp_server

def _emit(p, findings, fmt: str, out: str | None) -> None:
    text = {"json": to_json, "md": to_markdown, "html": to_html}[fmt](p, findings)
    if out:
        Path(out).write_text(text, encoding="utf-8")
        print(f"report written: {out}")
    else:
        print(text)

def _summary_line(p, findings) -> None:
    r = result_dict(p, findings)
    print(f"[{r['verdict']}] health={r['health_score']}/100 "
          f"errors={r['counts']['error']} warnings={r['counts']['warning']} "
          f"info={r['counts']['info']} components={r['project']['components']} "
          f"nets={r['project']['nets']}", file=sys.stderr)
    for x in findings:
        print(f"  {x.severity.upper():7s} [{x.rule_id}] {x.title} "
              f"evidence={json.dumps(x.evidence, ensure_ascii=False)[:220]}",
              file=sys.stderr)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jlc-eda-checker",
        description="Offline EDA project preflight checker for JLCEDA/EasyEDA Pro "
                    ".eprj3 projects + BOM/PnP. 嘉立创EDA工程健康检查工具。")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("demo", help="run a built-in synthetic sample case")
    d.add_argument("--case", default="case2-faulty", choices=sorted(CASES))
    d.add_argument("--format", default="md", choices=["md", "html", "json"])
    d.add_argument("--out")
    d.add_argument("--keep", help="keep materialized sample under this directory")

    c = sub.add_parser("check", help="check a real .eprj3 folder project or a .zip containing one plus BOM/coordinate exports (found by header, any filename)")
    c.add_argument("path")
    c.add_argument("--bom"); c.add_argument("--pnp"); c.add_argument("--gerber")
    c.add_argument("--boards", type=int, default=1, help="boards to build (stock check)")
    c.add_argument("--format", default="md", choices=["md", "html", "json"])
    c.add_argument("--out")
    c.add_argument("--fail-on", default="error", choices=["error", "warning", "never"],
                   help="exit 2 when findings at/above this severity exist (CI gate)")

    sub.add_parser("rules", help="list check rules")
    sub.add_parser("doctor", help="detect official lceda-pro/easyeda-pro CLI (read-only)")
    sub.add_parser("mcp", help="serve MCP over stdio for AI agents")

    args = ap.parse_args(argv)
    if args.cmd == "rules":
        for rid, title in RULES:
            print(f"{rid}  {title}")
        return 0
    if args.cmd == "doctor":
        found = {name: shutil.which(name) for name in ("lceda-pro", "easyeda-pro")}
        print(json.dumps({"official_cli": found,
                          "note": "Official CLI is built into JLCEDA/EasyEDA Pro "
                                  "desktop v4.1.70+ (`lceda-pro doctor`, "
                                  "`lceda-pro --mcp stdio`). This checker itself "
                                  "needs no EDA install and no account."},
                         ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "mcp":
        mcp_server.serve()
        return 0
    if args.cmd == "demo":
        print(f"case: {args.case} — {CASES[args.case][0]}", file=sys.stderr)
        if args.keep:
            proj = materialize(args.case, Path(args.keep))
            p = load_project(proj)
            findings = run_rules(p)
            _summary_line(p, findings); _emit(p, findings, args.format, args.out)
        else:
            with tempfile.TemporaryDirectory() as td:
                proj = materialize(args.case, Path(td))
                p = load_project(proj)
                findings = run_rules(p)
                _summary_line(p, findings); _emit(p, findings, args.format, args.out)
        return 0
    # check
    try:
        p = load_project(args.path, bom=args.bom, pnp=args.pnp, gerber_dir=args.gerber)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    findings = run_rules(p, boards=args.boards)
    _summary_line(p, findings)
    _emit(p, findings, args.format, args.out)
    if args.fail_on != "never":
        bad = {"error"} if args.fail_on == "error" else {"error", "warning"}
        if any(x.severity in bad for x in findings):
            return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
