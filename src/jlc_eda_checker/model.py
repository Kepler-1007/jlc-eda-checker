from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any

@dataclass
class Component:
    designator: str = ""
    value: str = ""
    footprint: str = ""
    mpn: str = ""
    supplier_part: str = ""
    source: str = ""
    record_id: str = ""
    x: float | None = None
    y: float | None = None
    rotation: float | None = None
    layer: str = ""
    attrs: dict[str, Any] = field(default_factory=dict)

@dataclass
class Net:
    name: str = ""
    endpoints: list[str] = field(default_factory=list)
    source: str = ""

@dataclass
class BomRow:
    designators: list[str] = field(default_factory=list)
    quantity: int | None = None
    value: str = ""
    footprint: str = ""
    mpn: str = ""
    supplier_part: str = ""
    stock: int | None = None
    raw: dict[str, str] = field(default_factory=dict)

@dataclass
class Project:
    name: str = "unnamed"
    root: str = ""
    components: list[Component] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    bom: list[BomRow] = field(default_factory=list)
    pnp: list[Component] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    record_counts: dict[str, int] = field(default_factory=dict)
    parse_warnings: list[str] = field(default_factory=list)
    gerber_files: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name, "root": self.root,
            "components": len(self.components),
            "unique_designators": len({c.designator for c in self.components if c.designator}),
            "nets": len(self.nets),
            "bom_rows": len(self.bom),
            "bom_designators": sum(len(r.designators) for r in self.bom),
            "pnp_rows": len(self.pnp),
            "files": self.files, "record_counts": self.record_counts,
            "parse_warnings": self.parse_warnings,
        }

@dataclass
class Finding:
    rule_id: str
    severity: str  # error | warning | info
    title: str
    evidence: dict[str, Any]
    recommendation: str
    refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
