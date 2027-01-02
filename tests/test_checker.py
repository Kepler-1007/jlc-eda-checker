import json, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from jlc_eda_checker.parser import load_project, parse_bom, parse_record_line, split_designators, classify_table
from jlc_eda_checker.rules import run_rules, health_score
from jlc_eda_checker.report import to_markdown, to_html, to_json
from jlc_eda_checker.samples import materialize
from jlc_eda_checker.mcp_server import handle
from jlc_eda_checker.cli import main
from jlc_eda_checker.model import BomRow, Component, Project

class TestParser(unittest.TestCase):
    def test_record_line(self):
        shell, payload = parse_record_line('{"type":"COMPONENT","id":"abc"}||{"designator":"R1"}|')
        self.assertEqual(shell["type"], "COMPONENT")
        self.assertEqual(payload["designator"], "R1")

    def test_split_designators_range(self):
        self.assertEqual(split_designators("R1-R3, C1;C2"),
                         ["R1", "R2", "R3", "C1", "C2"])

    def test_real_jlceda_bom_xlsx(self):
        # Mirrors a real JLCEDA workspace BOM download (2026-12-16):
        # .xlsx with shared strings, English headers, sparse empty cells,
        # no Value column (Name carries it). CSV-only reading returned [].
        shared = ["ID", "Name", "Designator", "Footprint", "Quantity",
                  "Manufacturer Part", "Manufacturer", "Supplier",
                  "Supplier Part", "LED", "D1,D2,D3,D4", "LED[0603]"]
        ss = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/'
              'spreadsheetml/2006/main">'
              + "".join(f"<si><t>{s}</t></si>" for s in shared) + "</sst>")
        sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.'
                 'openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                 '<row r="1">' + "".join(
                     f'<c r="{chr(65+i)}1" t="s"><v>{i}</v></c>' for i in range(9))
                 + '</row><row r="2"><c r="A2"><v>1</v></c>'
                 '<c r="B2" t="s"><v>9</v></c><c r="C2" t="s"><v>10</v></c>'
                 '<c r="D2" t="s"><v>11</v></c><c r="E2"><v>4</v></c>'
                 '<c r="F2"/><c r="G2"/><c r="H2"/><c r="I2"/></row>'
                 '</sheetData></worksheet>')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "BOM_LED.xlsx"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("xl/sharedStrings.xml", ss)
                z.writestr("xl/worksheets/sheet1.xml", sheet)
            rows = parse_bom(p)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].designators, ["D1", "D2", "D3", "D4"])
        self.assertEqual(rows[0].quantity, 4)
        self.assertEqual(rows[0].footprint, "LED[0603]")
        self.assertEqual(rows[0].value, "LED")

    def test_library_docs_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            proj = materialize("case1-clean", Path(td))
            p = load_project(proj)
            self.assertEqual(len(p.components), 8)  # sch+pcb merged, not 16
            self.assertEqual(len(p.nets), 5)


    def test_real_eprj3_record_shapes(self):
        # Mirrors a real TI单面 .eprj3 export (2026-12-16): title-block
        # and netport symbols are COMPONENT records with partId pid<hex>
        # and no designator; real parts carry partId "<MPN>.1"; some
        # placed parts have a Device ATTR but no Footprint ATTR; NET
        # names and PAD_NET endpoints live in the shell id, not payload.
        sch = "\n".join([
            '{"type":"DOCHEAD","id":"h"}||{"docType":"SCH_PAGE"}|',
            '{"type":"COMPONENT","id":"e1"}||{"partId":"pidabc","x":0,"y":0}|',
            '{"type":"ATTR","id":"a1"}||{"parentId":"e1","key":"Page Size","value":"A4"}|',
            '{"type":"COMPONENT","id":"e2"}||{"partId":"piddef","x":10,"y":0}|',
            '{"type":"ATTR","id":"a2"}||{"parentId":"e2","key":"Relevance","value":"[]"}|',
            '{"type":"COMPONENT","id":"e3"}||{"partId":"TPS61099YFFR.1","x":20,"y":0}|',
            '{"type":"ATTR","id":"a3"}||{"parentId":"e3","key":"Designator","value":"U1"}|',
            '{"type":"ATTR","id":"a4"}||{"parentId":"e3","key":"Device","value":"devuuid1"}|',
            '{"type":"COMPONENT","id":"e4"}||{"partId":"CL05A106MQ5NUNC.1","x":30,"y":0}|',
            '{"type":"ATTR","id":"a5"}||{"parentId":"e4","key":"Designator","value":"C1"}|',
            '{"type":"ATTR","id":"a6"}||{"parentId":"e4","key":"Device","value":"devuuid2"}|',
        ])
        pcb = "\n".join([
            '{"type":"DOCHEAD","id":"h"}||{"docType":"PCB"}|',
            '{"type":"NET","id":"[\\"NET\\",\\"GND\\"]"}||{"retLine":true}|',
            '{"type":"COMPONENT","id":"e0"}||{"x":100,"y":-100,"angle":0}|',
            '{"type":"PAD_NET","id":"[\\"PAD_NET\\",\\"e0\\",\\"1\\",\\"p1\\"]"}||{"padNet":"GND"}|',
            '{"type":"ATTR","id":"b1"}||{"parentId":"e0","key":"Designator","value":"U1"}|',
            '{"type":"ATTR","id":"b2"}||{"parentId":"e0","key":"Device","value":"devuuid1"}|',
            '{"type":"COMPONENT","id":"e9"}||{"x":200,"y":-100,"angle":0}|',
            '{"type":"PAD_NET","id":"[\\"PAD_NET\\",\\"e9\\",\\"2\\",\\"p2\\"]"}||{"padNet":"GND"}|',
            '{"type":"ATTR","id":"b3"}||{"parentId":"e9","key":"Designator","value":"C1"}|',
            '{"type":"ATTR","id":"b4"}||{"parentId":"e9","key":"Device","value":"devuuid2"}|',
        ])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            (root / "sch").mkdir(parents=True)
            (root / "pcb").mkdir(parents=True)
            (root / "sch" / "P1.esch2").write_text(sch)
            (root / "pcb" / "PCB1.epcb2").write_text(pcb)
            p = load_project(root)
        self.assertEqual([c.designator for c in p.components], ["U1", "C1"])
        self.assertEqual(p.components[0].mpn, "TPS61099YFFR")
        self.assertTrue(all(c.footprint for c in p.components))
        self.assertEqual([n.name for n in p.nets], ["GND"])
        self.assertEqual(sorted(p.nets[0].endpoints), ["C1.2", "U1.1"])
        self.assertEqual(run_rules(p), [])

    def test_zip_intake_renamed_tables(self):
        # How a real user hands it over: one zip, .eprj3 folder inside,
        # BOM/coordinate exports under client-chosen names that contain
        # neither "bom" nor "pnp"/"坐标". Header classification must
        # still find both, or the BOM/PnP rules silently never run.
        with tempfile.TemporaryDirectory() as td:
            proj = materialize("case1-clean", Path(td) / "src")
            archive = Path(td) / "TI单面.zip"
            with zipfile.ZipFile(archive, "w") as z:
                for f in sorted(proj.rglob("*")):
                    if not f.is_file():
                        continue
                    rel = f.relative_to(proj)
                    if f.name == "bom.csv":
                        rel = Path("物料清单.csv")
                    elif f.name == "pnp.csv":
                        rel = Path("CPL.csv")
                    z.write(f, Path("TI单面") / rel)
            p = load_project(archive)
            self.assertEqual(p.name, "TI单面")
            self.assertTrue(p.bom, "BOM not discovered in zip")
            self.assertTrue(p.pnp, "coordinate file not discovered in zip")
            self.assertEqual(run_rules(p), [])
            self.assertEqual(classify_table(proj / "bom.csv"), "bom")
            self.assertEqual(classify_table(proj / "pnp.csv"), "pnp")

class TestCases(unittest.TestCase):
    def _run(self, case):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        p = load_project(materialize(case, Path(td.name)))
        return p, run_rules(p)

    def test_case1_clean_passes(self):
        p, findings = self._run("case1-clean")
        self.assertEqual(findings, [])
        self.assertEqual(health_score(findings), 100)

    def test_case2_faulty_rules(self):
        p, findings = self._run("case2-faulty")
        ids = {x.rule_id for x in findings}
        self.assertTrue({"R01", "R02", "R03", "R04", "R05", "R06", "R07", "R08", "R09"} <= ids)
        r01 = next(x for x in findings if x.rule_id == "R01")
        self.assertEqual(r01.evidence["duplicates"], {"R2": 2})
        r04 = next(x for x in findings if x.rule_id == "R04")
        self.assertEqual(r04.evidence["count"], 2)
        self.assertLess(health_score(findings), 50)

    def test_case3_mismatch(self):
        p, findings = self._run("case3-mismatch")
        ids = {x.rule_id for x in findings}
        self.assertTrue({"R05", "R06", "R07"} <= ids)
        self.assertNotIn("R01", ids)

    def test_reports(self):
        p, findings = self._run("case2-faulty")
        self.assertIn("R01", to_markdown(p, findings))
        self.assertIn("<table>", to_html(p, findings))
        data = json.loads(to_json(p, findings))
        self.assertEqual(data["verdict"], "NEEDS_FIXES")
        self.assertTrue(all("evidence" in x for x in data["findings"]))

    def test_pnp_duplicate_designator_and_double_sided_xy(self):
        def comp(des, x, y, layer):
            return Component(designator=des, value="10k", footprint="R0603",
                             x=x, y=y, layer=layer)
        # R1 twice in the coordinate file is an error; R2/R3 sharing XY on
        # opposite sides is legitimate double-sided assembly, not overlap.
        p = Project(components=[comp("R1", 0, 0, "Top"), comp("R2", 0, 0, "Top"),
                                comp("R3", 0, 0, "Bottom")],
                    pnp=[comp("R1", 10, 10, "Top"), comp("R1", 20, 10, "Top"),
                         comp("R2", 30, 30, "Top"), comp("R3", 30, 30, "Bottom")])
        findings = run_rules(p)
        dup = [x for x in findings if "Duplicate designators in PnP" in x.title]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0].severity, "error")
        self.assertEqual(dup[0].evidence["duplicates"], {"R1": 2})
        self.assertFalse(any("Duplicate placement" in x.title for x in findings))
        # Same side, same XY still warns.
        p.pnp[3] = comp("R3", 30, 30, "Top")
        findings = run_rules(p)
        overlap = [x for x in findings if "Duplicate placement" in x.title]
        self.assertEqual(len(overlap), 1)
        self.assertEqual(overlap[0].evidence["coordinates"], {"30,30@top": 2})

    def test_bom_footprint_mismatch_r13(self):
        def comp(des, fp):
            return Component(designator=des, value="10k", footprint=fp,
                             mpn="RC0603-10K", supplier_part="C000004")
        # Stale BOM: right designators/quantities, wrong package for R1.
        # R2 differs only by case/separator (naming variant, no alarm);
        # C1's synthetic device: identity is not a package name, skipped.
        p = Project(
            components=[comp("R1", "R0603"), comp("R2", "R-0603"),
                        comp("C1", "device:devuuid2")],
            bom=[BomRow(designators=["R1"], quantity=1, footprint="R0805",
                        supplier_part="C000004"),
                 BomRow(designators=["R2"], quantity=1, footprint="r_0603",
                        supplier_part="C000004"),
                 BomRow(designators=["C1"], quantity=1, footprint="C0603",
                        supplier_part="C000005")])
        r13 = [x for x in run_rules(p) if x.rule_id == "R13"]
        self.assertEqual(len(r13), 1)
        self.assertEqual(r13[0].severity, "warning")
        self.assertEqual(r13[0].evidence["count"], 1)
        self.assertEqual(r13[0].evidence["mismatches"],
                         [{"designator": "R1", "design_footprint": "R0603",
                           "bom_footprint": "R0805"}])
        self.assertEqual(r13[0].refs, ["R1"])
        # Matching BOM footprint clears the finding.
        p.bom[0].footprint = "R0603"
        self.assertFalse([x for x in run_rules(p) if x.rule_id == "R13"])

    def test_pnp_rotation_layer_r14(self):
        def comp(des, rotation, layer):
            return Component(designator=des, value="10k", footprint="R0603",
                             x=0, y=0, rotation=rotation, layer=layer)
        # R1 complete; R2 exported without rotation; C1 without layer;
        # D1 carries an unrecognized layer value. D1's -90 rotation is a
        # legitimate equivalent angle and must not be flagged by itself.
        p = Project(
            components=[comp(d, 0, "Top") for d in ("R1", "R2", "C1", "D1")],
            pnp=[comp("R1", 0, "Top"), comp("R2", None, "Top"),
                 comp("C1", 90, ""), comp("D1", -90, "Middle")])
        r14 = [x for x in run_rules(p) if x.rule_id == "R14"]
        self.assertEqual(len(r14), 1)
        self.assertEqual(r14[0].severity, "warning")
        self.assertEqual(r14[0].evidence["missing_rotation"], ["R2"])
        self.assertEqual(r14[0].evidence["missing_rotation_count"], 1)
        self.assertEqual(r14[0].evidence["bad_layer"],
                         [{"designator": "C1", "layer": ""},
                          {"designator": "D1", "layer": "Middle"}])
        self.assertEqual(r14[0].evidence["bad_layer_count"], 2)
        self.assertEqual(r14[0].refs, ["R2", "C1", "D1"])
        # A complete coordinate export clears the finding.
        p.pnp = [comp("R1", 0, "Top"), comp("R2", 180, "顶层"),
                 comp("C1", 90, "Bottom"), comp("D1", -90, "bottom layer")]
        self.assertFalse([x for x in run_rules(p) if x.rule_id == "R14"])

    def test_bom_part_number_mismatch_r15(self):
        def comp(des, mpn, sp):
            return Component(designator=des, value="x", footprint="R0603",
                             mpn=mpn, supplier_part=sp)
        # Stale BOM: designators/quantities/footprint all match, but R1
        # still carries the old MPN and C1 the old supplier part. R2
        # differs only by case/whitespace (no alarm); U1's BOM row has
        # no MPN at all (R03's job, skipped here).
        p = Project(
            components=[comp("R1", "RC0603-10K", "C000004"),
                        comp("R2", "RC0603-10K", "C000004"),
                        comp("C1", "CC0603-100N", "C000005"),
                        comp("U1", "AMS1117-3.3", "C000003")],
            bom=[BomRow(designators=["R1"], quantity=1, footprint="R0603",
                        mpn="RC0603-4K7", supplier_part="C000004"),
                 BomRow(designators=["R2"], quantity=1, footprint="R0603",
                        mpn=" rc0603-10k ", supplier_part="c000004"),
                 BomRow(designators=["C1"], quantity=1, footprint="R0603",
                        mpn="CC0603-100N", supplier_part="C999999"),
                 BomRow(designators=["U1"], quantity=1, footprint="R0603",
                        mpn="", supplier_part="C000003")])
        r15 = [x for x in run_rules(p) if x.rule_id == "R15"]
        self.assertEqual(len(r15), 1)
        self.assertEqual(r15[0].severity, "warning")
        self.assertEqual(r15[0].evidence["count"], 2)
        self.assertEqual(r15[0].evidence["mismatches"], [
            {"designator": "R1", "field": "mpn",
             "design_value": "RC0603-10K", "bom_value": "RC0603-4K7"},
            {"designator": "C1", "field": "supplier_part",
             "design_value": "C000005", "bom_value": "C999999"}])
        self.assertEqual(r15[0].refs, ["R1", "C1"])
        # A re-exported BOM matching the design clears the finding.
        p.bom[0].mpn = "RC0603-10K"
        p.bom[2].supplier_part = "C000005"
        self.assertFalse([x for x in run_rules(p) if x.rule_id == "R15"])

    def test_dnp_still_in_bom_pnp_r16(self):
        def comp(des, attrs):
            return Component(designator=des, value="10k", footprint="R0603",
                             mpn="RC0603-10K", supplier_part="C000004",
                             attrs=attrs)
        # R1 marked DNP yet in BOM+PnP; R2 excluded from BOM yet in the
        # BOM; C1 marked 不贴 yet in PnP. R3's DNP=false and R4's DNP
        # part absent from both exports are legitimate, no alarm.
        p = Project(
            components=[comp("R1", {"DNP": "true"}),
                        comp("R2", {"Add into BOM": "false"}),
                        comp("C1", {"不贴": "是"}),
                        comp("R3", {"DNP": "false"}),
                        comp("R4", {"Do Not Populate": "yes"})],
            bom=[BomRow(designators=[d], quantity=1, footprint="R0603",
                        mpn="RC0603-10K", supplier_part="C000004")
                 for d in ("R1", "R2", "R3")],
            pnp=[Component(designator=d, x=0, y=0, rotation=0, layer="Top")
                 for d in ("R1", "C1", "R3")])
        r16 = [x for x in run_rules(p) if x.rule_id == "R16"]
        self.assertEqual(len(r16), 1)
        self.assertEqual(r16[0].severity, "warning")
        self.assertEqual(r16[0].evidence["count"], 3)
        self.assertEqual(r16[0].evidence["parts"], [
            {"designator": "R1", "marker": "DNP=true",
             "in_bom": True, "in_pnp": True},
            {"designator": "R2", "marker": "Add into BOM=false",
             "in_bom": True, "in_pnp": False},
            {"designator": "C1", "marker": "不贴=是",
             "in_bom": False, "in_pnp": True}])
        self.assertEqual(r16[0].refs, ["R1", "R2", "C1"])
        # Removing the no-fit parts from the exports clears the finding.
        p.bom = [r for r in p.bom if r.designators == ["R3"]]
        p.pnp = [c for c in p.pnp if c.designator == "R3"]
        self.assertFalse([x for x in run_rules(p) if x.rule_id == "R16"])

    def test_boards_stock(self):
        p, _ = self._run("case1-clean")
        findings = run_rules(p, boards=100000)
        self.assertIn("R08", {x.rule_id for x in findings})

class TestMcpAndCli(unittest.TestCase):
    def test_mcp_initialize_and_tools(self):
        r = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(r["result"]["serverInfo"]["name"], "jlc-eda-checker")
        r = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in r["result"]["tools"]]
        self.assertEqual(names, ["check_project", "demo_check", "list_rules"])
        r = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "demo_check", "arguments": {"case": "case1-clean"}}})
        out = json.loads(r["result"]["content"][0]["text"])
        self.assertEqual(out["health_score"], 100)

    def test_cli_demo_and_rules(self):
        self.assertEqual(main(["demo", "--case", "case1-clean", "--format", "json"]), 0)
        self.assertEqual(main(["rules"]), 0)
        self.assertEqual(main(["doctor"]), 0)

    def test_cli_check_exit_code(self):
        with tempfile.TemporaryDirectory() as td:
            proj = materialize("case2-faulty", Path(td))
            self.assertEqual(main(["check", str(proj), "--format", "json"]), 2)
            proj1 = materialize("case1-clean", Path(td))
            self.assertEqual(main(["check", str(proj1), "--format", "json"]), 0)

if __name__ == "__main__":
    unittest.main()
