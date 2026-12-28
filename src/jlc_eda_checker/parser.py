"""Parsers for JLCEDA / EasyEDA Pro projects and manufacturing exports.

Verified format facts (official prodocs, 2026-12):
- .eprj3 is a *folder* project: <name>.eprj3 index + sch/<sch>/<page>.esch2,
  sch/<sch>/<sch>.ecfg/.evar, pcb/<pcb>.epcb2, panel/<panel>.epan2.
  (The old .eprj/.eprj2 single-file format is SQLite; .eprj3 is not.)
- .esch2/.epcb2/.epan2 are line records: {"type":...,"id":...}||{payload}|
  with LF line endings. Common types: DOCHEAD META COMPONENT ATTR WIRE
  (schematic) and DOCHEAD META COMPONENT ATTR PAD_NET NET POLY LINE LAYER
  RULE (PCB). An .esch2 embeds SYMBOL/FOOTPRINT/DEVICE/BLOB documents
  before the SCH_PAGE document.

Exact payload field names are version-bound: the official docs tell users
to query the installed client (`lceda-pro doc format`). This parser is
therefore defensive: it searches payloads recursively for a set of known
key aliases (English + Chinese) instead of assuming one schema, and it
never writes to the project.
"""
from __future__ import annotations
import csv, json, re, tempfile, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable
from .model import Component, Net, BomRow, Project

ALIASES = {
    "designator": ["designator", "reference", "refdes", "ref", "位号", "编号"],
    "footprint": ["footprint", "package", "footprintname", "封装", "封装名称"],
    "value": ["value", "comment", "val", "值", "参数", "规格"],
    "mpn": ["mpn", "manufacturerpart", "manufacturerpartnumber", "partnumber",
            "型号", "制造商型号", "器件型号"],
    "supplier_part": ["supplierpart", "supplierpartnumber", "lcsc", "lcscpart",
                      "jlcpart", "供应商料号", "立创料号", "商品编号", "料号"],
    "name": ["name", "partname", "devicename", "名称", "器件名称"],
    "net": ["net", "netname", "network", "padnet", "网络", "网络名称"],
    "pin": ["pin", "pinnumber", "pinname", "引脚"],
    "x": ["x", "midx", "centerx", "posx"],
    "y": ["y", "midy", "centery", "posy"],
    "rotation": ["rotation", "rotate", "angle", "旋转"],
    "layer": ["layer", "side", "层"],
}
# ATTR keys that map onto component fields
ATTR_KEYS = {a: f for f, names in ALIASES.items() for a in names}

def _norm(k: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", str(k).lower())

def _walk(obj: Any) -> Iterable[tuple[str, Any]]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield _norm(k), v
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)

def _pick(payload: Any, field_name: str) -> str:
    wanted = {_norm(a) for a in ALIASES[field_name]}
    for k, v in _walk(payload):
        if k in wanted and isinstance(v, (str, int, float)) and str(v).strip():
            return str(v).strip()
    return ""

def _pick_num(payload: Any, field_name: str) -> float | None:
    s = _pick(payload, field_name)
    if not s:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None

def parse_record_line(line: str) -> tuple[dict, Any] | None:
    line = line.rstrip("\r\n")
    if not line.strip():
        return None
    if line.endswith("|"):
        line = line[:-1]
    if "||" in line:
        shell_s, payload_s = line.split("||", 1)
    else:
        shell_s, payload_s = line, ""
    try:
        shell = json.loads(shell_s)
    except json.JSONDecodeError:
        return None
    payload: Any = {}
    if payload_s.strip():
        try:
            payload = json.loads(payload_s)
        except json.JSONDecodeError:
            payload = {"_raw": payload_s}
    return shell, payload

def _is_designator(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z]{1,4}\d+[A-Za-z]?", s or ""))

def _shell_id_parts(shell: dict) -> list[str]:
    """Real JLCEDA records hide identity in the shell id, e.g.
    NET id='["NET","GND"]', PAD_NET id='["PAD_NET","e0","2","e7"]'
    (component record id, pin, pad id) — calibrated 2026-12-16
    against a real TI单面 .eprj3 export, where payloads carry neither
    the net name (NET) nor the endpoint (PAD_NET)."""
    raw = shell.get("id", "")
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        parsed = json.loads(str(raw))
    except (json.JSONDecodeError, ValueError):
        return []
    return [str(x) for x in parsed] if isinstance(parsed, list) else []

def parse_source_file(path: Path, project: Project) -> None:
    doc_type = ""
    pending_attrs: list[tuple[str, str, str]] = []  # parent_id, key, value
    pending_endpoints: list[tuple[str, str, str]] = []  # net, comp_id, pin
    by_id: dict[str, Component] = {}
    file_components: list[Component] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        project.parse_warnings.append(f"cannot read {path}: {e}")
        return
    for lineno, line in enumerate(text.splitlines(), 1):
        rec = parse_record_line(line)
        if rec is None:
            if line.strip():
                project.parse_warnings.append(f"{path.name}:{lineno}: unparsable record")
            continue
        shell, payload = rec
        rtype = str(shell.get("type", "")).upper()
        project.record_counts[rtype] = project.record_counts.get(rtype, 0) + 1
        if rtype == "DOCHEAD":
            doc_type = _pick(payload, "name") or str(
                payload.get("docType", "") if isinstance(payload, dict) else "")
            if isinstance(payload, dict):
                doc_type = str(payload.get("docType") or payload.get("doctype") or doc_type)
            continue
        # Skip embedded library documents: only placed content counts.
        if doc_type.upper() in {"SYMBOL", "FOOTPRINT", "DEVICE", "BLOB"}:
            continue
        if rtype == "COMPONENT":
            # Schematic payloads carry partId="<MPN>.<part>" for real
            # parts (e.g. TPS61099YFFR.1) and partId="pid<hex>" for
            # title-block / netport symbols (real TI单面 export).
            part_id = str(payload.get("partId", "")) if isinstance(payload, dict) else ""
            mpn = _pick(payload, "mpn")
            if not mpn and part_id and not part_id.startswith("pid"):
                mpn = re.sub(r"\.\d+$", "", part_id)
            comp = Component(
                designator=_pick(payload, "designator"),
                value=_pick(payload, "value") or _pick(payload, "name"),
                footprint=_pick(payload, "footprint"),
                mpn=mpn,
                supplier_part=_pick(payload, "supplier_part"),
                source=f"{path.name}:{lineno}",
                record_id=str(shell.get("id", "")),
                x=_pick_num(payload, "x"), y=_pick_num(payload, "y"),
                rotation=_pick_num(payload, "rotation"),
                layer=_pick(payload, "layer"),
                attrs=payload if isinstance(payload, dict) else {},
            )
            if part_id:
                comp.attrs["_partId"] = part_id
            project.components.append(comp)
            file_components.append(comp)
            if comp.record_id:
                by_id[comp.record_id] = comp
        elif rtype == "ATTR" and isinstance(payload, dict):
            key = str(payload.get("key") or payload.get("name") or payload.get("attrName") or "")
            val = str(payload.get("value") or payload.get("val") or "")
            parent = str(payload.get("parentId") or payload.get("componentId")
                         or payload.get("ownerId") or payload.get("parent") or "")
            if key and val:
                pending_attrs.append((parent, key, val))
        elif rtype in {"NET", "PAD_NET", "WIRE"}:
            id_parts = _shell_id_parts(shell)
            name = _pick(payload, "net") or (str(payload.get("name", ""))
                                             if isinstance(payload, dict) else "")
            if not name and rtype == "NET" and len(id_parts) >= 2:
                name = id_parts[1]
            if not name:
                continue
            if rtype == "PAD_NET" and len(id_parts) >= 3:
                pending_endpoints.append((name, id_parts[1], id_parts[2]))
            des = _pick(payload, "designator")
            pin = _pick(payload, "pin")
            endpoint = f"{des}.{pin}" if des and pin else (des or pin)
            existing = next((n for n in project.nets if n.name == name), None)
            if existing is None:
                existing = Net(name=name, source=f"{path.name}:{lineno}")
                project.nets.append(existing)
            if endpoint and endpoint not in existing.endpoints:
                existing.endpoints.append(endpoint)
            # PAD_NET payloads may carry a list of pads
            if isinstance(payload, dict):
                for k, v in _walk(payload):
                    if k in {"pads", "endpoints", "pins"} and isinstance(v, list):
                        for item in v:
                            ep = item if isinstance(item, str) else (
                                f"{_pick(item,'designator')}.{_pick(item,'pin')}".strip("."))
                            if ep and ep not in existing.endpoints:
                                existing.endpoints.append(ep)
    # Merge ATTR records onto components (by parent id, else by designator value)
    for parent, key, val in pending_attrs:
        field_name = ATTR_KEYS.get(_norm(key))
        target = by_id.get(parent)
        if target is None and field_name == "designator":
            continue
        if target is not None and field_name and hasattr(target, field_name):
            if not getattr(target, field_name):
                setattr(target, field_name, val)
        elif target is not None:
            target.attrs[key] = val
    # Drop non-part schematic symbols: the title block (Page Size /
    # Title Block attrs) and netport/power symbols (Relevance attr,
    # partId pid<hex>) are COMPONENT records with no designator, and
    # counting them inflates the component total and fakes R01/R02/R03
    # findings (real TI单面: 4 such symbols among 13 records, 9 parts).
    def _is_symbol(c: Component) -> bool:
        if c.designator:
            return False
        keys = {str(k) for k in c.attrs}
        return bool(keys & {"Page Size", "Title Block", "Relevance"}) or \
            str(c.attrs.get("_partId", "")).startswith("pid")
    symbols = {id(c) for c in file_components if _is_symbol(c)}
    if symbols:
        project.components = [c for c in project.components
                              if id(c) not in symbols]
    for c in file_components:
        if id(c) in symbols:
            continue
        # Some placed parts carry no Footprint ATTR but do carry a
        # Device ATTR (library device binding symbol+footprint, e.g.
        # C1/D1 in TI单面); treat the device id as the footprint
        # identity instead of reporting a missing footprint.
        if not c.footprint and c.attrs.get("Device"):
            c.footprint = f"device:{c.attrs['Device']}"
    # Resolve PAD_NET endpoints now that designators are merged.
    for net_name, comp_id, pin in pending_endpoints:
        comp = by_id.get(comp_id)
        endpoint = f"{comp.designator}.{pin}" if comp and comp.designator \
            else f"{comp_id}.{pin}"
        net = next((n for n in project.nets if n.name == net_name), None)
        if net is not None and endpoint not in net.endpoints:
            net.endpoints.append(endpoint)

def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    raw = path.read_bytes()
    # JLCEDA desktop coordinate export is UTF-16LE TSV with quoted fields
    # (calibrated 2026-12-16 against a real TI单面 export); without BOM
    # detection it decodes as NUL-filled garbage and every PnP row mismatches.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
        sample = text[:4096]
        delim = "\t" if sample.count("\t") > sample.count(",") else ","
        reader = csv.DictReader(text.splitlines(), delimiter=delim)
        return [{(k or "").strip().strip('"'): (v or "").strip().strip('"')
                 for k, v in row.items() if k} for row in reader]
    for enc in ("utf-8-sig", "gb18030", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    sample = text[:4096]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.DictReader(text.splitlines(), delimiter=delim)
    rows = []
    for row in reader:
        rows.append({(k or "").strip(): (v or "").strip() for k, v in row.items() if k})
    return rows

_XLSX_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}

def _read_xlsx_rows(path: Path) -> list[dict[str, str]]:
    """Zero-dependency .xlsx reader (first worksheet).

    Calibrated 2026-12-16 against a real JLCEDA workspace BOM download
    (BOM_LED.xlsx): headers ID/Name/Designator/Footprint/Quantity/
    Manufacturer Part/Manufacturer/Supplier/Supplier Part, shared strings,
    sparse empty cells. The workspace export is .xlsx, not CSV, so a
    CSV-only reader silently returned zero BOM rows.
    """
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _XLSX_NS):
                shared.append("".join(t.text or "" for t in si.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
        sheet_name = "xl/worksheets/sheet1.xml"
        if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            targets = {rel.get("Id"): rel.get("Target", "") for rel in rels}
            first = wb.find("m:sheets/m:sheet", _XLSX_NS)
            if first is not None:
                target = targets.get(first.get(
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"), "")
                if target:
                    sheet_name = target.lstrip("/") if target.startswith("xl/") \
                        else "xl/" + target.lstrip("/")
        root = ET.fromstring(z.read(sheet_name))
    table: list[list[str]] = []
    for row in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", _XLSX_NS):
            ref = c.get("r", "")
            m = re.match(r"([A-Z]+)", ref)
            col = 0
            if m:
                for ch in m.group(1):
                    col = col * 26 + (ord(ch) - 64)
                col -= 1
            else:
                col = len(cells)
            v = c.find("m:v", _XLSX_NS)
            inline = c.find("m:is", _XLSX_NS)
            if c.get("t") == "s" and v is not None and v.text is not None:
                val = shared[int(float(v.text))] if int(float(v.text)) < len(shared) else ""
            elif inline is not None:
                val = "".join(t.text or "" for t in inline.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
            elif v is not None and v.text is not None:
                val = v.text
                if re.fullmatch(r"-?\d+\.0+", val):
                    val = val.split(".")[0]
            else:
                val = ""
            cells[col] = val.strip()
        if cells:
            table.append([cells.get(i, "") for i in range(max(cells) + 1)])
    if not table:
        return []
    header = table[0]
    return [{header[i].strip(): (row[i] if i < len(row) else "")
             for i in range(len(header)) if header[i].strip()}
            for row in table[1:] if any(row)]

def _read_table_rows(path: Path) -> list[dict[str, str]]:
    if path.suffix.lower() == ".xlsx":
        return _read_xlsx_rows(path)
    return _read_csv_rows(path)

def _col(row: dict[str, str], names: list[str]) -> str:
    normed = {_norm(k): v for k, v in row.items()}
    for n in names:
        if _norm(n) in normed and normed[_norm(n)]:
            return normed[_norm(n)]
    return ""

def split_designators(s: str) -> list[str]:
    parts = re.split(r"[,;，；\s]+", s.strip())
    out: list[str] = []
    for p in parts:
        m = re.fullmatch(r"([A-Za-z]{1,4})(\d+)-([A-Za-z]{1,4})?(\d+)", p)
        if m and (m.group(3) in (None, m.group(1))):  # R1-R4 range
            out += [f"{m.group(1)}{i}" for i in range(int(m.group(2)), int(m.group(4)) + 1)]
        elif p:
            out.append(p)
    return out

def parse_bom(path: Path) -> list[BomRow]:
    rows = []
    for row in _read_table_rows(path):
        des = split_designators(_col(row, ALIASES["designator"] + ["designators", "位号列表"]))
        qty_s = _col(row, ["quantity", "qty", "数量", "用量"])
        stock_s = _col(row, ["stock", "inventory", "库存", "库存数量"])
        def _int(s: str) -> int | None:
            m = re.search(r"-?\d+", s.replace(",", ""))
            return int(m.group()) if m else None
        if not des and not qty_s:
            continue
        rows.append(BomRow(
            designators=des, quantity=_int(qty_s),
            value=_col(row, ALIASES["value"]) or _col(row, ALIASES["name"]),
            footprint=_col(row, ALIASES["footprint"]), mpn=_col(row, ALIASES["mpn"]), supplier_part=_col(row, ALIASES["supplier_part"]),
            stock=_int(stock_s), raw=row))
    return rows

def parse_pnp(path: Path) -> list[Component]:
    out = []
    for row in _read_table_rows(path):
        des = _col(row, ALIASES["designator"])
        if not des:
            continue
        def _f(names: list[str]) -> float | None:
            s = _col(row, names)
            m = re.search(r"-?\d+(?:\.\d+)?", s)
            return float(m.group()) if m else None
        out.append(Component(
            designator=des, value=_col(row, ALIASES["value"]),
            footprint=_col(row, ALIASES["footprint"]), source=path.name,
            x=_f(["mid x", "center x", "x", "posx"]), y=_f(["mid y", "center y", "y", "posy"]),
            rotation=_f(ALIASES["rotation"]), layer=_col(row, ALIASES["layer"])))
    return out


def classify_table(path: Path) -> str | None:
    """Classify a CSV/XLSX export as "bom" or "pnp" from its headers.

    Real exports arrive with whatever filename the client chose
    (物料清单.xlsx, CPL.csv, PickAndPlace_*.csv, ...), so filename
    hints alone miss them and the BOM/PnP rules silently never run.
    Headers are decisive: a BOM has a quantity column, a coordinate
    file has X/Y (and usually rotation/layer) and no quantity.
    """
    try:
        rows = _read_table_rows(path)
    except Exception:
        return None
    if not rows:
        return None
    headers = [_norm(k) for k in rows[0].keys()]
    joined = " ".join(headers)
    has_designator = any(any(_norm(a) == h for a in ALIASES["designator"])
                         for h in headers)
    if not has_designator:
        return None
    has_qty = any(h in {"quantity", "qty", "数量", "用量"} for h in headers)
    has_xy = (any(k in joined for k in ("midx", "centerx", "posx", "坐标x"))
              and any(k in joined for k in ("midy", "centery", "posy", "坐标y")))
    if has_xy and not has_qty:
        return "pnp"
    if has_qty:
        return "bom"
    if has_xy:
        return "pnp"
    return None

def _discover_table(root: Path, kind: str) -> Path | None:
    cands = [p for p in sorted(root.rglob("*"))
             if p.is_file() and p.suffix.lower() in {".csv", ".xlsx"}]
    hints = ("bom", "物料", "清单") if kind == "bom" else \
        ("pnp", "pick", "place", "cpl", "坐标", "贴片")
    # Header classification wins; filename is only a tie-breaker.
    classified = [p for p in cands if classify_table(p) == kind]
    if classified:
        hinted = [p for p in classified
                  if any(k in p.name.lower() for k in hints)]
        return (hinted or classified)[0]
    hinted = [p for p in cands if any(k in p.name.lower() for k in hints)]
    return hinted[0] if hinted else None

def _extract_zip(path: Path, dest: Path) -> None:
    """Extract a zip (one level of nested zips included), zip-slip safe."""
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            target = (dest / info.filename).resolve()
            if dest_resolved not in target.parents and target != dest_resolved:
                continue
            z.extract(info, dest)
    for nested in sorted(dest.rglob("*.zip")):
        sub = nested.with_suffix("")
        sub.mkdir(exist_ok=True)
        try:
            _extract_zip(nested, sub)
        except zipfile.BadZipFile:
            pass

GERBER_HINTS = (".gbr", ".ger", ".gtl", ".gbl", ".gts", ".gbs", ".gto", ".gbo",
                ".gtp", ".gbp", ".gko", ".gm1", ".drl", ".xln", ".nc")

def _load_project_inner(path: str | Path, bom: str | Path | None = None,
                 pnp: str | Path | None = None,
                 gerber_dir: str | Path | None = None) -> Project:
    root = Path(path)
    project = Project(name=root.name.replace(".eprj3", ""), root=str(root))
    if root.is_dir():
        # A folder project, or a folder containing one / exports.
        sources = sorted(root.rglob("*.esch2")) + sorted(root.rglob("*.epcb2")) \
            + sorted(root.rglob("*.epan2"))
        project.files = [str(p.relative_to(root)) for p in sorted(root.rglob("*")) if p.is_file()]
        for src in sources:
            parse_source_file(src, project)
        if bom is None:
            bom = _discover_table(root, "bom")
        if pnp is None:
            pnp = _discover_table(root, "pnp")
        if gerber_dir is None and any(p.suffix.lower() in GERBER_HINTS
                                      for p in root.rglob("*") if p.is_file()):
            gerber_dir = root
    elif root.is_file() and root.suffix.lower() in {".esch2", ".epcb2", ".epan2"}:
        project.files = [root.name]
        parse_source_file(root, project)
    elif root.is_file() and root.suffix.lower() == ".json":
        data = json.loads(root.read_text(encoding="utf-8"))
        project.name = str(data.get("name", project.name))
        for c in data.get("components", []):
            project.components.append(Component(**{k: v for k, v in c.items()
                                                   if k in Component.__dataclass_fields__}))
        for n in data.get("nets", []):
            project.nets.append(Net(name=n.get("name", ""), endpoints=n.get("endpoints", [])))
        project.files = [root.name]
    else:
        raise FileNotFoundError(
            f"unsupported project path: {root} (expected .eprj3 folder, "
            ".zip containing one, .esch2/.epcb2 file, or normalized .json)")
    if bom:
        project.bom = parse_bom(Path(bom))
    if pnp:
        project.pnp = parse_pnp(Path(pnp))
    if gerber_dir:
        gd = Path(gerber_dir)
        project.gerber_files = sorted(p.name for p in gd.rglob("*")
                                       if p.is_file() and p.suffix.lower() in GERBER_HINTS)
    # De-duplicate schematic+PCB copies of the same placed component:
    # keep the richest record per designator, but preserve true duplicates
    # within the same source file for the duplicate-designator rule.
    project.components = _dedupe_sch_pcb(project.components)
    return project

def _richness(c: Component) -> int:
    return sum(bool(v) for v in (c.value, c.footprint, c.mpn, c.supplier_part)) \
        + (c.x is not None)

def _dedupe_sch_pcb(comps: list[Component]) -> list[Component]:
    seen: dict[tuple[str, str], Component] = {}
    out: list[Component] = []
    for c in comps:
        kind = "pcb" if c.source.split(":")[0].endswith(".epcb2") else "sch"
        key = (c.designator, kind)
        if c.designator and key in seen:
            out.append(c)  # same-kind duplicate: keep for rule R01
            continue
        if c.designator:
            seen[key] = c
        out.append(c)
    # Merge sch/pcb pair into one entry (richest), noting both sources.
    merged: dict[str, Component] = {}
    result: list[Component] = []
    for c in out:
        if c.designator and c.designator in merged:
            keep = merged[c.designator]
            same_kind = (keep.source.split(":")[0].endswith(".epcb2")
                         == c.source.split(":")[0].endswith(".epcb2"))
            if same_kind:
                result.append(c)
            else:
                for f in ("value", "footprint", "mpn", "supplier_part", "layer"):
                    if not getattr(keep, f):
                        setattr(keep, f, getattr(c, f))
                for f in ("x", "y", "rotation"):
                    if getattr(keep, f) is None:
                        setattr(keep, f, getattr(c, f))
                keep.source += f" + {c.source}"
            continue
        if c.designator:
            merged[c.designator] = c
        result.append(c)
    return result


def load_project(path: str | Path, bom: str | Path | None = None,
                 pnp: str | Path | None = None,
                 gerber_dir: str | Path | None = None) -> Project:
    """Load a project from a folder, a single source file, or a .zip.

    The zip form is how a real user hands a project over: one archive
    containing the .eprj3 folder plus BOM/coordinate exports under
    whatever names the client gave them (nested zips are expanded).
    BOM/PnP are then found by header classification, not filename.
    """
    root = Path(path)
    if root.is_file() and root.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "unzipped"
            dest.mkdir()
            _extract_zip(root, dest)
            project = _load_project_inner(dest, bom=bom, pnp=pnp,
                                          gerber_dir=gerber_dir)
            project.name = root.stem
            project.root = str(root)
            return project
    return _load_project_inner(path, bom=bom, pnp=pnp, gerber_dir=gerber_dir)
