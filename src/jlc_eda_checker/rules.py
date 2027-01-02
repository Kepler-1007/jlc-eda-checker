"""Deterministic preflight rules. Every finding carries numeric evidence
so an engineer (or an AI agent reading the JSON) can verify it without
trusting the tool. No LLM, no network, no account needed."""
from __future__ import annotations
from collections import Counter, defaultdict
import re
from .model import Project, Finding

RULES = [
    ("R01", "Duplicate designators 重复位号"),
    ("R02", "Missing footprint 缺封装"),
    ("R03", "Missing value / part number 缺值或料号"),
    ("R04", "Single-endpoint / unconnected nets 单端网络"),
    ("R05", "BOM vs design mismatch BOM与工程不一致"),
    ("R06", "BOM quantity mismatch BOM数量不符"),
    ("R07", "Pick-and-place mismatch / duplicate coordinates 坐标文件不一致"),
    ("R08", "Stock risk 库存风险"),
    ("R09", "Same part, different footprints 同料不同封装"),
    ("R10", "Gerber package completeness Gerber包完整性"),
    ("R11", "Unnamed-net ratio 未命名网络占比"),
    ("R12", "Designator sequence gaps 位号序号缺口"),
    ("R13", "BOM footprint vs design footprint BOM封装与工程不一致"),
    ("R14", "PnP rotation / layer sanity 坐标文件旋转角与层别"),
    ("R15", "BOM part number vs design BOM料号与工程型号不一致"),
    ("R16", "DNP part still in BOM/PnP 不贴器件仍在BOM/坐标文件中"),
]

def _refs(items, limit=20):
    items = list(items)
    return items[:limit] + ([f"...+{len(items)-limit} more"] if len(items) > limit else [])

def run_rules(p: Project, boards: int = 1, stock_safety: float = 1.0) -> list[Finding]:
    f: list[Finding] = []
    comps = p.components
    des = [c.designator for c in comps if c.designator]
    des_set = set(des)

    # R01 duplicates
    dup = {d: n for d, n in Counter(des).items() if n > 1}
    if dup:
        f.append(Finding("R01", "error", "Duplicate designators 重复位号",
                         {"duplicates": dup, "duplicate_count": len(dup),
                          "total_components": len(comps)},
                         "Renumber duplicates in the schematic, then re-sync PCB/BOM.",
                         _refs(sorted(dup))))
    blank = sum(1 for c in comps if not c.designator)
    if blank:
        f.append(Finding("R01", "warning", "Components without designator 无位号器件",
                         {"count": blank, "total_components": len(comps)},
                         "Run designator annotation before exporting BOM/PnP."))

    # R02 missing footprint
    miss_fp = [c.designator or c.source for c in comps if not c.footprint]
    if miss_fp:
        f.append(Finding("R02", "error", "Missing footprint 缺封装",
                         {"count": len(miss_fp), "total_components": len(comps),
                          "ratio": round(len(miss_fp) / max(len(comps), 1), 3)},
                         "Assign a footprint; parts without one cannot be placed or assembled.",
                         _refs(miss_fp)))

    # R03 missing value / supplier part
    miss_val = [c.designator for c in comps if not c.value and not c.mpn]
    if miss_val:
        f.append(Finding("R03", "warning", "Missing value/MPN 缺值或型号",
                         {"count": len(miss_val), "total_components": len(comps)},
                         "Fill value or manufacturer part number for purchasing.",
                         _refs(miss_val)))
    if p.bom:
        miss_sp = [r.designators[0] if r.designators else "?" for r in p.bom
                   if not r.supplier_part and not r.mpn]
        if miss_sp:
            f.append(Finding("R03", "warning",
                             "BOM rows without supplier part/MPN BOM缺料号",
                             {"count": len(miss_sp), "bom_rows": len(p.bom)},
                             "Add LCSC/JLC supplier part numbers so SMT can source parts.",
                             _refs(miss_sp)))

    # R04 single-endpoint nets
    single = [n.name for n in p.nets if len(set(n.endpoints)) < 2]
    if single:
        f.append(Finding("R04", "error", "Single-endpoint nets 单端/未连接网络",
                         {"count": len(single), "total_nets": len(p.nets),
                          "nets": _refs(single)},
                         "Check for dangling wires, unconnected pins or typos in net labels.",
                         _refs(single)))

    # R05/R06 BOM consistency
    if p.bom:
        bom_des = [d for r in p.bom for d in r.designators]
        bom_set = set(bom_des)
        only_bom = sorted(bom_set - des_set)
        only_design = sorted(des_set - bom_set)
        if only_bom or only_design:
            f.append(Finding("R05", "error", "BOM vs design mismatch BOM与工程不一致",
                             {"only_in_bom": _refs(only_bom), "only_in_bom_count": len(only_bom),
                              "only_in_design": _refs(only_design),
                              "only_in_design_count": len(only_design),
                              "bom_designators": len(bom_set), "design_designators": len(des_set)},
                             "Re-export BOM from the current design revision.",
                             _refs(only_bom + only_design)))
        dup_bom = {d: n for d, n in Counter(bom_des).items() if n > 1}
        if dup_bom:
            f.append(Finding("R05", "error", "Designator in multiple BOM rows 位号跨BOM行重复",
                             {"duplicates": dup_bom}, "Merge or fix the BOM rows.",
                             _refs(sorted(dup_bom))))
        qty_bad = [{"designators": r.designators, "quantity": r.quantity,
                    "designator_count": len(r.designators)}
                   for r in p.bom if r.quantity is not None
                   and r.designators and r.quantity != len(r.designators)]
        if qty_bad:
            f.append(Finding("R06", "error", "BOM quantity mismatch BOM数量不符",
                             {"rows": qty_bad[:10], "count": len(qty_bad)},
                             "Quantity must equal the number of designators in the row."))

    # R07 PnP consistency
    if p.pnp:
        pnp_set = {c.designator for c in p.pnp}
        ref_set = {d for r in p.bom for d in r.designators} or des_set
        missing = sorted(ref_set - pnp_set)
        extra = sorted(pnp_set - ref_set)
        if missing or extra:
            f.append(Finding("R07", "error", "Pick-and-place mismatch 坐标文件不一致",
                             {"missing_in_pnp": _refs(missing), "missing_count": len(missing),
                              "extra_in_pnp": _refs(extra), "extra_count": len(extra),
                              "pnp_rows": len(p.pnp), "reference_count": len(ref_set)},
                             "Re-export coordinates from the same PCB revision as the BOM.",
                             _refs(missing + extra)))
        dup_pnp = {d: n for d, n in Counter(c.designator for c in p.pnp
                                            if c.designator).items() if n > 1}
        if dup_pnp:
            f.append(Finding("R07", "error",
                             "Duplicate designators in PnP 坐标文件位号重复",
                             {"duplicates": dup_pnp, "duplicate_count": len(dup_pnp),
                              "pnp_rows": len(p.pnp)},
                             "Each designator must appear once; duplicates make SMT "
                             "placement ambiguous. Re-export the coordinate file.",
                             _refs(sorted(dup_pnp))))
        # Same XY on opposite sides is legitimate double-sided assembly,
        # so coordinates only collide within the same layer.
        def _side(layer: str) -> str:
            s = layer.strip().lower()
            if s in ("top", "t", "顶层", "正面"):
                return "top"
            if s in ("bottom", "b", "底层", "背面", "反面"):
                return "bottom"
            return s
        coords = Counter((round(c.x, 3), round(c.y, 3), _side(c.layer))
                         for c in p.pnp if c.x is not None and c.y is not None)
        dup_xy = {f"{x},{y}@{side or 'unspecified'}": n
                  for (x, y, side), n in coords.items() if n > 1}
        if dup_xy:
            f.append(Finding("R07", "warning", "Duplicate placement coordinates 坐标重叠",
                             {"coordinates": dup_xy, "count": len(dup_xy)},
                             "Two parts at identical XY on the same side usually "
                             "means a placement mistake."))
        no_xy = [c.designator for c in p.pnp if c.x is None or c.y is None]
        if no_xy:
            f.append(Finding("R07", "warning", "PnP rows without coordinates 坐标缺失",
                             {"count": len(no_xy)}, "Check the coordinate export units/columns.",
                             _refs(no_xy)))

    # R08 stock risk (only when the BOM carries a stock column)
    risky = []
    for r in p.bom:
        if r.stock is None:
            continue
        need = (r.quantity or len(r.designators)) * boards
        if r.stock < need * stock_safety:
            risky.append({"designators": r.designators, "supplier_part": r.supplier_part,
                          "stock": r.stock, "needed": need, "boards": boards,
                          "shortage": need - r.stock})
    if risky:
        f.append(Finding("R08", "warning", "Stock risk 库存不足风险",
                         {"rows": risky[:10], "count": len(risky), "boards": boards},
                         "Consider alternates or a larger safety margin before ordering."))

    # R09 same MPN/value, different footprints
    groups: dict[str, set[str]] = defaultdict(set)
    members: dict[str, list[str]] = defaultdict(list)
    for c in comps:
        key = (c.mpn or c.supplier_part or "").strip().upper()
        if key and c.footprint:
            groups[key].add(c.footprint)
            members[key].append(c.designator)
    mixed = {k: sorted(v) for k, v in groups.items() if len(v) > 1}
    if mixed:
        f.append(Finding("R09", "warning", "Same part, different footprints 同料不同封装",
                         {"parts": mixed, "count": len(mixed),
                          "designators": {k: members[k] for k in mixed}},
                         "Verify the footprint variant is intentional (e.g. hand-solder)."))

    # R10 Gerber completeness
    if p.gerber_files:
        names = " ".join(p.gerber_files).lower()
        checks = {
            "top_copper": bool(re.search(r"gtl|top.*copper|f_cu", names)),
            "bottom_copper": bool(re.search(r"gbl|bottom.*copper|b_cu", names)),
            "drill": bool(re.search(r"\.(drl|xln|nc)\b|drill", names)),
            "silkscreen": bool(re.search(r"gto|gbo|silk", names)),
            "solder_mask": bool(re.search(r"gts|gbs|mask", names)),
            "board_outline": bool(re.search(r"gko|gm1|outline|edge", names)),
        }
        missing = [k for k, ok in checks.items() if not ok]
        if missing:
            f.append(Finding("R10", "warning", "Gerber package incomplete Gerber包不完整",
                             {"missing": missing, "present": checks,
                              "file_count": len(p.gerber_files), "files": p.gerber_files[:30]},
                             "Re-export the full Gerber set including drill and outline."))

    # R11 unnamed nets
    if p.nets:
        unnamed = [n.name for n in p.nets
                   if re.fullmatch(r"(net|unnamed|nc)[-_]?\d*", n.name, re.I)]
        ratio = len(unnamed) / len(p.nets)
        if ratio > 0.3 and len(p.nets) >= 10:
            f.append(Finding("R11", "info", "Many unnamed nets 未命名网络占比高",
                             {"unnamed": len(unnamed), "total_nets": len(p.nets),
                              "ratio": round(ratio, 3)},
                             "Naming power/key signal nets makes review and debugging easier."))

    # R12 sequence gaps
    by_prefix: dict[str, list[int]] = defaultdict(list)
    for d in des_set:
        m = re.fullmatch(r"([A-Za-z]{1,4})(\d+)", d)
        if m:
            by_prefix[m.group(1).upper()].append(int(m.group(2)))
    gaps = {}
    for prefix, nums in by_prefix.items():
        if len(nums) >= 4:
            missing = sorted(set(range(min(nums), max(nums) + 1)) - set(nums))
            if missing:
                gaps[prefix] = [f"{prefix}{n}" for n in missing]
    if gaps:
        f.append(Finding("R12", "info", "Designator sequence gaps 位号序号缺口",
                         {"gaps": gaps, "gap_count": sum(len(v) for v in gaps.values())},
                         "Gaps are harmless but often reveal deleted parts not synced to BOM."))

    # R13 BOM footprint vs design footprint. A stale BOM can carry the
    # right designators and quantities yet the wrong package (0603 vs
    # 0805), which R05/R06 cannot see and SMT only finds at placement.
    # Compare after folding case and separators so "R-0603" vs "R_0603"
    # naming variants do not false-alarm; skip empty footprints (R02/R03
    # cover those) and the parser's synthetic "device:<uuid>" identity,
    # which is not a package name a BOM could ever match.
    def _norm_fp(fp: str) -> str:
        return re.sub(r"[\s\-_]+", "", fp.strip().upper())
    design_fp = {}
    for c in comps:
        if c.designator and c.footprint \
                and not c.footprint.startswith("device:"):
            design_fp.setdefault(c.designator, c.footprint)
    fp_mismatch = []
    for r in p.bom:
        if not r.footprint:
            continue
        for d in r.designators:
            dfp = design_fp.get(d)
            if dfp and _norm_fp(dfp) != _norm_fp(r.footprint):
                fp_mismatch.append({"designator": d, "design_footprint": dfp,
                                    "bom_footprint": r.footprint})
    if fp_mismatch:
        f.append(Finding("R13", "warning",
                         "BOM footprint vs design footprint BOM封装与工程不一致",
                         {"mismatches": fp_mismatch[:20],
                          "count": len(fp_mismatch),
                          "bom_rows": len(p.bom)},
                         "Re-export the BOM from the current revision, or fix "
                         "the package in the design; SMT will order/place "
                         "the BOM package, not the design one.",
                         _refs(m["designator"] for m in fp_mismatch)))

    # R14 PnP rotation / layer sanity. R07 checks that every designator
    # is present once with coordinates, but a coordinate file exported
    # without the rotation or layer columns still passes R07 while SMT
    # would place polarized parts (diodes, ICs, connectors) at a guessed
    # orientation or on the wrong side. Equivalent angles (-90 vs 270)
    # are legitimate, so only a missing rotation and a missing or
    # unrecognized layer value are flagged, never the angle itself.
    if p.pnp:
        known_layers = {"top", "bottom", "t", "b", "toplayer", "bottomlayer",
                        "topside", "bottomside", "顶层", "底层", "正面",
                        "背面", "反面"}
        no_rotation = [c.designator for c in p.pnp if c.rotation is None]
        bad_layer = [{"designator": c.designator, "layer": c.layer}
                     for c in p.pnp
                     if re.sub(r"[\s\-_]+", "", c.layer.strip().lower())
                     not in known_layers]
        if no_rotation or bad_layer:
            f.append(Finding("R14", "warning",
                             "PnP rotation/layer missing or unknown "
                             "坐标文件旋转角缺失或层别不明",
                             {"missing_rotation": _refs(no_rotation),
                              "missing_rotation_count": len(no_rotation),
                              "bad_layer": bad_layer[:20],
                              "bad_layer_count": len(bad_layer),
                              "pnp_rows": len(p.pnp)},
                             "Re-export coordinates with rotation and layer "
                             "columns; without them SMT orientation/side is "
                             "a guess, especially for polarized parts.",
                             _refs(no_rotation
                                   + [b["designator"] for b in bad_layer])))

    # R15 BOM part number vs design. R13 catches a stale BOM carrying
    # the wrong package; the same stale BOM can also carry the previous
    # part (value/MPN changed in the schematic, BOM never re-exported)
    # while designators, quantities and even footprint still match, so
    # SMT would order and place the old part. Compare MPN and supplier
    # part only when both sides carry one (R03 covers missing values),
    # folding case and whitespace but NOT separators: "AMS1117-3.3" vs
    # "AMS1117-5.0" or a suffix variant is a real part change.
    def _norm_part(s: str) -> str:
        return re.sub(r"\s+", "", s.strip().upper())
    design_part = {}
    for c in comps:
        if c.designator:
            design_part.setdefault(c.designator, c)
    part_mismatch = []
    for r in p.bom:
        for d in r.designators:
            dc = design_part.get(d)
            if dc is None:
                continue
            for field_name, design_val, bom_val in (
                    ("mpn", dc.mpn, r.mpn),
                    ("supplier_part", dc.supplier_part, r.supplier_part)):
                if design_val and bom_val \
                        and _norm_part(design_val) != _norm_part(bom_val):
                    part_mismatch.append(
                        {"designator": d, "field": field_name,
                         "design_value": design_val, "bom_value": bom_val})
    if part_mismatch:
        f.append(Finding("R15", "warning",
                         "BOM part number vs design BOM料号与工程型号不一致",
                         {"mismatches": part_mismatch[:20],
                          "count": len(part_mismatch),
                          "bom_rows": len(p.bom)},
                         "Re-export the BOM from the current revision, or "
                         "confirm the substitution is intentional; SMT "
                         "orders the BOM part number, not the schematic one.",
                         _refs(m["designator"] for m in part_mismatch)))

    # R16 DNP part still in BOM/PnP. A part marked do-not-populate in
    # the design (DNP / 不贴 / excluded from BOM) is a deliberate
    # no-fit: it may sit in the schematic and on the PCB, but it must
    # not reach the BOM or the coordinate file, or SMT will order and
    # place a part the design says to leave off (a classic debug /
    # variant mistake). Markers are read defensively from component
    # attrs (payload keys and ATTR records, English + Chinese aliases);
    # an explicit false value ("DNP=false", "Add into BOM=yes") is
    # not a no-fit. DNP alone is legitimate, so only flag a marked
    # part that still appears in the BOM and/or PnP export.
    def _norm_key(k: str) -> str:
        return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", str(k).lower())
    dnp_keys = {"dnp", "donotpopulate", "donotplace", "donotfit",
                "excludefrombom", "excludedfrombom",
                "excludefromassembly", "不贴", "不装配", "不焊接"}
    bom_include_keys = {"addintobom", "includeinbom", "inbom",
                        "加入bom", "进bom"}
    truthy = {"true", "yes", "y", "1", "是", "dnp", "不贴"}
    falsy = {"false", "no", "n", "0", "否", ""}
    bom_des_set = {d for r in p.bom for d in r.designators}
    pnp_des_set = {c.designator for c in p.pnp if c.designator}
    dnp_hits = []
    seen_dnp = set()
    for c in comps:
        if not c.designator or c.designator in seen_dnp:
            continue
        marker = ""
        for k, v in (c.attrs or {}).items():
            nk, nv = _norm_key(k), str(v).strip().lower()
            if nk in dnp_keys and nv in truthy:
                marker = f"{k}={v}"
                break
            if nk in bom_include_keys and nv in falsy and nv != "":
                marker = f"{k}={v}"
                break
        if marker and (c.designator in bom_des_set
                       or c.designator in pnp_des_set):
            seen_dnp.add(c.designator)
            dnp_hits.append({"designator": c.designator, "marker": marker,
                             "in_bom": c.designator in bom_des_set,
                             "in_pnp": c.designator in pnp_des_set})
    if dnp_hits:
        f.append(Finding("R16", "warning",
                         "DNP part still in BOM/PnP "
                         "不贴器件仍在BOM/坐标文件中",
                         {"parts": dnp_hits[:20], "count": len(dnp_hits),
                          "bom_rows": len(p.bom), "pnp_rows": len(p.pnp)},
                         "Remove the no-fit parts from the BOM/coordinate "
                         "export, or clear the DNP marker if they should "
                         "be fitted; SMT places whatever the BOM/PnP says.",
                         _refs(h["designator"] for h in dnp_hits)))

    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(f, key=lambda x: (order[x.severity], x.rule_id))

def health_score(findings: list[Finding]) -> int:
    score = 100
    for x in findings:
        score -= {"error": 15, "warning": 5, "info": 1}[x.severity]
    return max(score, 0)
