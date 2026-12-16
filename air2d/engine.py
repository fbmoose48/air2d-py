"""Run the full AIR2D-Py analysis on a parsed pilot test."""
from dataclasses import dataclass, field, asdict
import math
import numpy as np
from scipy.optimize import brentq
from .model import Geometry, MODERN, LEGACY, DARCY, FT, vacuum_inwc
from .calibrate import build, fit, roi, well_vacuum, with_flow


@dataclass
class Config:
    geometry: dict                      # EP name -> Geometry
    model: str = "hantush"              # 'hantush' (slab = leaky confining unit) or 'open'
    anisotropy: float = 1.0             # kr/kz, fixed
    objective: str = "log"
    well_bound: bool = True
    detect_limit: float = 0.001         # in. w.c.; 0 readings are censored below this
    target: float = 0.004               # in. w.c. at ROI
    excluded: dict = field(default_factory=dict)  # EP -> set of pin names
    design_setting: str = "lowest"      # 'lowest' | 'highest' | exact setting label
    roi_basis: str = "model_capped"     # 'model_capped' | 'model' | 'empirical' | 'lesser'
    safety_factor: float = 0.9
    footprint_sf: float | None = None
    extra_points: int = 0               # e.g., separate slab areas not tested
    constants: str = "modern"


def _empirical_roi(ep, label, target, excluded):
    """Farthest pin meeting target, and distance to which ALL read pins meet it."""
    pins = [p for p in ep.pins if p.pin not in excluded and p.vac.get(label) is not None]
    meets = [p.dist_ft for p in pins if abs(p.vac[label]) >= target]
    far = max(meets) if meets else 0.0
    cont = 0.0
    for d in sorted({p.dist_ft for p in pins}):
        ring = [p for p in pins if p.dist_ft == d]
        if all(abs(p.vac[label]) >= target for p in ring):
            cont = d
        else:
            break
    return far, cont


def _flow_for_roi(fr, cd, geom, R, target, model, c):
    f = lambda q: roi(fr, with_flow(cd, q, c), geom, target, model, c) - R
    try:
        if f(0.25) > 0: return 0.0           # reported as "< 0.25"
        if f(150) < 0: return float("inf")   # not achievable at <= 150 scfm
        return brentq(f, 0.25, 150, xtol=0.05)
    except Exception:
        return float("nan")


def run(pt, cfg: Config):
    c = LEGACY if cfg.constants == "legacy" else MODERN
    out = {"project": pt.project, "project_no": pt.project_no, "test_date": pt.test_date,
           "warnings": list(pt.warnings), "eps": [], "config": cfg}
    for ep in pt.eps:
        g = cfg.geometry[ep.name]
        ge = g.check()
        if ge:
            raise ValueError(f"{ep.name}: " + " ".join(ge))
        excl = set(cfg.excluded.get(ep.name, ()))
        conds, obs = build(ep, excl, cfg.detect_limit, c)
        kw = dict(ar=cfg.anisotropy, model=cfg.model, objective=cfg.objective,
                  detect_limit=cfg.detect_limit, c=c, well_bound=cfg.well_bound)
        joint = fit(conds, obs, g, **kw)
        per = {cd.label: fit(conds, obs, g, settings=[cd.label], **kw) for cd in conds}
        if cfg.design_setting == "lowest":
            dcd = min(conds, key=lambda k: k.scfm)
        elif cfg.design_setting == "highest":
            dcd = max(conds, key=lambda k: k.scfm)
        else:
            dcd = next(k for k in conds if k.label == cfg.design_setting)
        rows = []
        for cd in sorted(conds, key=lambda k: k.scfm):
            far, cont = _empirical_roi(ep, cd.label, cfg.target, excl)
            wv = well_vacuum(joint, cd, g, cfg.model, c)
            rows.append(dict(setting=cd.label, scfm=cd.scfm, applied_vac=cd.applied_vac_inwc,
                             model_well_vac=wv,
                             riser_loss=(cd.applied_vac_inwc - wv) if cd.applied_vac_inwc else None,
                             roi_model=roi(joint, cd, g, cfg.target, cfg.model, c),
                             roi_emp_far=far, roi_emp_cont=cont,
                             kr_D=per[cd.label].kr / DARCY, leak=per[cd.label].leak,
                             rms=per[cd.label].rms_ln, n=per[cd.label].n_used))
        curve = []
        tested = (min(k.scfm for k in conds), max(k.scfm for k in conds))
        for q in (5, 10, 15, 20, 25, 30, 40, 50, 60):
            cq = with_flow(dcd, q, c)
            curve.append(dict(scfm=q, roi=roi(joint, cq, g, cfg.target, cfg.model, c),
                              well_vac=well_vacuum(joint, cq, g, cfg.model, c),
                              extrapolated=not (tested[0] * 0.8 <= q <= tested[1] * 1.2)))
        need = {R: _flow_for_roi(joint, dcd, g, R, cfg.target, cfg.model, c) for R in (25, 30, 40, 50)}
        sens = []
        for fac in (0.5, 1.0, 2.0):
            g2 = Geometry(g.zd, min(g.zl, g.zb * fac), g.zb * fac, g.rw, g.b1, min(g.z_obs, g.zb * fac))
            if g2.zl <= g2.zd: continue
            f2 = fit(conds, obs, g2, **kw)
            sens.append(dict(zb=g2.zb, kr_D=f2.kr / DARCY, T_Dft=f2.kr / DARCY * g2.zb,
                             roi=roi(f2, dcd, g2, cfg.target, cfg.model, c), rms=f2.rms_ln))
        # profile for plotting / tables
        rr = np.unique(np.concatenate([np.geomspace(max(g.rw * 1.5, 0.5), 150, 60),
                                       [p.dist_ft for p in ep.pins]]))
        prof = {cd.label: vacuum_inwc(rr, g.z_obs, g, joint.kr, joint.kz, joint.leak,
                                      cd.qm, cd.T_K, cd.atm, cfg.model, c) for cd in conds}
        out["eps"].append(dict(ep=ep, geom=g, excluded=sorted(excl), joint=joint, per=per,
                               rows=rows, design=dcd, curve=curve, flow_for_roi=need,
                               sens=sens, profile=(rr, prof), conds=conds))
    # ---- design synthesis -------------------------------------------------
    d = {}
    picks = []
    for e in out["eps"]:
        row = next(r for r in e["rows"] if r["setting"] == e["design"].label)
        emp = row["roi_emp_cont"]
        mod = row["roi_model"]
        far = row["roi_emp_far"]
        basis = {"model": mod,
                 "model_capped": min(mod, far) if far > 0 else mod,   # no extrapolation past data
                 "empirical": emp,
                 "lesser": min(mod, emp) if emp > 0 else mod}[cfg.roi_basis]
        picks.append((e["ep"].name, mod, far, emp, basis, row["scfm"], row["applied_vac"]))
    d["per_ep"] = picks
    gov = min(picks, key=lambda p: p[4])
    d["governing"] = gov[0]
    d["roi_measured"] = gov[4]
    d["roi_design"] = gov[3] * cfg.safety_factor
    d["spacing"] = d["roi_design"] * math.sqrt(2)
    d["area_per_point"] = d["spacing"] ** 2
    fp = cfg.footprint_sf or pt.footprint_sf
    d["footprint"] = fp
    if fp and d["roi_design"] > 0:
        d["points"] = math.ceil(fp / d["area_per_point"]) + cfg.extra_points
        d["flow_per_point"] = max(p[5] for p in picks)
        d["vac_per_point"] = max((p[6] or 0) for p in picks)
        d["total_flow"] = d["points"] * d["flow_per_point"]
    out["design"] = d
    for e in out["eps"]:
        j = e["joint"]
        if np.isfinite(j.rms_ln) and j.rms_ln > 0.7:
            out["warnings"].append(f"{e['ep'].name}: calibration scatter is high (RMS {j.rms_ln:.2f} ln units, "
                                   f"~x{math.exp(j.rms_ln):.1f}); review flagged pins / distances.")
        for r in e["rows"]:
            if r["riser_loss"] is not None and r["riser_loss"] < -0.05 * r["applied_vac"]:
                out["warnings"].append(f"{e['ep'].name} {r['setting']}: model vacuum at borehole wall "
                                       f"({r['model_well_vac']:.1f}) exceeds measured riser vacuum "
                                       f"({r['applied_vac']:.1f} in. w.c.) - geometry (rw, screen, layer "
                                       "thickness) or pin distances likely inconsistent.")
            if r["roi_model"] > 1.25 * max(r["roi_emp_far"], 1) and r["setting"] == e["design"].label:
                out["warnings"].append(f"{e['ep'].name} {r['setting']}: model ROI ({r['roi_model']:.0f} ft) "
                                       f"exceeds farthest pin meeting target ({r['roi_emp_far']:.0f} ft) by >25% "
                                       "- model is extrapolating beyond observed pins.")
    return out
