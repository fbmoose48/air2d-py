"""Parse a pilot-test field workbook (Roux SSDS pilot template or similar).

Locates content by LABEL TEXT rather than fixed cell addresses, so rows/pins
can be added or removed.  Any sheet named like 'EP-1', 'EP 2', 'EP_3' ... is
treated as one extraction-point test.  Required on each EP sheet:
  * a header row whose first cell starts with 'Flow Setting', followed by one
    row per setting with columns 'Volts', 'Applied Vacuum (in. Hg | in. w.c.)',
    'Extracted Flow (scfm)', optional 'Temp (F)'
  * a header row whose first cell starts with 'Monitoring Pin', with a
    distance column ('Dist') and one 'Vacuum' column per setting (setting name
    in the header row above the 'Vacuum' sub-header)
  * optional 'Baro (start):' / 'Baro (end):' labels (in. Hg)
"""
import re
from dataclasses import dataclass, field
import openpyxl

EP_RE = re.compile(r"^\s*EP[\s_-]*(\d+)\s*$", re.I)


@dataclass
class Setting:
    label: str
    volts: float | None
    applied_vac_inwc: float | None
    flow_scfm: float | None
    temp_F: float | None


@dataclass
class PinReading:
    pin: str
    dist_ft: float
    note: str
    vac: dict          # setting label -> float (in. w.c., negative) or None (not read)


@dataclass
class EPTest:
    name: str
    location: str
    baro_start: float | None
    baro_end: float | None
    settings: list
    pins: list
    warnings: list = field(default_factory=list)

    @property
    def baro_inHg(self):
        v = [b for b in (self.baro_start, self.baro_end) if isinstance(b, (int, float))]
        return sum(v) / len(v) if v else 29.92


@dataclass
class PilotTest:
    project: str = ""
    project_no: str = ""
    test_date: str = ""
    footprint_sf: float | None = None
    target_inwc: float = 0.004
    eps: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _find_label(ws, pattern, max_row=60):
    rx = re.compile(pattern, re.I)
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_row)):
        for c in row:
            if isinstance(c.value, str) and rx.search(c.value):
                return c
    return None


def _value_right_of(ws, cell, max_cols=4):
    for dc in range(1, max_cols + 1):
        v = ws.cell(cell.row, cell.column + dc).value
        if v not in (None, ""):
            return v
    return None


def _setting_key(label):
    """Normalise setting labels so 'Low (60 V)' and 'Low Setting (60 V)' match."""
    s = str(label).lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*v\b", s)
    if m:
        return f"{float(m.group(1)):g}V"
    for w in ("low", "med", "high", "max", "min"):
        if w in s:
            return w
    return s.strip()


def parse_ep(ws, name):
    w = []
    loc_cell = _find_label(ws, r"^\s*Location\s*:")
    location = str(loc_cell.value).split("|")[0].replace("Location:", "").strip() if loc_cell else ""
    bs = _find_label(ws, r"Baro\s*\(start\)")
    be = _find_label(ws, r"Baro\s*\(end\)")
    baro_start = _num(_value_right_of(ws, bs)) if bs else None
    baro_end = _num(_value_right_of(ws, be)) if be else None
    if baro_start is None and baro_end is None:
        w.append(f"{name}: no barometric pressure found; 29.92 in. Hg assumed.")

    # ---- extraction-point readings --------------------------------------
    hdr = _find_label(ws, r"^\s*Flow\s*Setting")
    if hdr is None:
        raise ValueError(f"{name}: could not find 'Flow Setting' header row.")
    cols = {}
    vac_unit = "inhg"
    for c in ws[hdr.row]:
        t = str(c.value or "").lower().replace("\n", " ")
        if "volt" in t: cols["volts"] = c.column
        elif "applied" in t and "vac" in t:
            cols["vac"] = c.column
            vac_unit = "inwc" if ("w.c" in t or "h2o" in t or "wc" in t) else "inhg"
        elif "extracted flow" in t or ("flow" in t and "scfm" in t): cols["flow"] = c.column
        elif "temp" in t: cols["temp"] = c.column
    for k in ("vac", "flow"):
        if k not in cols:
            raise ValueError(f"{name}: missing '{k}' column in Flow Setting table.")
    settings = []
    r = hdr.row + 1
    while r <= ws.max_row:
        lab = ws.cell(r, hdr.column).value
        if lab in (None, "") or str(lab).strip().lower().startswith("max"):
            break
        vac = _num(ws.cell(r, cols["vac"]).value)
        if vac is not None:
            vac = abs(vac) * (13.595 if vac_unit == "inhg" else 1.0)
        settings.append(Setting(
            label=str(lab).strip(),
            volts=_num(ws.cell(r, cols["volts"]).value) if "volts" in cols else None,
            applied_vac_inwc=vac,
            flow_scfm=_num(ws.cell(r, cols["flow"]).value),
            temp_F=_num(ws.cell(r, cols["temp"]).value) if "temp" in cols else None))
        r += 1
    settings = [s for s in settings if s.flow_scfm is not None]
    if not settings:
        raise ValueError(f"{name}: no flow settings with an extracted flow value.")

    # ---- monitoring pins -------------------------------------------------
    ph = _find_label(ws, r"^\s*Monitoring\s*Pin")
    if ph is None:
        raise ValueError(f"{name}: could not find 'Monitoring Pin' header row.")
    sub = ph.row + 1
    dist_col = note_col = None
    vac_cols = {}
    for c in ws[ph.row]:
        t = str(c.value or "")
        tl = t.lower()
        if "dist" in tl: dist_col = c.column
        elif tl.strip().startswith("notes"): note_col = c.column
    # setting header cells: any header text sitting above a 'Vacuum' sub-header
    for c in ws[sub]:
        if str(c.value or "").strip().lower().startswith("vac"):
            head = ws.cell(ph.row, c.column).value
            if head and "initial" not in str(head).lower():
                vac_cols[str(head).strip()] = c.column
    if dist_col is None or not vac_cols:
        raise ValueError(f"{name}: pin table needs a distance column and per-setting 'Vacuum' columns.")
    # match pin-table setting headers to extraction settings
    smap = {}
    for head, col in vac_cols.items():
        k = _setting_key(head)
        match = [s for s in settings if _setting_key(s.label) == k
                 or (s.volts is not None and k == f"{s.volts:g}V")]
        if match:
            smap[match[0].label] = col
        else:
            w.append(f"{name}: pin column '{head}' has no matching flow setting; ignored.")
    pins = []
    r = sub + 1
    while r <= ws.max_row:
        pname = ws.cell(r, ph.column).value
        if pname in (None, "") or str(pname).lower().startswith(("max", "roi")):
            break
        d = _num(ws.cell(r, dist_col).value)
        if d is None:
            w.append(f"{name}: pin {pname} has no distance; skipped."); r += 1; continue
        vac = {lab: _num(ws.cell(r, col).value) for lab, col in smap.items()}
        note = str(ws.cell(r, note_col).value or "") if note_col else ""
        pins.append(PinReading(str(pname).strip(), d, note, vac))
        r += 1

    ep = EPTest(name, location, baro_start, baro_end, settings, pins, w)
    _qa(ep)
    return ep


def _qa(ep):
    """Data-quality flags (do not alter data)."""
    order = sorted(ep.settings, key=lambda s: s.flow_scfm)
    for p in ep.pins:
        vals = [abs(p.vac.get(s.label)) if p.vac.get(s.label) is not None else None for s in order]
        seq = [v for v in vals if v is not None and v > 0]
        jump = len(seq) >= 2 and any(b > a * 5 for a, b in zip(seq, seq[1:]))
        if jump:
            ep.warnings.append(f"{ep.name} {p.pin} ({p.dist_ft:g} ft): induced vacuum jumps >5x between adjacent "
                               f"settings ({', '.join('—' if v is None else f'{v:g}' for v in vals)} in. w.c., low→high) "
                               "while flow changed <2x. Possible reading/tubing issue.")
        if len(seq) >= 2 and any(b < a * 0.67 for a, b in zip(seq, seq[1:])):
            ep.warnings.append(f"{ep.name} {p.pin} ({p.dist_ft:g} ft): induced vacuum does not increase "
                               f"with flow ({', '.join('—' if v is None else f'{v:g}' for v in vals)} in. w.c., low→high). "
                               "Possible reading/tubing issue.")
        for s in order:
            v = p.vac.get(s.label)
            if v is not None and v > 0:
                ep.warnings.append(f"{ep.name} {p.pin}: positive reading {v} at {s.label} "
                                   "(vacuum should be recorded negative); sign taken as vacuum.")


def parse_workbook(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    pt = PilotTest()
    for ws in wb.worksheets:
        for lab, attr in ((r"Project\s*/\s*Site", "project"), (r"Project\s*No", "project_no"),
                          (r"^\s*Test\s*Date", "test_date")):
            c = _find_label(ws, lab, 15)
            if c and not getattr(pt, attr):
                v = _value_right_of(ws, c)
                if v is not None:
                    setattr(pt, attr, str(v.date() if hasattr(v, "date") else v))
        c = _find_label(ws, r"Treatment\s*footprint", 80)
        if c and pt.footprint_sf is None:
            pt.footprint_sf = _num(_value_right_of(ws, c, 3))
    eps = sorted([ws for ws in wb.worksheets if EP_RE.match(ws.title)],
                 key=lambda ws: int(EP_RE.match(ws.title).group(1)))
    if not eps:
        raise ValueError("No extraction-point sheets found (expected tabs named EP-1, EP-2, ...).")
    for ws in eps:
        ep = parse_ep(ws, ws.title.strip())
        pt.eps.append(ep)
        pt.warnings += ep.warnings
    # identical flows across EPs usually means linked, not measured
    for a in pt.eps:
        for b in pt.eps:
            if a is not b and a.name < b.name and \
               [s.flow_scfm for s in a.settings] == [s.flow_scfm for s in b.settings]:
                pt.warnings.append(f"{b.name} extracted flows are identical to {a.name} at every setting "
                                   "(likely linked, not independently measured). Calibrated permeability "
                                   f"for {b.name} is only as good as that assumption.")
    if not all(p.vac for ep in pt.eps for p in ep.pins):
        pass
    return pt
