"""Compare two persons of a review pair: their RAA careers side by side, with the days of the pair's moved rows.

    uv run --project ~/develop/dighum_template/packages/table_editor \
        streamlit run apps/pair_compare.py --server.address 127.0.0.1 --server.port 8602 -- \
        [review/review_reassignments_1705_1795.xlsx]

Open with ?code=<RAA id>&review=<RAA id> (the `compare` links on the pairs tab), or pick a pair in the sidebar.
Separate from the RAA app on purpose: it reads the RAA export (raa_convert/extab.pkl) and the review workbook.
Each day of a moved row links to its sitting in Goetgevonden.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORKBOOK = ROOT / "review/review_reassignments_1705_1795.xlsx"
SG_COLOR, OTHER_COLOR, ROW_COLOR = "#257de0", "#f47230", "#6b6b6b"  # categorical slots 1-2; rows in text grey


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@st.cache_resource
def raa():
    return _load("add_raa_evidence", ROOT / "scripts/add_raa_evidence.py").Raa()


@st.cache_resource
def links():
    return _load("add_app_links", ROOT / "scripts/add_app_links.py")


@st.cache_data
def workbook(path: str):
    return pd.read_excel(path, sheet_name="pairs"), pd.read_excel(path, sheet_name="rows")


def main() -> None:
    st.set_page_config(page_title="pair compare", layout="wide")
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    path = Path(args[0]) if args else WORKBOOK
    pairs, rows = workbook(str(path))
    R = raa()
    q = st.query_params
    labels = [f"{c} → {r}: {a} → {b} ({n} rows)" for c, r, a, b, n in
              zip(pairs["delegate_id_code"], pairs["delegate_id_review"], pairs["code person"], pairs["review person"], pairs["rows"])]
    default = 0
    if "code" in q and "review" in q:
        hit = [i for i, (c, r) in enumerate(zip(pairs["delegate_id_code"], pairs["delegate_id_review"]))
               if str(c) == q["code"] and str(r) == q["review"]]
        default = hit[0] if hit else 0
    i = st.sidebar.selectbox("pair", range(len(labels)), index=default, format_func=lambda k: labels[k])
    pr = pairs.iloc[i]
    c, r = R.pid(pr["delegate_id_code"]), R.pid(pr["delegate_id_review"])
    st.query_params.update({"code": str(pr["delegate_id_code"]), "review": str(pr["delegate_id_review"])})
    if c is None or r is None:
        st.warning("this pair has no RAA id on one side")
        return
    st.title(f"{R.label(c)}  vs  {R.label(r)}")
    if "raa_summary" in pairs:
        st.caption(pr["raa_summary"])

    g = rows[(rows["delegate_id_code"].map(R.pid) == c) & (rows["delegate_id_review"].map(R.pid) == r)].copy()
    g["day"] = pd.to_datetime(g["date"].astype(str).str[:10], errors="coerce")

    lanes = []
    for who, pid in (("code", c), ("review", r)):
        cr = R.career(pid)
        if len(cr):
            cr["lane"] = f"{who}: {R.label(pid)}"
            cr["kind"] = cr["sg"].map({True: "Staten-Generaal", False: "other office"})
            lanes.append(cr)
    if not lanes:
        st.warning("no RAA terms for either person")
        return
    career = pd.concat(lanes, ignore_index=True)
    lo = min(career["start"].min(), g["day"].min() if len(g) else career["start"].min()) - pd.DateOffset(years=2)
    hi = max(career["end"].max(), g["day"].max() if len(g) else career["end"].max()) + pd.DateOffset(years=2)
    x = alt.X("start:T", title=None, scale=alt.Scale(domain=[lo, hi]))
    bars = alt.Chart(career).mark_bar(height=10, cornerRadius=4).encode(
        x=x, x2="end:T",
        y=alt.Y("lane:N", title=None, sort=None),
        yOffset=alt.YOffset("institution:N"),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["Staten-Generaal", "other office"], range=[SG_COLOR, OTHER_COLOR]),
                        legend=alt.Legend(title=None, orient="top")),
        tooltip=["institution", "function", "province", alt.Tooltip("start:T", format="%Y-%m-%d"),
                 alt.Tooltip("end:T", format="%Y-%m-%d"), "open_end"],
    )
    days = g.dropna(subset=["day"]).assign(lane="moved rows", start=lambda d: d["day"])
    ticks = alt.Chart(days).mark_tick(color=ROW_COLOR, thickness=2, size=16).encode(
        x=x, y=alt.Y("lane:N", sort=None),
        tooltip=[alt.Tooltip("day:T", format="%Y-%m-%d"), "lowerpattern"],
    )
    life = []
    for who, pid in (("code", c), ("review", r)):
        b, d, h = R.life(pid)
        for y, what in ((b, "born"), (d, "died")):
            if y:
                life.append({"start": pd.Timestamp(int(y), 7, 1), "lane": f"{who}: {R.label(pid)}",
                             "what": what + (" (hypothetical)" if h else "")})
    rules = alt.Chart(pd.DataFrame(life)).mark_point(shape="diamond", size=80, filled=True, color="#191919").encode(
        x=x, y=alt.Y("lane:N", sort=None), tooltip=["what", alt.Tooltip("start:T", format="%Y")]) if life else None
    chart = bars + ticks + (rules if rules is not None else alt.Chart(pd.DataFrame()).mark_point())
    st.altair_chart(chart.properties(height=90 * (len(lanes) + 1)).interactive(bind_y=False), width="stretch")
    st.caption("Bars: RAA terms (blue: Staten-Generaal; orange: other offices; hover for the institution). "
               "Grey ticks (lane 'moved rows'): one per sitting day on which the review moved this name from the code's "
               "person to the review's person; do they fall inside either man's SG terms and lifetime? "
               "Diamonds: birth and death (hypothetical where the RAA has none).")

    first = links().first_resolutions(links().FLAT, int(g["day"].dt.year.min()), int(g["day"].dt.year.max())) if len(g) else {}
    show = g[["date", "lowerpattern", "code_sg", "review_sg", "code_alive", "review_alive", "code_name", "review_name"]
             if "code_sg" in g else ["date", "lowerpattern"]].copy()
    show.insert(1, "app", [(links().app_link(d, first) or (None, None))[1] for d in g["date"]])
    st.subheader(f"{len(g)} moved rows")
    st.dataframe(show, hide_index=True, width="stretch",
                 column_config={"app": st.column_config.LinkColumn(display_text=r"date-(\d{4}-\d{2}-\d{2}-session-\d+)")})
    with st.expander("career tables"):
        for cr in lanes:
            st.markdown(f"**{cr['lane'].iloc[0]}**")
            st.dataframe(cr.drop(columns=["lane"]).sort_values("start"), hide_index=True, width="stretch")


main()
