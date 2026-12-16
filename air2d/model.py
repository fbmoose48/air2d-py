"""Analytical axisymmetric air-flow solutions (Baehr & Hult, 1991, WRR).

Ported from AIR2D.FOR subroutines FSIN (domain open to atmosphere, eq. 56)
and FCOS (domain beneath a leaky confining unit, Hantush approximation, eq. 49).
All internal units are CGS, as in the original:  cm, g, s, K, permeability cm^2.

Differences from the Fortran (documented, intentional):
  * Bessel K0/K1 from SciPy (exponentially scaled, k0e/k1e) instead of the
    Abramowitz & Stegun polynomial fits (rel. diff <= 1.7e-7) -- also removes
    the underflow (0/0) the polynomials hit at large arguments.
  * Series are summed vectorised in blocks until the relative change in the
    sum is < tol (same convergence test as the Fortran, applied per block).
"""
from dataclasses import dataclass
import numpy as np
from scipy.special import k0e, k1e

# ---- physical constants -----------------------------------------------------
@dataclass(frozen=True)
class Constants:
    RG: float = 8.314462e7        # g cm^2 / s^2 / mol / K
    WAIR: float = 28.96           # g/mol
    VAS: float = 1.813e-4         # air viscosity, g/cm/s at TVAS
    TVAS: float = 293.15          # K
    STDATM: float = 1013250.0     # g/cm/s^2 per atm
    INWC_PER_ATM: float = 406.782 # in. water (4 degC) per atm
    INHG_PER_ATM: float = 29.9213

MODERN = Constants()
# values hard-coded in AIR2D.FOR v3.1 (kept for back-comparison runs)
LEGACY = Constants(RG=8.314e7, WAIR=28.8, VAS=1.76e-4, TVAS=293.15,
                   STDATM=1013200.0, INWC_PER_ATM=406.38, INHG_PER_ATM=29.92)

FT = 30.48            # cm per ft
DARCY = 9.869233e-9   # cm^2 per darcy
SCFM_TO_CM3S = 28316.8466 / 60.0


@dataclass
class Geometry:
    """Geometry in feet. Depths measured downward from the BOTTOM of the
    confining unit (slab) for the leaky model, or ground surface (open model)."""
    zd: float          # top of screen / open interval
    zl: float          # bottom of screen
    zb: float          # bottom of air-permeable domain (thickness of layer)
    rw: float          # effective well (borehole) radius
    b1: float = 0.5    # confining-unit (slab) thickness
    z_obs: float = 0.1 # depth of monitoring pins below slab

    def cgs(self):
        return {k: getattr(self, k) * FT for k in ("zd", "zl", "zb", "rw", "b1", "z_obs")}

    def check(self):
        errs = []
        if not (0 <= self.zd < self.zl <= self.zb):
            errs.append("Require 0 <= screen top < screen bottom <= domain bottom.")
        if self.rw <= 0:
            errs.append("Well radius must be > 0.")
        if not (0 <= self.z_obs <= self.zb):
            errs.append("Pin depth must lie within the domain.")
        return errs


def air_viscosity(T_K, c=MODERN):
    return c.VAS * np.sqrt(T_K / c.TVAS)          # same scaling as AIR2D


def scfm_to_mass(scfm, c=MODERN, T_std_F=68.0, P_std_inHg=29.92):
    """Standard volumetric flow -> mass flow (g/s)."""
    T = (T_std_F - 32) / 1.8 + 273.15
    P = P_std_inHg / c.INHG_PER_ATM * c.STDATM
    rho = P * c.WAIR / (c.RG * T)
    return scfm * SCFM_TO_CM3S * rho


def _kratio(a, b):
    """K0(a)/K1(b) without underflow, a >= b > 0."""
    return k0e(a) / k1e(b) * np.exp(b - a)


def _series(term_fn, shape, tol, nmax, block=256):
    """Sum term_fn(n) for n = 1, 2, ... in growing blocks until the last term
    is negligible relative to the running sum (AIR2D test: |dS/S| < RER)."""
    total = np.zeros(shape)
    n0 = 1
    while n0 <= nmax:
        n = np.arange(n0, min(n0 + block, nmax + 1), dtype=float)
        t = term_fn(n)
        total = total + t.sum(axis=0)
        last = np.abs(t[-8:]).max(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            rel = np.where(total != 0, last / np.abs(total), 0.0)
        if np.all(rel < tol):
            break
        n0 += block
        block = min(block * 2, 65536)
    return total


def phi(r_ft, z_ft, geom: Geometry, kr, kz, leak, qm, T_K, atm,
        model="hantush", c=MODERN, tol=1e-6, nmax=200000):
    """Normalized pressure squared, (P/Patm)^2, at (r, z).

    kr, kz  : horizontal / vertical permeability, cm^2
    leak    : leakance k1/b1 of confining unit, cm (cm^2 / cm). Ignored if open.
    qm      : mass flow, g/s, NEGATIVE for extraction (AIR2D convention QM*DINJ)
    T_K     : average air temperature, K
    atm     : prevailing barometric pressure, atm
    """
    g = geom.cgs()
    r = np.atleast_1d(np.asarray(r_ft, float)) * FT
    z = np.broadcast_to(np.asarray(z_ft, float) * FT, r.shape)
    zd, zl, zb, rw = g["zd"], g["zl"], g["zb"], g["rw"]
    r = np.maximum(r, rw * 1.0001)
    va = air_viscosity(T_K, c)
    qs = qm * va * c.RG * T_K / c.WAIR
    atmsq = (atm * c.STDATM) ** 2
    u6 = np.sqrt(kr / kz)
    u7, u8 = r / u6, rw / u6

    if model == "open":                      # FSIN, eq. 56
        f3 = 2.0 * qs / (np.pi ** 2 * (zl - zd) * rw)
        def term(n):
            xm = (n - 0.5)[:, None]
            xbm = xm * np.pi / zb
            v1 = np.cos(xm * np.pi * zd / zb) - np.cos(xm * np.pi * zl / zb)
            return v1 * _kratio(xbm * u7, xbm * u8) / (xbm * xm) * np.sin(xm * np.pi * z / zb)
        s = _series(term, r.shape, tol, nmax)
        return 1.0 + f3 * u6 / (kr * atmsq) * s

    # FCOS, Hantush leaky, eq. 49
    if leak <= 0:
        raise ValueError("leakance must be > 0 for the leaky model")
    f1 = qs / (np.pi * rw)
    f2 = 2.0 / (np.pi * (zl - zd))
    u3 = leak / (kz * zb)
    def term(n):
        nn = n[:, None]
        xbn = np.sqrt(nn ** 2 * (np.pi / zb) ** 2 + u3)
        v1 = np.sin(nn * np.pi * zl / zb) - np.sin(nn * np.pi * zd / zb)
        return v1 * _kratio(xbn * u7, xbn * u8) / (xbn * nn) * np.cos(nn * np.pi * z / zb)
    s = _series(term, r.shape, tol, nmax)
    x0 = np.sqrt(u3)
    v6 = _kratio(x0 * u7, x0 * u8) / (zb * x0)
    return 1.0 + f1 * u6 / (kr * atmsq) * (v6 + f2 * s)


def vacuum_inwc(r_ft, z_ft, geom, kr, kz, leak, qm, T_K, atm, model="hantush", c=MODERN):
    """Induced vacuum (positive number, in. w.c.) at (r, z)."""
    p = phi(r_ft, z_ft, geom, kr, kz, leak, qm, T_K, atm, model, c)
    p = np.where(p > 0, p, np.nan)            # infeasible (P<0) -> NaN
    return atm * (1.0 - np.sqrt(p)) * c.INWC_PER_ATM
