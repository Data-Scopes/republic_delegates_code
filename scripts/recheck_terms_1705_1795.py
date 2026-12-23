# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""Re-check the decided review-the-rest groups after the SG terms grew (2026-12-22: gaps of up to 3 years
between two terms of one man closed; open ends still at most 3 years; user: "the terms were longer than you
calculated"). A choice is in doubt when another fitting candidate (alive and 18+ on all the group's days, the
name fits) has an SG term on some of the group's days under the new terms but had none under the old ones:
"the only one in the SG" may no longer hold. A rival whose name fits the form worse (lordship, as in step L of
``rule_choice_1705_1795.py``) does not count. New terms: gaps closed and open terms carried on by the man's own
attendance (``Raa.extend_by_attendance``).

    uv run scripts/recheck_terms_1705_1795.py          # writes review/recheck_terms_1705_1795.csv, prints counts

Who decided (from the note): rule (rule_choice), part A (accept-a, machine), user (the decide view or a mark).
Nothing is changed: the list goes to the user (doubtful cases to the user).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from add_raa_evidence import Raa, attested_days  # noqa: E402
from decide_view_1705_1795 import parse_candidates  # noqa: E402
from rule_choice_1705_1795 import name_score  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REST = ROOT / "review" / "review_rest_1705_1795.xlsx"
OUT = ROOT / "review" / "recheck_terms_1705_1795.csv"
DATE = "20261222_recovered"     # the build whose fine rows carry open terms on


def decided_by(note: str) -> str:
    n = str(note)
    if "rule " in n:
        return "rule"
    if "part A" in n:
        return "part A (machine)"
    return "user"


def share(raa, pid, days) -> float:
    return sum(raa.in_sg(pid, d) for d in days) / len(days)


def main() -> int:
    new, old = Raa(), Raa(open_cap=3, bridge_days=0)
    print(f"open terms carried on by attendance: {new.extend_by_attendance(attested_days(new, DATE))}")
    new.build_index()
    G = pd.read_excel(REST, sheet_name="groups", dtype=str).fillna("")
    G = G[G["verdict"].isin(["accept", "other", "keep"])]
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    days_of = R.assign(t=pd.to_datetime(R["date"])).groupby("key")["t"].agg(lambda s: sorted(set(s))).to_dict()
    out = []
    for g in G.to_dict("records"):
        days = days_of.get(g["key"], [])
        if not days:
            continue
        chosen = {"accept": g["suggestion"], "other": g["chosen_id"], "keep": g["current_id"]}[g["verdict"]]
        cp = new.pid(chosen)
        if cp is None:
            continue
        cur = new.pid(g["current_id"])
        ids = {int(c["id"]) for c in parse_candidates(g["candidates"])} | set(new.by_name(g["form"]))
        others = [c for c in ids if c not in (cp, cur) and all(new.alive(c, d) is True for d in days)]
        cs = name_score(new, cp, g["form"])[0]      # a worse name fit (lordship) is no rival: step L
        grew = [(c, share(new, c, days)) for c in others if share(new, c, days) > 0 and share(old, c, days) == 0
                and name_score(new, c, g["form"])[0] >= cs]
        if not grew:
            continue
        out.append({"key": g["key"], "rows": int(g["rows"]), "form": g["form"], "first": g["first"], "last": g["last"],
                    "decided_by": decided_by(g["note"]), "verdict": g["verdict"], "chosen_id": str(cp),
                    "chosen": new.label(cp), "chosen_sg_old": round(share(old, cp, days), 2),
                    "chosen_sg_new": round(share(new, cp, days), 2),
                    "now_also_sg": "; ".join(f"{c} {new.label(c)} ({s:.0%} of the days)" for c, s in grew),
                    "now_also_sg_ids": " ".join(str(c) for c, _ in grew), "note": g["note"]})
    D = pd.DataFrame(out).sort_values(["decided_by", "rows"], ascending=[True, False])
    D.to_csv(OUT, index=False)
    print(f"decided groups checked: {len(G)}, rows {int(G['rows'].astype(int).sum())}")
    print(f"in doubt (another candidate has an SG term now): {len(D)} groups, {int(D['rows'].sum())} rows")
    print(D.groupby("decided_by").agg(groups=("key", "size"), rows=("rows", "sum")).to_markdown())
    print(f"of which the chosen man has no SG term then even now: {int((D['chosen_sg_new'] == 0).sum())} groups")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
