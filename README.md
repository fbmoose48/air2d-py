# AIR2D-Py

Python port of USGS **AIR2D v3.1** (Baehr & Joss, 1994) with an Excel-upload GUI for
sub-slab / SVE pilot tests. It calibrates air permeability and slab leakance to monitoring-pin
vacuums, predicts the vacuum field and radius of influence (ROI), and produces an
AIR2D-style design report.

## Install (once)
    pip install -r requirements.txt

## Run
- **GUI:** double-click `run_air2d.bat` (or run `streamlit run app.py`). A browser tab opens.
  Upload the field workbook, check the geometry and pin exclusions, then click **Run**.
- **Command line:**
  `python -m air2d.cli pilot.xlsx -o results --exclude EP-2:MWVP5,MWVP6 --extra-points 1`
  (`python -m air2d.cli -h` lists all options.)

## Workbook requirements (found by label text, not cell address)
- Any number of tabs named `EP-1`, `EP-2`, ... `EP-n`.
- Each EP tab needs a **Flow Setting** table with Volts, Applied Vacuum (in. Hg or in. w.c.,
  taken from the header), Extracted Flow (scfm), and optionally Temp (°F).
- Each EP tab needs a **Monitoring Pin** table with an `Est. Dist.` column and a `Vacuum`
  sub-column under each setting header. Setting headers are matched to the flow table by
  voltage or by Low/Med/High.
- Optional: `Baro (start)`/`Baro (end)` (in. Hg); `Project / Site`, `Roux Project No.`,
  and `Test Date` on any tab; `Treatment footprint (sf)` on any tab.
- In pin cells, `-` or blank means not read and is ignored. `0` means a non-detect and is
  treated as censored below 0.001 in. w.c.

## Method (what changed from AIR2D.FOR, and why)
| Item | AIR2D.FOR | AIR2D-Py |
|---|---|---|
| Solutions | FSIN (open, eq. 56), FCOS (Hantush, eq. 49), FTAN | FSIN and FCOS ported; FTAN not yet |
| Bessel K0/K1 | A&S polynomials (underflow at large arg.) | SciPy scaled `k0e/k1e`; agree to ≤1.7e-7 |
| Calibration | Hill-descent on Σ(Δφ)², per flow rate | Least squares on ln(vacuum), robust loss, censored zeros, joint fit across settings plus per-setting fits; legacy objective is available |
| Riser vacuum | Not used in full-scale mode | Optional upper bound: the vacuum at the borehole wall cannot exceed the measured riser vacuum |
| Constants | Hard-coded (e.g., 1 atm = 1,013,200 dyn/cm²) | Modern values; `legacy` option reproduces the old ones |
| Input/output | Fixed-column text and prompts | Excel parser plus text, xlsx, and png reports |

**Verification:** `python tests/test_vs_fortran_port.py` compares the vectorized solutions with a
line-by-line port of FCOS/FSIN that uses the original Bessel polynomials. The worst relative
difference in vacuum is 4e-5 (at r = 0.5 ft, from the Fortran's early series termination).
**Pending:** a baseline from the compiled original (`gfortran -std=legacy air2d.for`) on
reference input files.

## Inputs not on the field sheet (GUI geometry table)
These are the slab thickness, the air-permeable layer thickness below the slab, the well-point
open interval, the effective borehole radius, and the pin depth. Permeability scales roughly
with 1/(layer thickness), so the report recalibrates at ½× and 2× the entered thickness. ROI,
the design quantity, is much less sensitive to it.

## Design logic (default)
ROI at the design setting is the calibrated-model ROI, capped at the farthest pin that meets
the target (no extrapolation beyond observed data). The design ROI is the smallest such ROI
across the EPs times the safety factor (0.9). Points are placed on a square grid at ROI×√2,
and the point count is footprint ÷ spacing², plus any points added for untested areas.

Results are engineering estimates; verify pin distances against the survey.

This software and related material (data and documentation) are made available by the U.S. Geological Survey (USGS) to be used in the public interest and the advancement of science. You may, without any fee or cost, use, copy, modify, or distribute this software, and any derivative works thereof, and its supporting documentation, subject to the USGS software User's Rights Notice.

## Software User Rights Notice

This software has been approved for release by the U.S. Geological Survey (USGS). Although the software has been subjected to rigorous review, the USGS reserves the right to update the software as needed pursuant to further analysis and review. No warranty, expressed or implied, is made by the USGS or the U.S. Government as to the functionality of the software and related material nor shall the fact of release constitute any such warranty. Furthermore, the software is released on condition that neither the USGS nor the U.S. Government shall be held liable for any damages resulting from its authorized or unauthorized use.
