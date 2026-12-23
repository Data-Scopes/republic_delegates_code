# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "tabulate", "openpyxl"]
# ///
"""How well does the RAA cover the delegates of the States General, 1705–1795, per province? For the data
sheet (user, 2026-12-22: "how many of the delegates per province are in the raa"). Read-only.

Two sides:
  attendance  persons linked in the build's attendance lists, counted only when attested on at least one
              row without a life problem (dead / under 18 / outside the hypothetical life), so that wrong
              links do not add persons; province from the build's person table, else from the RAA
  RAA         persons with an SG term as deputy (gedeputeerde, ordinaris or extraordinaris; not the staff)
              that overlaps 1705–1795 (dates or years; an open end runs to the next term, at most 3 years);
              shown with and without the terms as extraordinaris (Gelderland had many); province from the term, else
              the most frequent province of the person's other RAA offices, else the attendance side

Per province (a person is matched whatever province each side gives him; recall counts on the attending
side's province, precision on the RAA side's):
  in RAA         share of the attending delegates that are in the RAA at all (RAA persoon id; the added
                 delegates ``republic_add_*`` are not)
  recall         share of the attending delegates that the RAA has as SG members (any SG term in the period)
  precision      share of the RAA's SG members (period, province) that are seen attending
  F1             of recall and precision
The same per person-year: attended years against the years an RAA SG term covers (person-years).

Writes ``1705_1795/audit/<DATE>/raa_coverage.md`` and ``raa_coverage.csv``.
Run: ``uv run scripts/raa_coverage_1705_1795.py --date 20261222_recovered``
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
Y0, Y1 = 1705, 1795
PROBLEMS = {"dead", "under_18", "hyp_outside"}


def f1(p: float, r: float) -> float:
    return 0.0 if p + r == 0 else 2 * p * r / (p + r)


def scores(att: dict, raa_sg: dict, in_raa: set) -> dict:
    """att, raa_sg: key -> province (key = person, or (person, year)); in_raa: keys whose person is in the RAA."""
    out = {}
    allA, allR = set(att), set(raa_sg)
    for pv in sorted(set(att.values()) | set(raa_sg.values())):
        A = {k for k, v in att.items() if v == pv}
        R = {k for k, v in raa_sg.items() if v == pv}
        # a person is matched whatever province each side gives him: recall on the attending side's
        # province, precision on the RAA side's
        rec = len(A & allR) / len(A) if A else 0.0
        prec = len(R & allA) / len(R) if R else 0.0
        out[pv] = {"attending": len(A), "in RAA": len(A & in_raa), "RAA SG": len(R),
                   "attending with RAA SG term": len(A & allR), "RAA SG seen attending": len(R & allA),
                   "in RAA %": round(100 * len(A & in_raa) / len(A), 1) if A else 0.0,
                   "recall": round(rec, 3), "precision": round(prec, 3), "F1": round(f1(prec, rec), 3)}
    A, R = allA, allR
    both = A & R
    rec, prec = (len(both) / len(A) if A else 0.0), (len(both) / len(R) if R else 0.0)
    out["all"] = {"attending": len(A), "in RAA": len(A & in_raa), "RAA SG": len(R),
                  "attending with RAA SG term": len(both), "RAA SG seen attending": len(both),
                  "in RAA %": round(100 * len(A & in_raa) / len(A), 1) if A else 0.0,
                  "recall": round(rec, 3), "precision": round(prec, 3), "F1": round(f1(prec, rec), 3)}
    return out


DEPUTY = re.compile(r"^(?:ordinaris |extraordinaris )?gedeputeerde$")


def deputy_terms(raa) -> dict[int, list]:
    """RAA SG terms as deputy: pid -> [begin, end, province, extraordinaris]. Dates where the RAA has them,
    else years; open ends and gaps closed as in ``Raa.terms`` (``close_terms``)."""
    from add_raa_evidence import close_terms, day
    a = raa.a[raa.a["instelling_id"].isin(raa.sg_ids)]
    out: dict[int, list] = defaultdict(list)
    for t in a.itertuples():
        f = str(raa.func.get(t.functie_id, "") or "").strip().lower()
        if not DEPUTY.match(f):
            continue
        b = day(t.beginjaar, t.beginmaand, t.begindag)
        if b is None:
            continue
        e = day(t.eindjaar, t.eindmaand, t.einddag, end=True)
        pv = raa.gew.get(t.gewest_id) if pd.notna(t.gewest_id) else (raa.prov.get(t.provincie_id) if pd.notna(t.provincie_id) else None)
        out[t.pid].append([b, e, pv if pv and pv != "-" else None, f.startswith("extraordinaris")])
    for pid, ts in out.items():
        close_terms(ts, raa.life(pid)[1], raa.open_cap, raa.bridge_days)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    a = ap.parse_args(argv)
    audit = ROOT / "1705_1795/audit" / a.date
    from add_raa_evidence import Raa
    raa = Raa()
    x = pd.read_parquet(audit / "remaining_problems_rows.parquet", columns=["src_row", "j", "delegate_id", "type"])
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{a.date}.parquet",
                        columns=["src_row", "provincie"])
    x = x.merge(b, on="src_row", how="left")
    x["delegate_id"] = x["delegate_id"].astype(str)
    x = x[x["delegate_id"].str.fullmatch(r"\d+|republic_add_\d+")]
    good = x[~x["type"].isin(PROBLEMS)]
    canon = lambda p: str(raa.pid(p)) if p.isdigit() else p

    def career_province(pid: int):
        c = raa.career(pid)
        pv = [v for v in c["province"] if v] if len(c) else []
        return Counter(pv).most_common(1)[0][0] if pv else None

    # RAA side: SG deputies (ordinary and extraordinary; not the staff) and person-years with a province
    terms = deputy_terms(raa)

    def raa_side(extra: bool):
        rp_, rpy = {}, {}
        for pid, ts in terms.items():
            ts = [t for t in ts if t[1].year >= Y0 and t[0].year <= Y1 and (extra or not t[3])]
            for b0, e, pv, _ in ts:
                pv = pv or career_province(pid)
                for y in range(max(Y0, b0.year), min(Y1, e.year) + 1):
                    rpy.setdefault((str(pid), y), pv)
                rp_.setdefault(str(pid), pv)
        return rp_, rpy

    raa_p, raa_py = raa_side(True)
    raa_p_o, raa_py_o = raa_side(False)

    # attendance side
    good = good.assign(pid=good["delegate_id"].map(canon))
    prov = good.groupby("pid")["provincie"].agg(lambda s: s.dropna().iloc[0].split(";")[0] if s.notna().any() else None)
    s = lambda v: v if isinstance(v, str) and v.strip() else None
    raa_p, raa_py, raa_p_o, raa_py_o = ({k: s(v) for k, v in d.items()} for d in (raa_p, raa_py, raa_p_o, raa_py_o))
    att_p = {p: (s(pv) or raa_p.get(p) or "unknown") for p, pv in prov.items()}
    for d in (raa_p, raa_p_o):
        for k, v in list(d.items()):
            if v is None:
                d[k] = att_p.get(k, "unknown")
    for d, dp in ((raa_py, raa_p), (raa_py_o, raa_p_o)):
        for k, v in list(d.items()):
            if v is None:
                d[k] = dp.get(k[0], "unknown")
    att_py = {(p, int(y)): att_p[p] for p, y in good[["pid", "j"]].drop_duplicates().itertuples(index=False)}
    in_raa = {p for p in att_p if p.isdigit() and int(p) in raa.p.index}
    in_raa_py = {k for k in att_py if k[0] in in_raa}

    tab = lambda a_, r_, i_: pd.DataFrame(scores(a_, r_, i_)).T.rename_axis("province").reset_index()
    P, PY = tab(att_p, raa_p, in_raa), tab(att_py, raa_py, in_raa_py)
    PO, PYO = tab(att_p, raa_p_o, in_raa), tab(att_py, raa_py_o, in_raa_py)
    pd.concat([P.assign(level="person", raa="all deputies"), PY.assign(level="person-year", raa="all deputies"),
               PO.assign(level="person", raa="ordinary terms only"),
               PYO.assign(level="person-year", raa="ordinary terms only")]).to_csv(audit / "raa_coverage.csv", index=False)
    added = sorted(p for p in att_p if not p.isdigit())
    md = [f"# RAA coverage of the SG delegates 1705–1795, build {a.date}", "",
          "Attending: persons linked on at least one attendance row without a life problem. RAA SG: persons "
          "with an SG term in the RAA overlapping 1705–1795. Recall = attending delegates the RAA has as SG "
          "members; precision = RAA SG members seen attending; F1 of the two. `in RAA %` = attending delegates "
          f"that are in the RAA at all ({len(added)} added delegates are not).", "",
          "RAA side: SG deputies only (gedeputeerde, ordinaris and extraordinaris gedeputeerde; not the staff: "
          "griffier, commies, agent, advocaat-fiscaal). Gelderland especially had many extraordinaris deputies "
          "(294 persons in the RAA), who sat only now and then; the second pair of tables leaves terms as "
          "extraordinaris out.", "",
          "## Persons, all deputies", "", P.to_markdown(index=False), "",
          "## Person-years, all deputies", "", PY.to_markdown(index=False), "",
          "## Persons, ordinary terms only", "", PO.to_markdown(index=False), "",
          "## Person-years, ordinary terms only", "", PYO.to_markdown(index=False), "",
          "Missing RAA terms (Holland and Zeeland especially) lower recall; RAA members who sat in the SG but "
          "were not attested (missed by the parser, absent, or linked to another person) lower precision.", ""]
    (audit / "raa_coverage.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
