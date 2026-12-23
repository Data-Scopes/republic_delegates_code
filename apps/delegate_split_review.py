"""Audit delegate generation splits (1705–1795) — table editor, not occurrence editing.

Machine scores live in ``1705_1795/corrections/split_improvement_checks.csv`` (from
``scripts/check_split_improvements_1705_1795.py``). This app is for **your** confirm /
revert / defer verdicts only; it does not change attendance. Same pattern as
``republic_sittings/apps/head_dating_review.py`` and ``secret_pairing_review.py``.

    cd ~/develop/republic_delegates_data
    uv run --with streamlit streamlit run apps/delegate_split_review.py --server.port 8505

Edit occurrences in ``~/develop/streamlit_worksheet``; audit blocks here.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps"))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from trifecta_editor import table_editor  # noqa: E402

CHECKS = ROOT / "1705_1795/corrections/split_improvement_checks.csv"
REVIEW = ROOT / "1705_1795/corrections/split_improvement_review.csv"
MOVES = ROOT / "1705_1795/corrections"

HUMAN_VERDICTS = ["confirm", "revert", "defer", "unsure"]

GOETGEVONDEN = "https://app.goetgevonden.nl/detail/urn:republic:inv-3806-date-"


def _v(x):
    import math

    if x is None or (isinstance(x, float) and math.isnan(x)) or (isinstance(x, str) and not x.strip()):
        return None
    return x


def block_id(r: dict) -> str:
    return f"{r['from_id']}|{r['to_id']}|{r['year_from']}|{r['year_to']}"


def load_review() -> dict[str, dict]:
    if not REVIEW.exists():
        return {}
    df = pd.read_csv(REVIEW, dtype=str).fillna("")
    return {str(r.block_id): r.to_dict() for r in df.itertuples(index=False)}


def save_review(records: dict[str, dict]) -> None:
    REVIEW.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(records.values(), key=lambda r: (-int(r.get("rows", 0) or 0), r.get("block_id", "")))
    pd.DataFrame(rows).to_csv(REVIEW, index=False)


@st.cache_data(show_spinner="loading split checks …")
def load_checks(stamp: float) -> pd.DataFrame:
    if not CHECKS.exists():
        return pd.DataFrame()
    df = pd.read_csv(CHECKS, dtype=str).fillna("")
    rev = load_review()
    df["block_id"] = df.apply(
        lambda r: f"{r['from_id']}|{r['to_id']}|{r['year_from']}|{r['year_to']}", axis=1,
    )
    df["human_verdict"] = df.block_id.map(lambda k: rev.get(k, {}).get("human_verdict", ""))
    df["note"] = df.block_id.map(lambda k: rev.get(k, {}).get("note", ""))
    return df


def resolution_links(res_ids: str) -> list[str]:
    out: list[str] = []
    for rid in str(res_ids or "").split(";"):
        rid = rid.strip()
        if not rid or rid.lower() == "nan":
            continue
        # session-3793-num-146-resolution-6 → date from moves/comm often separate; link by search URN fragment
        out.append(f"urn:republic:{rid}")
    return out


def main() -> None:
    T = table_editor()
    st.set_page_config(page_title="delegate splits audit", layout="wide", initial_sidebar_state="expanded")
    st.markdown("<style>section[data-testid='stSidebar']{width:36rem !important}</style>", unsafe_allow_html=True)
    st.title("1705–1795: audit generation splits")
    st.markdown(
        "Machine **verdict** comes from `check_split_improvements_1705_1795.py` (appointments, unique delegates, RAA). "
        "Your **human_verdict** records whether you accept the move block. "
        "**confirm** = keep in release; **revert** = undo in Streamlit and re-bake; **defer** = decide later."
    )
    stamp = CHECKS.stat().st_mtime if CHECKS.exists() else 0.0
    df = load_checks(stamp)
    if df.empty:
        st.error(f"No checks file at `{CHECKS.relative_to(ROOT)}`. Run:\n\n"
                 "`uv run python scripts/check_split_improvements_1705_1795.py`")
        return
    st.caption(f"{len(df):,} move blocks · checks mtime {datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()} · "
               f"verdicts → `{REVIEW.relative_to(ROOT)}`")

    show = df.copy()
    show["span"] = show.year_from + "–" + show.year_to
    cols = [
        "block_id", "verdict", "rows", "span", "from_id", "to_id", "name_from", "name_to",
        "to_impossible_pct", "from_impossible_pct", "unique_n_candidates", "unique_includes_to",
        "appointment_resolution_ids", "evidence_note", "verdict_why",
        "human_verdict", "note",
    ]
    show = show[[c for c in cols if c in show.columns]]

    spec = T.TableSpec(
        key="block_id",
        columns=[
            T.Column("block_id", width="medium", hidden=True),
            T.Column("verdict", width="small", help="machine tier: supported / plausible / weak / contradicts"),
            T.Column("rows", kind="int", width="small"),
            T.Column("span", width="small"),
            T.Column("from_id", width="small"),
            T.Column("to_id", width="small"),
            T.Column("name_from", width="medium"),
            T.Column("name_to", width="medium"),
            T.Column("to_impossible_pct", width="small"),
            T.Column("from_impossible_pct", width="small"),
            T.Column("unique_n_candidates", kind="int", width="small"),
            T.Column("unique_includes_to", kind="bool", width="small"),
            T.Column("appointment_resolution_ids", width="large"),
            T.Column("evidence_note", width="large"),
            T.Column("verdict_why", width="medium"),
            T.Column("human_verdict", kind="choice", options=HUMAN_VERDICTS, editable=True, width="medium"),
            T.Column("note", editable=True, width="medium"),
        ],
        filters=[
            T.ChoiceFilter("verdict", "machine verdict"),
            T.MissingFilter("human_verdict", "only without your verdict"),
            T.SearchFilter(["name_from", "name_to", "from_id", "to_id"], "person / id"),
        ],
        height=480,
        query=True,
        bulk=True,
    )
    by_id = show.set_index("block_id").to_dict("index")
    review_store = load_review()

    def save(full: pd.DataFrame) -> None:
        before = show.set_index("block_id")
        changed = False
        for _, x in full.iterrows():
            bid = x["block_id"]
            if bid not in before.index:
                continue
            old = before.loc[bid]
            if _v(x.get("human_verdict")) == _v(old.get("human_verdict")) and _v(x.get("note")) == _v(old.get("note")):
                continue
            rec = {k: str(old[k]) for k in old.index}
            rec["block_id"] = bid
            rec["human_verdict"] = _v(x.get("human_verdict")) or ""
            rec["note"] = _v(x.get("note")) or ""
            rec["reviewed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            review_store[bid] = rec
            changed = True
        if changed:
            save_review(review_store)
            load_checks.clear()

    T.edit_table(show, spec, on_save=save, ns="delegate_splits")

    with st.sidebar:
        bids = list(by_id.keys())
        if not bids:
            return
        pick = st.selectbox(
            "block detail",
            bids,
            format_func=lambda b: f"{by_id[b].get('rows')} rows · {by_id[b].get('span')} · "
                                  f"{by_id[b].get('from_id')}→{by_id[b].get('to_id')} · {by_id[b].get('verdict')}",
        )
        r = by_id[pick]
        st.markdown(f"**{r.get('name_from', '')}** → **{r.get('name_to', '')}**")
        st.markdown(f"G: `{r.get('g_id_from', '')}` → `{r.get('g_id_to', '')}` · machine **{r.get('verdict')}** ({r.get('verdict_why')})")
        st.markdown(f"RAA impossible %: from **{r.get('from_impossible_pct')}** → to **{r.get('to_impossible_pct')}**")
        st.markdown(f"Unique candidates (mid-span): **{r.get('unique_n_candidates')}** · target in set: **{r.get('unique_includes_to')}**")
        if r.get("evidence_note"):
            st.caption(r["evidence_note"])
        res = r.get("appointment_resolution_ids", "")
        if res:
            st.markdown("**Appointment resolution ids**")
            for urn in resolution_links(res):
                st.markdown(f"- `{urn}`")
        latest_moves = sorted(MOVES.glob("delegate_qa_ingest_*_moves.csv"), reverse=True)
        if latest_moves:
            st.caption(f"Move log: `{latest_moves[0].relative_to(ROOT)}`")
        ing = sorted(MOVES.glob("delegate_qa_ingest_*.json"), reverse=True)
        if ing:
            meta = json.loads(ing[0].read_text())
            st.caption(f"Ingest bake sha: `{meta.get('bake_sha256', '')[:16]}…`")


main()