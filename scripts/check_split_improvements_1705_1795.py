#!/usr/bin/env python3
"""Structured offline check of person-id splits (no Streamlit).

Reads move blocks (from ingest ``delegate_qa_ingest_*_moves.csv`` or a before/after
``attendance_long`` diff), then scores each ``from_id → to_id`` year span against:

| tier | source | question |
|------|--------|----------|
| A | **appointments** | Does ``appointments_1705_1795.csv`` support the target RAA (commission in span, or namesake cut before first commission)? |
| B | **unique delegates** | Is ``delegates_1700_1795_unique_20241108.json`` (old delegate files) consistent (single same-province/stem candidate fitting the span)? |
| C | **RAA** | Do RAA life years make the moved years *plausible* on ``to_id`` and *worse* on ``from_id``? |

Writes ``1705_1795/corrections/split_improvement_checks.csv`` and
``docs/CHECK_SPLIT_IMPROVEMENTS_1705_1795.md``. Use this to **review** fixes; Streamlit is
for **editing** only.

```bash
uv run python scripts/check_split_improvements_1705_1795.py
uv run python scripts/check_split_improvements_1705_1795.py --moves 1705_1795/corrections/delegate_qa_ingest_20261221_moves.csv
```
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
RC6 = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
COMM = ROOT / "1705_1795/commissions/appointments_1705_1795.csv"
UNIQUE = local_path("old_delegates") / "delegates_1700_1795_unique_20241108.json"
RAA = local_path("raa_abbrd")
RELEASE = ROOT / "release/release_20261221_rc6"
OUT_CSV = ROOT / "1705_1795/corrections/split_improvement_checks.csv"
OUT_MD = ROOT / "docs/CHECK_SPLIT_IMPROVEMENTS_1705_1795.md"
INGEST_GLOB = "delegate_qa_ingest_*_moves.csv"
PRE = {"van", "de", "der", "den", "ten", "ter", "tot", "het", "mr", "heer", "heere"}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return s.replace("y", "ij").replace("ck", "k").replace("gh", "g")


def sur_stem(name: str) -> str:
    s = re.sub(r"\(.*?\)", "", str(name)).split(",")[0]
    ws = [w for w in re.findall(r"[a-z]+", fold(s)) if w not in PRE and len(w) >= 3]
    return ws[-1][:5] if ws else ""


def parse_leefjaren(s: str) -> tuple[int | None, int | None]:
    m = re.match(r"\s*(\?|\d+)\s*-\s*(\?|\d+)\s*", str(s or ""))
    if not m:
        return None, None
    b = int(m.group(1)) if m.group(1) != "?" else None
    d = int(m.group(2)) if m.group(2) != "?" else None
    return b, d


def fits_life(born, died, year: int, min_age: int = 18) -> bool:
    if born is not None and year < born + min_age:
        return False
    if died is not None and year > died:
        return False
    return True


def impossible_share(born, died, years: pd.Series) -> float:
    if years.empty:
        return 0.0
    bad = sum(not fits_life(born, died, int(y)) for y in years)
    return bad / len(years)


def load_raa() -> pd.DataFrame:
    ab = pd.read_parquet(RAA)
    ab = ab[pd.to_numeric(ab.id_latest, errors="coerce").notna()].copy()
    ab["k"] = pd.to_numeric(ab.id_latest).astype(int).astype(str)
    num = lambda s: pd.to_numeric(s, errors="coerce")  # noqa: E731
    return ab.groupby("k").agg(
        fullname=("fullname", "first"),
        provincie=("provincie", "first"),
        born=("geboortejaar", lambda s: num(s).min()),
        died=("overlijdensjaar", lambda s: num(s).max()),
    )


def load_unique() -> pd.DataFrame:
    if not UNIQUE.exists():
        return pd.DataFrame()
    rows = json.loads(UNIQUE.read_text())
    u = pd.DataFrame(rows)
    u["RAA_nr"] = u.RAA_nr.astype(str)
    born, died = zip(*u.leefjaren.map(parse_leefjaren))
    u["born"], u["died"] = born, died
    u["stem"] = u.name.map(sur_stem)
    return u


def latest_moves_csv() -> Path | None:
    corr = ROOT / "1705_1795/corrections"
    hits = sorted(corr.glob(INGEST_GLOB), reverse=True)
    return hits[0] if hits else None


def unique_candidates(
    unique: pd.DataFrame, stem_row, from_id: str, y0: int, y1: int, to_id: str,
) -> tuple[int, bool]:
    if unique.empty or stem_row is None:
        return 0, False
    prov = str(stem_row.provincie)
    stem = sur_stem(stem_row.fullname)
    if not stem:
        return 0, False
    years = {y0, y1, (y0 + y1) // 2}
    sub = unique[(unique.provincie == prov) & (unique.stem == stem)]
    sub = sub[sub.RAA_nr != str(from_id)]
    fit_ids = []
    for r in sub.itertuples():
        if all(fits_life(r.born, r.died, y) for y in years):
            fit_ids.append(r.RAA_nr)
    fit_ids = list(dict.fromkeys(fit_ids))
    return len(fit_ids), str(to_id) in fit_ids


def appointment_checks(comm: pd.DataFrame, to_id: str, y0: int, y1: int, from_fc, to_fc) -> dict:
    sub = comm[comm.raa_id.astype(str) == str(to_id)]
    in_span = sub[(sub.year >= y0) & (sub.year <= y1)]
    span_match = len(in_span) > 0
    namesake_cut = bool(to_fc and int(to_fc) > y1)
    strip_before_from = bool(from_fc and y1 < int(from_fc))
    return {
        "commission_in_span": span_match,
        "namesake_before_to_first_commission": namesake_cut,
        "span_wholly_before_from_first_commission": strip_before_from,
        "n_commissions_in_span": len(in_span),
    }


def verdict_row(row: dict) -> tuple[str, str]:
    if row["to_impossible_pct"] > 5:
        return "contradicts", f"target impossible in {row['to_impossible_pct']:.0f}% of moved years"
    res_ids = str(row.get("appointment_resolution_ids", "") or "").strip()
    if res_ids and res_ids.lower() not in {"nan", "none"}:
        return "supported", "appointments (resolution ids)"
    if row["commission_in_span"] or row["namesake_before_to_first_commission"]:
        return "supported", "appointments"
    if row["unique_n_candidates"] == 1 and row["unique_includes_to"]:
        return "supported", "unique single candidate"
    if row["from_impossible_pct"] > 50 and row["to_impossible_pct"] < 5:
        return "plausible", "RAA life years improved"
    if row["unique_n_candidates"] > 1 and row["unique_includes_to"]:
        return "plausible", "one of several unique candidates"
    if row.get("evidence_source") == "delegate_qa_manual":
        return "weak", "manual QA only"
    return "unrated", "insufficient hooks"


def md_table(df: pd.DataFrame, n: int = 25) -> str:
    d = df.head(n)
    cols = list(d.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in d.itertuples(index=False):
        out.append("| " + " | ".join("" if pd.isna(v) else str(v).replace("|", "/") for v in row) + " |")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--moves", type=Path, default=None, help="ingest moves CSV (default: latest)")
    ap.add_argument("--attendance", type=Path, default=RC6)
    ap.add_argument("--min-rows", type=int, default=10, help="skip smaller move blocks")
    ap.add_argument("--release", type=Path, default=RELEASE)
    args = ap.parse_args()

    moves_path = args.moves or latest_moves_csv()
    if not moves_path or not moves_path.is_file():
        raise SystemExit("no moves CSV; run ingest_delegate_qa_bake_1705_1795.py first or pass --moves")

    moves = pd.read_csv(moves_path, dtype={"from_id": str, "to_id": str})
    moves = moves[moves.rows >= args.min_rows].copy()
    comm = pd.read_csv(COMM, dtype={"raa_id": str}) if COMM.exists() else pd.DataFrame()
    raa = load_raa()
    unique = load_unique()

    g_to_name = {}
    del_path = args.release / "delegates_1705_1795_20261221.json"
    if del_path.exists():
        for d in json.load(open(del_path)):
            g_to_name[d["id"]] = d.get("delegate_name", "")

    att = pd.read_parquet(args.attendance, columns=["j", "delegate_id"]) if args.attendance.exists() else None

    rows: list[dict] = []
    for r in moves.itertuples(index=False):
        fid, tid = str(r.from_id), str(r.to_id)
        if fid.startswith("{") or tid.startswith("{"):
            continue
        y0, y1 = int(r.year_from), int(r.year_to)
        to_r = raa.loc[tid] if tid in raa.index else None
        from_r = raa.loc[fid] if fid in raa.index else None
        stem_row = from_r if from_r is not None else to_r

        years_moved = pd.Series(range(y0, y1 + 1))
        to_imp = impossible_share(
            None if to_r is None else to_r.born, None if to_r is None else to_r.died, years_moved
        ) * 100
        from_imp = impossible_share(
            None if from_r is None else from_r.born, None if from_r is None else from_r.died, years_moved
        ) * 100

        from_fc = r.from_first_commission_year if hasattr(r, "from_first_commission_year") else ""
        to_fc = r.to_first_commission_year if hasattr(r, "to_first_commission_year") else ""
        try:
            from_fc_i = int(from_fc) if str(from_fc).isdigit() else None
        except Exception:
            from_fc_i = None
        try:
            to_fc_i = int(to_fc) if str(to_fc).isdigit() else None
        except Exception:
            to_fc_i = None

        appt = appointment_checks(comm, tid, y0, y1, from_fc_i, to_fc_i)
        u_n, u_ok = unique_candidates(unique, stem_row, fid, y0, y1, tid)

        rec = {
            "from_id": fid,
            "to_id": tid,
            "g_id_from": getattr(r, "g_id_from", ""),
            "g_id_to": getattr(r, "g_id_to", ""),
            "name_from": g_to_name.get(str(getattr(r, "g_id_from", "")), ""),
            "name_to": g_to_name.get(str(getattr(r, "g_id_to", "")), ""),
            "rows": int(r.rows),
            "year_from": y0,
            "year_to": y1,
            "to_impossible_pct": round(to_imp, 1),
            "from_impossible_pct": round(from_imp, 1),
            "unique_n_candidates": u_n,
            "unique_includes_to": u_ok,
            "appointment_resolution_ids": getattr(r, "appointment_resolution_ids", ""),
            "evidence_note": getattr(r, "evidence", ""),
            "evidence_source": getattr(r, "evidence_source", ""),
            **appt,
        }
        v, why = verdict_row(rec)
        rec["verdict"] = v
        rec["verdict_why"] = why
        rows.append(rec)

    out = pd.DataFrame(rows).sort_values(["verdict", "rows"], ascending=[True, False])
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_CSV, index=False)

    vc = out.verdict.value_counts()
    lines = [
        "# 1705–1795: check split improvements (offline)",
        "",
        f"Generated {date.today().isoformat()} by `scripts/check_split_improvements_1705_1795.py`.",
        f"Moves: `{moves_path.relative_to(ROOT)}` ({len(moves)} blocks ≥ {args.min_rows} rows).",
        f"Attendance: `{args.attendance.relative_to(ROOT)}`.",
        "",
        "**Use this report and the CSV to audit fixes.** Streamlit is for applying corrections, not for",
        "structured evidence review.",
        "",
        "## Verdict counts",
        "",
        "| verdict | blocks | rows |",
        "|---|---:|---:|",
    ]
    for v in ("supported", "plausible", "weak", "unrated", "contradicts"):
        if v not in vc.index:
            continue
        sub = out[out.verdict == v]
        lines.append(f"| {v} | {int((out.verdict == v).sum())} | {int(sub.rows.sum()):,} |")

    lines += [
        "",
        "## Evidence tiers (per block)",
        "",
        "- **appointments** — `commission_in_span` or `namesake_before_to_first_commission`",
        "- **unique** — same province + surname stem in `delegates_1700_1795_unique_20241108.json`",
        "- **RAA** — `from_impossible_pct` vs `to_impossible_pct` on the moved year span",
        "",
        "## Supported (appointments or unique)",
        "",
        md_table(out[out.verdict == "supported"][
            ["from_id", "to_id", "rows", "year_from", "year_to", "verdict_why",
             "appointment_resolution_ids", "unique_n_candidates"]
        ]),
        "",
        "## Contradicts (fix or revert)",
        "",
    ]
    contra = out[out.verdict == "contradicts"]
    lines.append(md_table(contra) if len(contra) else "_none_")
    lines += [
        "",
        "## Weak (manual QA only; needs notes or extra sources)",
        "",
        md_table(out[out.verdict == "weak"][
            ["from_id", "to_id", "g_id_from", "g_id_to", "rows", "year_from", "year_to", "evidence_note"]
        ]),
        "",
        f"Full table: `{OUT_CSV.relative_to(ROOT)}`.",
        "",
    ]
    OUT_MD.write_text("\n".join(lines))
    print(f"wrote {len(out)} checks -> {OUT_CSV}")
    print(f"wrote {OUT_MD}")
    print(vc.to_string())


if __name__ == "__main__":
    main()