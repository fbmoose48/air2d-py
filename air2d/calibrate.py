"""Permeability calibration (replaces AIR2D OP1-OP4 hill-descending search).

Unknowns (isotropic default, as AIR2D OP3):  log10 kr  and  log10 leakance (k1/b1).
Optional fixed anisotropy ratio kr/kz.

Objective options
  'log'    : residual = ln(model vacuum / observed vacuum) at each pin  [default]
             -> each pin weighted equally regardless of magnitude (pins span
                ~3 orders of magnitude, so absolute residuals would let the
                nearest pin dominate).
  'legacy' : residual = phi_model - phi_obs (normalized pressure squared),
             the AIR2D CHIY objective, reported for back-comparison.
Readings of 0 (below gauge resolution) are treated as CENSORED: they only
contribute if the model predicts more than the detection limit there.
Missing readings ('-', blank) are ignored.  Robust soft-L1 loss limits the
pull of single bad readings; flagged pins can also be excluded explicitly.
"""
from dataclasses import dataclass, field
import numpy as np
from scipy.optimize import least_squares
from .model import Geometry, phi, vacuum_inwc, scfm_to_mass, MODERN, DARCY, FT


@dataclass
class Obs:
    setting: str
    pin: str
    r_ft: float
    vac: float | None      # positive in. w.c.; 0 => non-detect
    censored: bool


@dataclass
class Condition:
    """One flow setting: what the model needs to know."""
    label: str
    qm: float               # g/s, negative = extraction
    T_K: float
    atm: float
    scfm: float
    applied_vac_inwc: float | None


@dataclass
class FitResult:
    kr: float
    kz: float
    leak: float
    log_sd: tuple           # 1-sigma in log10 units (kr, leak)
    rms_ln: float
    n_used: int
    n_censored: int
    success: bool
    message: str
    residuals: list = field(default_factory=list)   # (setting, pin, r, obs, model)


def build(ep, excluded=(), detect_limit=0.001, c=MODERN):
    conds, obs = [], []
    atm = ep.baro_inHg / c.INHG_PER_ATM
    for s in ep.settings:
        T = ((s.temp_F if s.temp_F is not None else 68.0) - 32) / 1.8 + 273.15
        conds.append(Condition(s.label, -scfm_to_mass(s.flow_scfm, c), T, atm,
                               s.flow_scfm, s.applied_vac_inwc))
        for p in ep.pins:
            if p.pin in excluded or (s.label, p.pin) in excluded:
                continue
            v = p.vac.get(s.label)
            if v is None:
                continue
            v = abs(v)
            obs.append(Obs(s.label, p.pin, p.dist_ft, v, v < detect_limit))
    return conds, obs


def _model_vac(theta, conds, obs, geom, ar, model, c):
    kr = 10 ** theta[0]
    leak = 10 ** theta[1] if model == "hantush" else 0.0
    out = np.empty(len(obs))
    for cd in conds:
        idx = [i for i, o in enumerate(obs) if o.setting == cd.label]
        if not idx:
            continue
        r = np.array([obs[i].r_ft for i in idx])
        out[idx] = vacuum_inwc(r, geom.z_obs, geom, kr, kr / ar, leak, cd.qm, cd.T_K, cd.atm, model, c)
    return out


def fit(conds, obs, geom: Geometry, ar=1.0, model="hantush", objective="log",
        detect_limit=0.001, c=MODERN, settings=None, well_bound=True):
    """well_bound: the measured riser vacuum is an UPPER BOUND on the vacuum at
    the borehole wall (riser/entrance losses can only add to it).  If True, a
    one-sided penalty keeps the calibrated model from exceeding it."""
    if settings is not None:
        conds = [cd for cd in conds if cd.label in settings]
        obs = [o for o in obs if o.setting in settings]
    det = [o for o in obs if not o.censored]
    nfree = 2 if model == "hantush" else 1
    if len(det) < nfree + 1:
        return FitResult(np.nan, np.nan, np.nan, (np.nan, np.nan), np.nan, len(det),
                         len(obs) - len(det), False, "Too few detected pin readings to calibrate.")

    def resid(th):
        th = th if model == "hantush" else np.array([th[0], 0.0])
        m = _model_vac(th, conds, obs, geom, ar, model, c)
        res = []
        for mv, o in zip(m, obs):
            if not np.isfinite(mv) or mv <= 0:
                res.append(25.0); continue           # infeasible / wrong sign
            if o.censored:
                res.append(max(0.0, np.log(mv / detect_limit)))
            elif objective == "log":
                res.append(np.log(mv / o.vac))
            else:   # legacy: difference in (P/Patm)^2, scaled to ~O(1)
                cd = next(k for k in conds if k.label == o.setting)
                pa = cd.atm * c.INWC_PER_ATM
                res.append(((1 - mv / pa) ** 2 - (1 - o.vac / pa) ** 2) * 1e4)
        if well_bound:
            kr_, lk_ = 10 ** th[0], (10 ** th[1] if model == "hantush" else 0.0)
            tmp = FitResult(kr_, kr_ / ar, lk_, (0, 0), 0, 0, 0, True, "")
            for cd in conds:
                if cd.applied_vac_inwc:
                    wv = well_vacuum(tmp, cd, geom, model, c)
                    res.append(3.0 * max(0.0, np.log(wv / cd.applied_vac_inwc)) if np.isfinite(wv) and wv > 0 else 25.0)
        return np.array(res)

    best = None
    starts = [(a, b) for a in (-8.0, -6.5, -5.0) for b in (-12.5, -10.5, -8.5)] \
        if model == "hantush" else [(a,) for a in (-9, -8, -7, -6, -5)]
    for x0 in starts:
        try:
            r = least_squares(resid, np.array(x0, float), loss="soft_l1", f_scale=0.5,
                              bounds=([-13, -20][:nfree], [-2, -3][:nfree]), x_scale=1.0)
        except Exception:
            continue
        if best is None or r.cost < best.cost:
            best = r
    th = best.x if model == "hantush" else np.array([best.x[0], 0.0])
    # 1-sigma in log10 space from the Jacobian
    J = best.jac
    dof = max(1, len(obs) - nfree)
    s2 = 2 * best.cost / dof
    try:
        cov = np.linalg.inv(J.T @ J) * s2
        sd = tuple(np.sqrt(np.diag(cov))) + ((np.nan,) if nfree == 1 else ())
    except np.linalg.LinAlgError:
        sd = (np.nan, np.nan)
    m = _model_vac(th, conds, obs, geom, ar, model, c)
    rows, lr = [], []
    for mv, o in zip(m, obs):
        rows.append((o.setting, o.pin, o.r_ft, o.vac, float(mv), o.censored))
        if not o.censored and mv > 0:
            lr.append(np.log(mv / o.vac))
    kr = 10 ** th[0]
    return FitResult(kr, kr / ar, 10 ** th[1] if model == "hantush" else 0.0, sd,
                     float(np.sqrt(np.mean(np.square(lr)))) if lr else np.nan,
                     len(det), len(obs) - len(det), bool(best.success), best.message, rows)


def roi(fr: FitResult, cd: Condition, geom, target=0.004, model="hantush", c=MODERN, rmax=1000.0):
    """Radius (ft) at pin depth where predicted vacuum falls to target."""
    from scipy.optimize import brentq
    f = lambda r: vacuum_inwc(r, geom.z_obs, geom, fr.kr, fr.kz, fr.leak, cd.qm, cd.T_K, cd.atm, model, c)[0] - target
    lo = geom.rw * 1.01
    while not np.isfinite(f(lo)):          # infeasible (P < 0) near well at huge flows
        lo *= 1.5
        if lo > rmax:
            return float("nan")
    if f(lo) < 0:
        return 0.0
    if f(rmax) > 0:
        return float("inf")
    return brentq(lambda x: f(x), lo, rmax, xtol=0.01)


def well_vacuum(fr, cd, geom, model="hantush", c=MODERN):
    """Predicted vacuum at the borehole wall, mid-screen (AIR2D WELL.OUT)."""
    z = (geom.zd + geom.zl) / 2
    return float(vacuum_inwc(geom.rw * 1.0001, z, geom, fr.kr, fr.kz, fr.leak, cd.qm, cd.T_K, cd.atm, model, c)[0])


def with_flow(cd: Condition, scfm, c=MODERN):
    return Condition(f"{scfm:g} scfm", -scfm_to_mass(scfm, c), cd.T_K, cd.atm, scfm, None)
