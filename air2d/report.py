"""Human-readable outputs: AIR2D-style text report, Excel workbook, plots."""
import io, math, datetime
import numpy as np
from .model import DARCY, FT
from . import __version__

STAR = "*" * 78
_BASIS = {"model_capped": "calibrated-model ROI, capped at the farthest pin meeting target",
          "model": "calibrated-model ROI",
          "empirical": "distance to which all pins meet target",
          "lesser": "lesser of model ROI and distance to which all pins meet target"}


def _f(x, fmt="{:.2f}", na="--"):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "inf" if isinstance(x, float) and x == float("inf") else na
    return fmt.format(x)


def text_report(res):
    cfg = res["config"]
    L = []
    a = L.append
    a(f"{'AIR2D-Py  v' + __version__:^78}")
    a(f"{'Air-flow model for calibrating air permeability and predicting':^78}")
    a(f"{'pressure distributions (after Baehr & Joss, USGS AIR2D v3.1)':^78}")
    a(STAR)
    a(f"  PROJECT        : {res['project']}")
    a(f"  PROJECT NO.    : {res['project_no']}")
    a(f"  TEST DATE      : {res['test_date']}")
    a(f"  RUN DATE       : {datetime.date.today()}")
    a(f"  SCOPE          : RESULTS OF SUB-SLAB VACUUM (FULL-SCALE PERMEABILITY) TESTS")
    a(f"  MODEL          : {'Leaky confining unit (slab), Hantush approximation - Baehr & Hult (1991) eq. 49' if cfg.model == 'hantush' else 'Domain open to atmosphere - Baehr & Hult (1991) eq. 56'}")
    a(f"  CALIBRATION    : least squares on ln(vacuum), robust soft-L1; zero readings censored "
      f"< {cfg.detect_limit} in. w.c." if cfg.objective == "log" else "  CALIBRATION    : AIR2D legacy objective (phi residual)")
    a(f"  RISER BOUND    : {'model vacuum at borehole wall constrained <= measured riser vacuum' if cfg.well_bound else 'not applied'}")
    a(f"  TARGET         : {cfg.target} in. w.c. induced vacuum at ROI")
    a(f"  CONSTANTS      : {cfg.constants}")
    a("  UNITS          : length ft | vacuum in. w.c. | flow scfm (68 F, 29.92 in. Hg) | k darcy")
    for i, e in enumerate(res["eps"], 1):
        ep, g, j = e["ep"], e["geom"], e["joint"]
        a(""); a(STAR)
        a(f"  EXTRACTION POINT {ep.name}   {ep.location}")
        a(STAR)
        a("  1. MODEL INPUT SUMMARY")
        a("     ----- ----- -------")
        a(f"  CONFINING UNIT (SLAB)    : THICKNESS = {g.b1:.2f} ft")
        a(f"  MODEL DOMAIN             : THICKNESS BELOW SLAB = {g.zb:.2f} ft")
        a(f"  WELL DEPTH (HANTUSH d)   : TOP OF OPEN INTERVAL = {g.zd:.2f} ft below slab")
        a(f"  WELL DEPTH (HANTUSH l)   : BOTTOM OF OPEN INTERVAL = {g.zl:.2f} ft below slab")
        a(f"  WELL RADIUS              : EFFECTIVE RADIUS = {g.rw:.3f} ft")
        a(f"  MONITORING PINS          : DEPTH = {g.z_obs:.2f} ft below slab")
        a(f"  ANISOTROPY RATIO kr/kz   : {cfg.anisotropy:.2f} (fixed)")
        a(f"  BAROMETRIC PRESSURE      : {ep.baro_inHg:.2f} in. Hg (start {_f(ep.baro_start)}, end {_f(ep.baro_end)})")
        a(f"  AIR FLOW DIRECTION       : VAPOR EXTRACTION")
        if e["excluded"]:
            a(f"  PINS EXCLUDED BY USER    : {', '.join(e['excluded'])}")
        a("")
        a("  2. FLOW DATA")
        a("     ---- ----")
        a(f"  {'SETTING':<16}{'AIR TEMP':>9}{'RISER VAC':>11}{'FLOW':>9}{'MASS FLOW':>11}")
        a(f"  {'':<16}{'(F)':>9}{'(in.w.c.)':>11}{'(scfm)':>9}{'(lb/hr)':>11}")
        for cd in sorted(e["conds"], key=lambda k: k.scfm):
            s = next(s for s in ep.settings if s.label == cd.label)
            a(f"  {cd.label:<16}{_f(s.temp_F, '{:.1f}'):>9}{_f(cd.applied_vac_inwc, '{:.1f}'):>11}"
              f"{cd.scfm:>9.2f}{-cd.qm * 3600 / 453.592:>11.2f}")
        a("")
        a("  3. MODEL OUTPUT SUMMARY - PERMEABILITY CALIBRATION")
        a("     ----- ------ ------- - ------------ -----------")
        a(f"  {'DATA SET':<16}{'HORIZ. k':>10}{'VERT. k':>10}{'LEAKANCE':>11}{'SLAB k':>11}{'RMS':>7}{'N':>4}")
        a(f"  {'':<16}{'(darcy)':>10}{'(darcy)':>10}{'k1/b1(cm)':>11}{'(darcy)':>11}{'(ln)':>7}{'':>4}")
        for r in e["rows"]:
            p = e["per"][r["setting"]]
            a(f"  {r['setting']:<16}{_f(p.kr / DARCY, '{:.3g}'):>10}{_f(p.kz / DARCY, '{:.3g}'):>10}"
              f"{_f(p.leak, '{:.2e}'):>11}{_f(p.leak * g.b1 * FT / DARCY, '{:.2e}'):>11}{_f(p.rms_ln):>7}{p.n_used:>4}")
        sdk, sdl = j.log_sd
        a(f"  {'ALL SETTINGS':<16}{_f(j.kr / DARCY, '{:.3g}'):>10}{_f(j.kz / DARCY, '{:.3g}'):>10}"
          f"{_f(j.leak, '{:.2e}'):>11}{_f(j.leak * g.b1 * FT / DARCY, '{:.2e}'):>11}{_f(j.rms_ln):>7}{j.n_used:>4}")
        a(f"  Joint fit (design basis). 1-sigma: k x/÷ {_f(10 ** sdk, '{:.2f}')}, "
          f"leakance x/÷ {_f(10 ** sdl, '{:.2f}')}.  Censored (zero) readings: {j.n_censored}.")
        if cfg.model == "hantush" and j.leak > 0:
            B = math.sqrt(j.kr * g.zb * FT / j.leak) / FT
            a(f"  Leakage factor B = sqrt(kr*b/(k1/b1)) = {B:.1f} ft;  transmissivity kr*b = {j.kr / DARCY * g.zb:.3g} darcy-ft")
        if not j.success:
            a(f"  ** OPTIMIZER NOTE: {j.message}")
        a("")
        a("  4. OBSERVED vs CALIBRATED INDUCED VACUUM (joint fit, in. w.c.)")
        a("     -------- -- ---------- ------- ------")
        a(f"  {'SETTING':<16}{'PIN':<9}{'DIST(ft)':>9}{'OBSERVED':>10}{'MODEL':>10}{'MOD/OBS':>9}  NOTE")
        for (s, pin, r, ob, mv, cens) in sorted(j.residuals, key=lambda x: (x[0], x[2])):
            note = "zero reading (censored)" if cens else ""
            ratio = "" if cens or ob == 0 else f"{mv / ob:.2f}"
            a(f"  {s:<16}{pin:<9}{r:>9.1f}{ob:>10.3f}{mv:>10.4f}{ratio:>9}  {note}")
        a("")
        a("  5. RADIUS OF INFLUENCE AND WELL EFFICIENCY")
        a("     ------ -- --------- --- ---- ----------")
        a(f"  {'SETTING':<16}{'FLOW':>7}{'MODEL':>8}{'FARTHEST':>10}{'ALL PINS':>10}{'RISER':>8}{'SOIL':>8}{'RISER+':>10}")
        a(f"  {'':<16}{'scfm':>7}{'ROI ft':>8}{'PIN ft':>10}{'MEET ft':>10}{'VAC':>8}{'FACE':>8}{'ENTR.LOSS':>10}")
        for r in e["rows"]:
            a(f"  {r['setting']:<16}{r['scfm']:>7.1f}{_f(r['roi_model'], '{:.1f}'):>8}{r['roi_emp_far']:>10.0f}"
              f"{r['roi_emp_cont']:>10.0f}{_f(r['applied_vac'], '{:.1f}'):>8}{r['model_well_vac']:>8.1f}"
              f"{_f(r['riser_loss'], '{:.1f}'):>10}")
        a("  RISER VAC = measured; SOIL FACE = model vacuum at borehole wall, mid-screen;")
        a("  RISER+ENTR. LOSS = difference (well-point, riser and entrance losses).")
        a("")
        a(f"  6. PREDICTIVE MODE - ROI vs FLOW PER POINT (at {e['design'].label} conditions)")
        a("     ---------- ---- - --- -- ---- --- -----")
        a(f"  {'FLOW (scfm)':>12}{'ROI (ft)':>10}{'SOIL-FACE VAC (in.w.c.)':>26}")
        for cv in e["curve"]:
            a(f"  {cv['scfm']:>12.0f}{_f(cv['roi'], '{:.1f}'):>10}{cv['well_vac']:>26.1f}"
              f"{'   extrapolated beyond tested flows' if cv['extrapolated'] else ''}")
        def _q(q):
            return "<0.25" if q == 0 else (">150" if q == float("inf") else _f(q, "{:.1f}"))
        a("  Flow per point needed for ROI of: " + ",  ".join(
            f"{R} ft = {_q(q)} scfm" for R, q in e["flow_for_roi"].items()))
        a("  NOTE: in a leaky (slab) domain ROI grows only ~logarithmically with flow; flows outside")
        a("  the tested range are model extrapolations and must be confirmed at startup.")
        a("")
        a(f"  7. SENSITIVITY - DOMAIN THICKNESS (unknown; recalibrated at each value)")
        a("     ----------- - ------ ---------")
        a(f"  {'THICKNESS ft':>13}{'k (darcy)':>11}{'k*b (D-ft)':>12}{'ROI ft':>9}{'RMS':>7}")
        for s in e["sens"]:
            a(f"  {s['zb']:>13.2f}{s['kr_D']:>11.3g}{s['T_Dft']:>12.3g}{_f(s['roi'], '{:.1f}'):>9}{_f(s['rms']):>7}")
        a("  Permeability scales ~1/thickness, but ROI (the design quantity) is far less sensitive.")
    d = res["design"]
    a(""); a(STAR)
    a("  8. DESIGN SUMMARY")
    a("     ------ -------")
    a(f"  {'EP':<8}{'MODEL ROI':>10}{'FARTHEST':>10}{'ALL PINS':>10}{'BASIS':>8}{'FLOW':>8}{'RISER VAC':>11}")
    a(f"  {'':<8}{'ft':>10}{'PIN ft':>10}{'MEET ft':>10}{'ft':>8}{'scfm':>8}{'in. w.c.':>11}")
    for n, mod, far, emp, bas, q, v in d["per_ep"]:
        a(f"  {n:<8}{_f(mod, '{:.1f}'):>10}{far:>10.0f}{emp:>10.0f}{bas:>8.1f}{q:>8.1f}{_f(v, '{:.1f}'):>11}")
    a(f"  ROI basis = {_BASIS[cfg.roi_basis]}, at design setting ({cfg.design_setting}).")
    a(f"  Governing extraction point            : {d['governing']}")
    a(f"  Governing ROI                          : {d['roi_measured']:.1f} ft")
    a(f"  Design ROI (x {cfg.safety_factor:.2f} safety factor)        : {d['roi_design']:.1f} ft")
    a(f"  Square-grid spacing (ROI x sqrt 2)     : {d['spacing']:.1f} ft  ({d['area_per_point']:,.0f} sf per point)")
    if d.get("footprint"):
        a(f"  Treatment footprint                    : {d['footprint']:,.0f} sf")
        a(f"  Extraction points (incl. {cfg.extra_points} added for untested areas): {d['points']}")
        a(f"  Design flow / vacuum per point         : {d['flow_per_point']:.1f} scfm at {d['vac_per_point']:.1f} in. w.c. riser vacuum")
        a(f"  Total system flow (before header losses): {d['total_flow']:.0f} scfm")
    else:
        a("  Treatment footprint not provided - point count not computed.")
    a(""); a(STAR)
    a("  9. DATA-QUALITY FLAGS AND WARNINGS")
    a("     ---- ------- ----- --- --------")
    for w in res["warnings"] or ["None."]:
        words, line = w.split(), "  - "
        for wd in words:
            if len(line) + len(wd) > 76:
                a(line); line = "    "
            line += wd + " "
        a(line)
    a(""); a("  Pin distances are as entered on the field sheets; verify against the survey.")
    a("  Model results are screening-level engineering estimates and require PE review.")
    return "\n".join(L)


def plots(res):
    """Return {ep_name: png bytes}."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = {}
    cfg = res["config"]
    for e in res["eps"]:
        fig, ax = plt.subplots(figsize=(8, 5.2))
        rr, prof = e["profile"]
        cols = plt.rcParams["axes.prop_cycle"].by_key()["color"]
        for i, cd in enumerate(sorted(e["conds"], key=lambda k: k.scfm)):
            col = cols[i % len(cols)]
            ax.plot(rr, prof[cd.label], color=col, lw=1.8, label=f"model {cd.label} ({cd.scfm:.1f} scfm)")
            for (s, pin, r, ob, mv, cens) in e["joint"].residuals:
                if s != cd.label: continue
                if cens:
                    ax.plot(r, cfg.detect_limit, marker="v", ls="none", mfc="none", color=col, ms=7)
                else:
                    ax.plot(r, ob, marker="o", ls="none", color=col, ms=6)
        for p in e["ep"].pins:
            if p.pin in e["excluded"]:
                for v in p.vac.values():
                    if v not in (None, 0):
                        ax.plot(p.dist_ft, abs(v), "x", color="grey", ms=7)
        ax.axhline(cfg.target, color="k", ls="--", lw=1)
        ax.text(rr.max(), cfg.target * 1.1, f"target {cfg.target} in. w.c.", ha="right", va="bottom", fontsize=8)
        ax.set_yscale("log")
        ax.set_ylim(cfg.detect_limit * 0.5, max(5, np.nanmax([np.nanmax(v) for v in prof.values()]) * 1.5))
        ax.set_xlim(0, rr.max())
        ax.set_xlabel("Distance from extraction point (ft)")
        ax.set_ylabel("Induced vacuum (in. w.c.)")
        ax.set_title(f"{e['ep'].name}: observed (●) vs calibrated model (—); ▽ = zero reading, × = excluded",
                     fontsize=10)
        ax.grid(True, which="both", alpha=0.3)
        ax.legend(fontsize=8, loc="upper right")
        fig.tight_layout()
        b = io.BytesIO(); fig.savefig(b, format="png", dpi=150); plt.close(fig)
        out[e["ep"].name] = b.getvalue()
    return out


def excel(res, png=None):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.drawing.image import Image as XLImage
    wb = openpyxl.Workbook()
    H = Font(bold=True, color="FFFFFF"); F = PatternFill("solid", fgColor="2E5496")

    def sheet(title, header, rows, widths=None):
        ws = wb.create_sheet(title)
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = H, F
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for r in rows:
            ws.append([None if (isinstance(v, float) and not math.isfinite(v)) else v for v in r])
        for i, w in enumerate(widths or [16] * len(header), 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
        return ws

    ws = wb.active; ws.title = "Report"
    for line in text_report(res).splitlines():
        ws.append([line])
    for c in ws["A"]:
        c.font = Font(name="Consolas", size=9)
    ws.column_dimensions["A"].width = 100
    cfg = res["config"]
    sheet("Calibration", ["EP", "Data set", "kr (darcy)", "kz (darcy)", "Leakance k1/b1 (cm)",
                          "Slab k (darcy)", "RMS (ln)", "N detected", "N censored"],
          [[e["ep"].name, s, p.kr / DARCY, p.kz / DARCY, p.leak, p.leak * e["geom"].b1 * FT / DARCY,
            p.rms_ln, p.n_used, p.n_censored]
           for e in res["eps"] for s, p in list(e["per"].items()) + [("ALL (joint)", e["joint"])]])
    sheet("Pin fit", ["EP", "Setting", "Pin", "Distance (ft)", "Observed (in. w.c.)", "Model (in. w.c.)",
                      "Model/Observed", "Censored"],
          [[e["ep"].name, s, pin, r, ob, mv, (mv / ob if ob else None), cens]
           for e in res["eps"] for (s, pin, r, ob, mv, cens) in e["joint"].residuals])
    sheet("ROI & efficiency", ["EP", "Setting", "Flow (scfm)", "Riser vac (in. w.c.)", "Model soil-face vac",
                               "Riser + entrance loss", "Model ROI (ft)", "Farthest pin meeting target (ft)",
                               "All pins meet to (ft)"],
          [[e["ep"].name, r["setting"], r["scfm"], r["applied_vac"], r["model_well_vac"], r["riser_loss"],
            r["roi_model"], r["roi_emp_far"], r["roi_emp_cont"]] for e in res["eps"] for r in e["rows"]])
    sheet("ROI vs flow", ["EP", "Flow per point (scfm)", "ROI (ft)", "Soil-face vac (in. w.c.)", "Extrapolated"],
          [[e["ep"].name, c["scfm"], c["roi"], c["well_vac"], c["extrapolated"]]
           for e in res["eps"] for c in e["curve"]])
    rows = []
    for e in res["eps"]:
        rr, prof = e["profile"]
        for i, r in enumerate(rr):
            rows.append([e["ep"].name, float(r)] + [float(prof[cd.label][i]) for cd in e["conds"]])
    sheet("Profiles", ["EP", "Distance (ft)"] + [f"Model vac {cd.label}" for cd in res["eps"][0]["conds"]], rows)
    d = res["design"]
    sheet("Design", ["Item", "Value", "Units"], [
        ["Governing EP", d["governing"], ""], ["Governing ROI", d["roi_measured"], "ft"],
        ["Safety factor", cfg.safety_factor, ""], ["Design ROI", d["roi_design"], "ft"],
        ["Grid spacing (ROI x sqrt2)", d["spacing"], "ft"], ["Area per point", d["area_per_point"], "sf"],
        ["Footprint", d.get("footprint"), "sf"], ["Extraction points", d.get("points"), ""],
        ["Flow per point", d.get("flow_per_point"), "scfm"], ["Riser vacuum per point", d.get("vac_per_point"), "in. w.c."],
        ["Total flow", d.get("total_flow"), "scfm"]], [34, 14, 10])
    sheet("Inputs", ["EP", "Slab thk (ft)", "Domain thk (ft)", "Screen top (ft)", "Screen bottom (ft)",
                     "rw (ft)", "Pin depth (ft)", "Baro (in. Hg)", "Excluded pins"],
          [[e["ep"].name, e["geom"].b1, e["geom"].zb, e["geom"].zd, e["geom"].zl, e["geom"].rw,
            e["geom"].z_obs, e["ep"].baro_inHg, ", ".join(e["excluded"])] for e in res["eps"]])
    sheet("Flags", ["Warning"], [[w] for w in res["warnings"]], [140])
    if png:
        wp = wb.create_sheet("Plots")
        row = 1
        for name, b in png.items():
            img = XLImage(io.BytesIO(b)); img.width, img.height = 800, 520
            wp.add_image(img, f"A{row}"); row += 28
    b = io.BytesIO(); wb.save(b)
    return b.getvalue()
