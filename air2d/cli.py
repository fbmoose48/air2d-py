"""Command line:  python -m air2d.cli pilot.xlsx [--zb 3] [--exclude EP-2:MWVP5,MWVP6] -o outdir"""
import argparse, os, zipfile
from .parser import parse_workbook
from .model import Geometry
from .engine import Config, run
from .report import text_report, plots, excel


def main(argv=None):
    ap = argparse.ArgumentParser(description="AIR2D-Py pilot-test calibration and design")
    ap.add_argument("workbook")
    ap.add_argument("-o", "--outdir", default=".")
    ap.add_argument("--slab", type=float, default=0.5, help="slab thickness, ft")
    ap.add_argument("--zb", type=float, default=3.0, help="air-permeable layer thickness below slab, ft")
    ap.add_argument("--zd", type=float, default=0.05, help="top of well-point open interval below slab, ft")
    ap.add_argument("--zl", type=float, default=1.0, help="bottom of open interval below slab, ft")
    ap.add_argument("--rw", type=float, default=0.083, help="effective borehole radius, ft")
    ap.add_argument("--zpin", type=float, default=0.1, help="monitoring pin depth below slab, ft")
    ap.add_argument("--model", choices=["hantush", "open"], default="hantush")
    ap.add_argument("--target", type=float, default=0.004)
    ap.add_argument("--design-setting", default="lowest")
    ap.add_argument("--roi-basis", choices=["model_capped", "model", "empirical", "lesser"], default="model_capped")
    ap.add_argument("--sf", type=float, default=0.9)
    ap.add_argument("--footprint", type=float)
    ap.add_argument("--extra-points", type=int, default=0)
    ap.add_argument("--exclude", action="append", default=[], help="EP-n:PIN1,PIN2 (repeatable)")
    ap.add_argument("--no-riser-bound", action="store_true")
    a = ap.parse_args(argv)
    pt = parse_workbook(a.workbook)
    geom = {ep.name: Geometry(a.zd, a.zl, a.zb, a.rw, a.slab, a.zpin) for ep in pt.eps}
    excl = {}
    for x in a.exclude:
        ep, pins = x.split(":", 1)
        excl.setdefault(ep, set()).update(p.strip() for p in pins.split(","))
    cfg = Config(geometry=geom, model=a.model, target=a.target, excluded=excl,
                 design_setting=a.design_setting, roi_basis=a.roi_basis, safety_factor=a.sf,
                 footprint_sf=a.footprint, extra_points=a.extra_points, well_bound=not a.no_riser_bound)
    res = run(pt, cfg)
    os.makedirs(a.outdir, exist_ok=True)
    base = os.path.splitext(os.path.basename(a.workbook))[0]
    txt = text_report(res)
    png = plots(res)
    open(os.path.join(a.outdir, f"{base}_AIR2D.txt"), "w", encoding="utf-8").write(txt)
    open(os.path.join(a.outdir, f"{base}_AIR2D.xlsx"), "wb").write(excel(res, png))
    for k, v in png.items():
        open(os.path.join(a.outdir, f"{base}_{k}.png"), "wb").write(v)
    print(txt)


if __name__ == "__main__":
    main()
