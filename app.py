"""AIR2D-Py GUI.   Run:  streamlit run app.py"""
import io, os, tempfile, zipfile
import pandas as pd
import streamlit as st
from air2d.parser import parse_workbook
from air2d.model import Geometry
from air2d.engine import Config, run
from air2d.report import text_report, plots, excel
from air2d import __version__

st.set_page_config(page_title="AIR2D-Py pilot test analysis", layout="wide")
st.title("AIR2D-Py: sub-slab pilot test calibration and design")
st.caption(f"v{__version__} · Python port of USGS AIR2D v3.1 (Baehr & Joss) · Baehr & Hult (1991) analytical solutions")

up = st.file_uploader("Upload pilot-test field workbook (.xlsx). Tabs named EP-1, EP-2, ... are analyzed.",
                      type=["xlsx", "xlsm"])
if not up:
    st.info("Each EP tab needs a **Flow Setting** table (volts, applied vacuum, extracted flow scfm) and a "
            "**Monitoring Pin** table (distance + one Vacuum column per setting). Labels are found by text, "
            "so rows/pins can be added or removed. Any number of EPs is supported.")
    st.stop()

with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
    f.write(up.getvalue()); path = f.name
try:
    pt = parse_workbook(path)
except Exception as ex:
    st.error(f"Could not parse workbook: {ex}"); st.stop()
finally:
    os.unlink(path)

st.success(f"Parsed **{len(pt.eps)}** extraction points: {', '.join(e.name for e in pt.eps)} — "
           f"{pt.project} ({pt.project_no}), test date {pt.test_date}")

# ---------------- sidebar: analysis options ---------------------------------
sb = st.sidebar
sb.header("Analysis options")
model = sb.radio("Domain model", ["hantush", "open"], format_func=lambda m: {
    "hantush": "Beneath slab (leaky confining unit, Hantush)", "open": "Open to atmosphere"}[m])
target = sb.number_input("Target induced vacuum at ROI (in. w.c.)", 0.001, 0.05, pt.target_inwc, 0.001, format="%.3f")
labels = [s.label for s in pt.eps[0].settings]
ds = sb.selectbox("Design setting", ["lowest", "highest"] + labels)
basis = sb.selectbox("ROI basis", ["model_capped", "model", "empirical", "lesser"], format_func=lambda b: {
    "model_capped": "Model ROI capped at farthest pin meeting target",
    "model": "Model ROI (may extrapolate)",
    "empirical": "Distance to which all pins meet target",
    "lesser": "Lesser of model and all-pins"}[b])
sf = sb.number_input("ROI safety factor", 0.5, 1.0, 0.9, 0.05)
fp = sb.number_input("Treatment footprint (sf)", 0.0, 1e7, float(pt.footprint_sf or 0), 500.0)
extra = sb.number_input("Added points for untested areas", 0, 50, 0)
ar = sb.number_input("Anisotropy kr/kz (fixed)", 0.1, 100.0, 1.0, 0.5)
wb_ = sb.checkbox("Constrain model ≤ measured riser vacuum", True)
const = sb.radio("Constants", ["modern", "legacy"], help="'legacy' = values hard-coded in AIR2D.FOR")

# ---------------- geometry ---------------------------------------------------
st.subheader("1. Geometry (ft) — not on the field sheets; edit per EP")
st.caption("Depths are below the bottom of the slab. Domain thickness = air-permeable layer (sub-base/fill) "
           "thickness; the report includes a sensitivity run at ½× and 2× this value.")
gdf = pd.DataFrame([dict(EP=e.name, slab=0.5, layer=3.0, screen_top=0.05, screen_bottom=1.0,
                         well_radius=0.083, pin_depth=0.1) for e in pt.eps]).set_index("EP")
gdf = st.data_editor(gdf, width="stretch")

# ---------------- data review / exclusions -----------------------------------
st.subheader("2. Field data review")
excluded = {}
for e in pt.eps:
    with st.expander(f"{e.name} — {e.location}  ·  baro {e.baro_inHg:.2f} in. Hg  ·  {len(e.pins)} pins", expanded=False):
        sdf = pd.DataFrame([dict(Setting=s.label, Volts=s.volts, **{"Riser vac (in. w.c.)": s.applied_vac_inwc,
                                 "Flow (scfm)": s.flow_scfm, "Temp (F)": s.temp_F}) for s in e.settings])
        st.dataframe(sdf, hide_index=True, width="stretch")
        pdf = pd.DataFrame([dict(Pin=p.pin, **{"Dist (ft)": p.dist_ft}, **{s: p.vac.get(s) for s in [x.label for x in e.settings]},
                                 Note=p.note) for p in e.pins])
        st.dataframe(pdf, hide_index=True, width="stretch")
        for w in e.warnings:
            st.warning(w)
        excluded[e.name] = set(st.multiselect(f"Exclude pins from {e.name} calibration",
                                              [p.pin for p in e.pins], key=f"ex_{e.name}"))
for w in pt.warnings:
    if not any(w in e.warnings for e in pt.eps):
        st.warning(w)

# ---------------- run --------------------------------------------------------
if st.button("Run calibration and design", type="primary"):
    try:
        geom = {ep: Geometry(r.screen_top, r.screen_bottom, r.layer, r.well_radius, r.slab, r.pin_depth)
                for ep, r in gdf.iterrows()}
        cfg = Config(geometry=geom, model=model, anisotropy=ar, well_bound=wb_, target=target,
                     excluded=excluded, design_setting=ds, roi_basis=basis, safety_factor=sf,
                     footprint_sf=fp or None, extra_points=int(extra), constants=const)
        with st.spinner("Calibrating..."):
            res = run(pt, cfg)
            st.session_state["res"] = res
            st.session_state["png"] = plots(res)
    except Exception as ex:
        st.error(f"Run failed: {ex}")

res = st.session_state.get("res")
if res:
    png = st.session_state["png"]
    d = res["design"]
    st.subheader("3. Design summary")
    c = st.columns(5)
    c[0].metric("Governing EP", d["governing"])
    c[1].metric("Design ROI", f"{d['roi_design']:.1f} ft")
    c[2].metric("Grid spacing", f"{d['spacing']:.1f} ft")
    c[3].metric("Extraction points", d.get("points", "—"))
    c[4].metric("Total flow", f"{d['total_flow']:.0f} scfm" if d.get("total_flow") else "—")
    st.subheader("4. Calibration plots")
    cols = st.columns(min(2, len(png)))
    for i, (k, v) in enumerate(png.items()):
        cols[i % len(cols)].image(v, caption=k)
    st.subheader("5. Report")
    txt = text_report(res)
    st.code(txt, language=None)
    base = os.path.splitext(up.name)[0]
    xb = excel(res, png)
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(f"{base}_AIR2D.txt", txt)
        zf.writestr(f"{base}_AIR2D.xlsx", xb)
        for k, v in png.items():
            zf.writestr(f"{base}_{k}.png", v)
    b = st.columns(3)
    b[0].download_button("Download report (.txt)", txt, f"{base}_AIR2D.txt")
    b[1].download_button("Download results (.xlsx)", xb, f"{base}_AIR2D.xlsx")
    b[2].download_button("Download all (.zip)", z.getvalue(), f"{base}_AIR2D.zip")
