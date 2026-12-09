"""Streamlit host for the Generic FMEA Generator.

The interactive page (flow diagram, editors, password-gated run) lives in index.html.
Python runs the same engine server-side as an independent counter-check.
"""
import csv, io, json, sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "pipeline"))
from fmea_engine import COLUMNS, load_inputs, run  # noqa: E402

st.set_page_config(page_title="Generic FMEA Generator", page_icon="🛠️", layout="wide")
st.markdown("<style>.block-container{padding-top:1rem;padding-bottom:0;max-width:1320px}</style>",
            unsafe_allow_html=True)

if hasattr(st, "iframe"):          # Streamlit ≥ 1.5x: auto-sizes to the page height
    st.iframe(ROOT / "index.html", height="content")
else:                              # older Streamlit fallback
    import streamlit.components.v1 as components
    components.html((ROOT / "index.html").read_text(encoding="utf-8"), height=2350, scrolling=True)


@st.cache_data
def python_crosscheck():
    onto = json.loads((ROOT / "output" / "ontology.json").read_text(encoding="utf-8"))
    rows, log = run(onto, load_inputs())
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS)
    w.writeheader()
    w.writerows(rows)
    return rows, log, buf.getvalue()


with st.expander("Python counter-check (default inputs, server-side engine)"):
    rows, log, text = python_crosscheck()
    pri = {p: sum(r["priority"] == p for r in rows) for p in ("High", "Medium", "Low")}
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("FMEA rows", len(rows))
    c2.metric("High", pri["High"])
    c3.metric("Medium", pri["Medium"])
    c4.metric("Low", pri["Low"])
    st.caption("These figures should equal the browser's first (default) run. "
               "Edited inputs are only computed in the browser.")
    for level, fl, msg in log:
        st.write(f"**{level.upper()}** · {fl} – {msg}")
    st.download_button("Download default FMEA (Python engine)", text, "fmea_default.csv", "text/csv")
