"""Built-in sample projects (synthetic, offline demo data).

Samples mimic the verified .eprj3 folder layout and record format
({"type":...}||{payload}|) with clearly-labelled synthetic payload fields.
They are NOT exported from a real JLCEDA account and contain no real
supplier stock data. A drone flight-controller theme is used because the
author's background is UAV ground-station / log analysis.
"""
from __future__ import annotations
import json
from pathlib import Path

def _rec(rtype: str, payload: dict, rid: str = "") -> str:
    shell = {"type": rtype}
    if rid:
        shell["id"] = rid
    return json.dumps(shell, ensure_ascii=False) + "||" + \
        json.dumps(payload, ensure_ascii=False) + "|"

def _write_project(root: Path, name: str, comps: list[dict],
                   nets: list[tuple[str, list[str]]], bom_csv: str, pnp_csv: str) -> Path:
    proj = root / name
    (proj / "sch" / "Schematic1").mkdir(parents=True, exist_ok=True)
    (proj / "pcb").mkdir(parents=True, exist_ok=True)
    (proj / f"{name}.eprj3").write_text(json.dumps(
        {"name": name, "format": "EPRJ3", "synthetic_sample": True},
        ensure_ascii=False, indent=2), encoding="utf-8")
    sch = [_rec("DOCHEAD", {"docType": "SYMBOL", "uuid": "sheet"}),
           _rec("DOCHEAD", {"docType": "SCH_PAGE", "uuid": "page1"})]
    for i, c in enumerate(comps, 1):
        sch.append(_rec("COMPONENT", c, f"{i:016x}"))
    for net_name, eps in nets:
        for ep in eps:
            des, _, pin = ep.partition(".")
            sch.append(_rec("PAD_NET", {"net": net_name, "designator": des, "pin": pin}))
    (proj / "sch" / "Schematic1" / "P1.esch2").write_text(
        "\n".join(sch) + "\n", encoding="utf-8")
    (proj / "sch" / "Schematic1" / "Schematic1.ecfg").write_text("{}", encoding="utf-8")
    pcb = [_rec("DOCHEAD", {"docType": "PCB", "uuid": "pcb1"})]
    for i, c in enumerate(comps, 1):
        pcb.append(_rec("COMPONENT", {**c, "x": 10 + i * 5, "y": 20 + (i % 4) * 5,
                                      "rotation": 0, "layer": "Top"}, f"{i:016x}"))
    (proj / "pcb" / "PCB1.epcb2").write_text("\n".join(pcb) + "\n", encoding="utf-8")
    (proj / "bom.csv").write_text(bom_csv, encoding="utf-8")
    (proj / "pnp.csv").write_text(pnp_csv, encoding="utf-8")
    return proj

CLEAN_COMPS = [
    {"designator": "U1", "value": "STM32F405", "footprint": "LQFP-64", "mpn": "STM32F405RGT6", "supplierPart": "C000001"},
    {"designator": "U2", "value": "MPU-6050", "footprint": "QFN-24", "mpn": "MPU-6050", "supplierPart": "C000002"},
    {"designator": "U3", "value": "AMS1117-3.3", "footprint": "SOT-223", "mpn": "AMS1117-3.3", "supplierPart": "C000003"},
    {"designator": "R1", "value": "10k", "footprint": "R0603", "mpn": "RC0603-10K", "supplierPart": "C000004"},
    {"designator": "R2", "value": "10k", "footprint": "R0603", "mpn": "RC0603-10K", "supplierPart": "C000004"},
    {"designator": "C1", "value": "100nF", "footprint": "C0603", "mpn": "CC0603-100N", "supplierPart": "C000005"},
    {"designator": "C2", "value": "10uF", "footprint": "C0805", "mpn": "CC0805-10U", "supplierPart": "C000006"},
    {"designator": "J1", "value": "USB-C", "footprint": "USB-C-16P", "mpn": "TYPE-C-16P", "supplierPart": "C000007"},
]
CLEAN_NETS = [("3V3", ["U3.2", "U1.1", "C1.1", "C2.1"]),
              ("GND", ["U3.1", "U1.2", "C1.2", "C2.2", "J1.1"]),
              ("I2C_SDA", ["U1.10", "U2.24", "R1.1"]),
              ("I2C_SCL", ["U1.11", "U2.23", "R2.1"]),
              ("VBUS", ["J1.2", "U3.3"])]
CLEAN_BOM = """Designator,Quantity,Value,Footprint,MPN,SupplierPart,Stock
U1,1,STM32F405,LQFP-64,STM32F405RGT6,C000001,500
U2,1,MPU-6050,QFN-24,MPU-6050,C000002,300
U3,1,AMS1117-3.3,SOT-223,AMS1117-3.3,C000003,1000
"R1,R2",2,10k,R0603,RC0603-10K,C000004,10000
C1,1,100nF,C0603,CC0603-100N,C000005,20000
C2,1,10uF,C0805,CC0805-10U,C000006,8000
J1,1,USB-C,USB-C-16P,TYPE-C-16P,C000007,600
"""
CLEAN_PNP = """Designator,Mid X,Mid Y,Rotation,Layer
U1,25,25,0,Top
U2,30,20,90,Top
U3,15,35,0,Top
R1,35,30,0,Top
R2,40,30,0,Top
C1,20,15,0,Top
C2,18,40,0,Top
J1,10,25,0,Top
"""

FAULTY_COMPS = CLEAN_COMPS + [
    {"designator": "R2", "value": "4.7k", "footprint": "R0603", "mpn": "RC0603-4K7", "supplierPart": "C000008"},
    {"designator": "D1", "value": "LED-RED", "footprint": "", "mpn": "", "supplierPart": ""},
    {"designator": "Q1", "value": "", "footprint": "SOT-23", "mpn": "", "supplierPart": ""},
    {"designator": "C9", "value": "100nF", "footprint": "C0805", "mpn": "CC0603-100N", "supplierPart": "C000005"},
]
FAULTY_NETS = CLEAN_NETS + [("GPS_TX", ["U1.20"]), ("NET-1", ["U2.1"]),
                            ("NET-2", ["U2.2", "R1.2"])]
FAULTY_BOM = """位号,数量,值,封装,型号,供应商料号,库存
U1,1,STM32F405,LQFP-64,STM32F405RGT6,C000001,0
U2,1,MPU-6050,QFN-24,MPU-6050,C000002,300
"R1,R2,R3",2,10k,R0603,RC0603-10K,C000004,10000
C1,1,100nF,C0603,CC0603-100N,C000005,20000
X1,1,UNKNOWN,,,,
"""
FAULTY_PNP = """Designator,Mid X,Mid Y,Rotation,Layer
U1,25,25,0,Top
U2,25,25,90,Top
R1,35,30,0,Top
Z9,50,50,0,Top
"""

CASES = {
    "case1-clean": ("Clean drone FC board — expect PASS 干净工程",
                    CLEAN_COMPS, CLEAN_NETS, CLEAN_BOM, CLEAN_PNP),
    "case2-faulty": ("Faulty board: duplicates, missing footprint, dangling nets, stock risk 问题工程",
                     FAULTY_COMPS, FAULTY_NETS, FAULTY_BOM, FAULTY_PNP),
    "case3-mismatch": ("BOM/PnP exported from an old revision 旧版本BOM/坐标",
                       CLEAN_COMPS, CLEAN_NETS, FAULTY_BOM, FAULTY_PNP),
}

def materialize(case: str, dest: Path) -> Path:
    if case not in CASES:
        raise ValueError(f"unknown case {case}; choose from {sorted(CASES)}")
    _, comps, nets, bom, pnp = CASES[case]
    return _write_project(Path(dest), case, comps, nets, bom, pnp)
