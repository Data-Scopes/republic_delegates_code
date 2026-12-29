# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""Who of a family sits around a date, on which rows, and how each row got its man (user, 2026-12-23: "i need to
look up what other van lyndens i assigned around a date, where, how").

    uv run scripts/lookup_family_1705_1795.py lynden 1754-01-10            # ±60 days, in the terminal
    uv run scripts/lookup_family_1705_1795.py lynden 1754-01-10 --days 365 --xlsx

A row belongs to the family when its written form or its man (surname, lordships) fits the name (spelling folded,
as in the rules). Per row: date, place in the day's list (the row's offset), the written form, the man now (after
all corrections), the man in the build, and how: build | manual (your corrections in the app) | review_rest
(the decide view, rules, categories; with the note from the log) | review_recoverable_auto | split (left/right).
--xlsx writes review/lookup_<name>_<date>.xlsx with a Goetgevonden link per day.
"""
from __future__ import annotations

import argparse
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from add_raa_evidence import Raa, words  # noqa: E402
from rule_choice_1705_1795 import spell  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
DATE = "20261222_recovered"


def fits(name: str, text) -> bool:
    n = spell(name)
    return any(SequenceMatcher(None, spell(w), n).ratio() >= 0.8 for w in words(text) if len(w) >= 4)


def logs() -> pd.DataFrame:
    fs = sorted((ROOT / "1705_1795/corrections").glob("review_re*_2026*.csv"))
    if not fs:
        return pd.DataFrame(columns=["src_row", "note"])
    L = pd.concat([pd.read_csv(f, dtype=str).assign(log=f.stem) for f in fs], ignore_index=True).fillna("")
    L["note"] = [n or b for n, b in zip(L.get("note", ""), L.get("basis", ""))]
    return L.drop_duplicates("src_row", keep="last")[["src_row", "note", "log"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", help="surname or lordship, e.g. lynden")
    ap.add_argument("date", help="YYYY-MM-DD")
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--xlsx", action="store_true")
    a = ap.parse_args(argv)
    d0 = pd.Timestamp(a.date)
    raa = Raa()
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{DATE}.parquet",
                        columns=["src_row", "j", "m", "d", "offset", "lowerpattern", "delegate_id"])
    b["day"] = pd.to_datetime(dict(year=b["j"], month=b["m"], day=b["d"]), errors="coerce")
    b = b[(b["day"] - d0).abs() <= pd.Timedelta(days=a.days)].copy()
    co = json.loads((WS / "corrections.json").read_text())
    sp = json.loads((WS / "splits_reviewed.json").read_text()) if (WS / "splits_reviewed.json").exists() else {}
    k = b["src_row"].astype(str)
    b["now"] = [str(co[s]["to_id"]) if s in co else str(d) for s, d in zip(k, b["delegate_id"])]
    b["how"] = [co[s].get("source", "correction") if s in co else "build" for s in k]
    pid = lambda i: raa.pid(i)
    keys = {}

    def man_fits(i):
        p = pid(i)
        if p is None:
            return False
        if p not in keys:
            keys[p] = raa.keys(p)
        return any(SequenceMatcher(None, spell(x), spell(a.name)).ratio() >= 0.8 for x in keys[p])

    b = b[[fits(a.name, t) or man_fits(n) or (s in sp and (man_fits(sp[s]["left_id"]) or man_fits(sp[s]["right_id"])))
           for t, n, s in zip(b["lowerpattern"], b["now"], k)]].copy()
    if b.empty:
        print("no rows")
        return 0
    lab = lambda i: raa.label(pid(i)) if pid(i) else str(i)
    k = b["src_row"].astype(str)
    b["man now"] = [lab(n) for n in b["now"]]
    b["in the build"] = [lab(d) if str(d) != n else "" for d, n in zip(b["delegate_id"], b["now"])]
    b["split"] = [f"{lab(sp[s]['left_id'])} + {lab(sp[s]['right_id'])} ({sp[s]['source']})" if s in sp else "" for s in k]
    L = logs().set_index("src_row")
    b["note"] = [L.at[s, "note"] if s in L.index and h.startswith("review") else "" for s, h in zip(k, b["how"])]
    b["date"] = b["day"].dt.strftime("%Y-%m-%d")
    out = b.sort_values(["day", "offset"])[["date", "offset", "src_row", "lowerpattern", "man now", "how",
                                            "in the build", "split", "note"]].rename(
        columns={"offset": "place", "lowerpattern": "written"})
    with pd.option_context("display.width", 250, "display.max_colwidth", 70, "display.max_rows", 500):
        print(out.drop(columns=["note"]).to_string(index=False))
    print("\nper man:")
    print(out.groupby(["man now", "how"]).size().unstack(fill_value=0).to_string())
    if a.xlsx:
        from decide_view_1705_1795 import day_links
        links = day_links(sorted(set(out["date"])))
        out.insert(1, "goetgevonden", out["date"].map(links).fillna(""))
        f = ROOT / "review" / f"lookup_{a.name}_{a.date}.xlsx"
        with pd.ExcelWriter(f, engine="openpyxl") as xw:
            out.to_excel(xw, sheet_name="rows", index=False)
            ws = xw.sheets["rows"]
            ws.auto_filter.ref = ws.dimensions
            ws.freeze_panes = "B2"
            for r in range(2, len(out) + 2):
                c = ws.cell(r, 2)
                if c.value:
                    c.hyperlink, c.value, c.style = c.value, "open", "Hyperlink"
        print(f"\nwrote {f.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
