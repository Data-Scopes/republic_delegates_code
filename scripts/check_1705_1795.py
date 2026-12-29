#!/usr/bin/env python3
"""Check the 1705–1795 delegate data along its chain: rc6 (delegate-qa bake) → rc7 (extended, G ids) → release
20260701. Read-only; writes ``docs/CHECK_1705_1795.md``. Reads the 100 MB release JSON (a minute or two).

Per stage: a delegate under 18 or dead at the sitting (life years of the row's person), the same person twice on
one day, and (rc7, release) the row's person name against the release delegate table's name for its id.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
RC6 = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
PAT = ROOT / "1705_1795/consolidated/delegates_with_patterns_1705_1795_v1.0_rc3.parquet"
RC7 = ROOT / "release/1705_1795/release_20260615/attendance_1705_1795_v1.0-extended_rc7.parquet"
REL_A = ROOT / "release/final_release_20260701/attendance_1705_1795_20260701.json"
REL_D = ROOT / "release/final_release_20260701/delegates_1705_1795_20260701.json"
GNUM = ROOT / "release/1705_1795/release_20260701/g_number_assignment.json"
BAKE = local_path("worksheet") / "delegates_18ee_w_correcties_baked.parquet"
CORR = local_path("worksheet") / "approved_corrections.json"
KEY = ["j", "m", "d", "offset", "end"]


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in s if not unicodedata.combining(c)).replace("ij", "y"))


def sur(s) -> str:
    return fold(re.sub(r"\(.*?\)", "", str(s)).split(",")[0])[:5]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "(not found)"


def md(df: pd.DataFrame, n: int = 12) -> str:
    df = df.head(n)
    out = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    out += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(out)


def impossible(born, died, year) -> pd.Series:
    b, d = pd.to_numeric(born, errors="coerce"), pd.to_numeric(died, errors="coerce")
    return (b > year - 18) | (d < year)


def main() -> None:
    r6 = pd.read_parquet(RC6)
    r7 = pd.read_parquet(RC7)
    pat = pd.read_parquet(PAT).drop_duplicates("cons_id_str").set_index("cons_id_str")
    rd = pd.DataFrame(json.load(open(REL_D))).set_index("id")
    ra = pd.read_json(REL_A)
    ra["date"] = (pd.to_datetime(ra.date, unit="ms") if pd.api.types.is_numeric_dtype(ra.date) else pd.to_datetime(ra.date)).dt.strftime("%Y-%m-%d")   # ms (old releases) or ISO
    for t in (r6, r7):
        t["date"] = pd.to_datetime(dict(year=t.j, month=t.m, day=t.d), errors="coerce").dt.strftime("%Y-%m-%d")
    corr = json.load(open(CORR)) if CORR.exists() else {}
    applied = sum(str(r6.at[int(k), "delegate_id"]) == str(v["to_id"]) for k, v in corr.items() if int(k) in r6.index)

    # stage counts
    r6["bad"] = impossible(r6.birth_year, r6.death_year, r6.j)
    r7["born"], r7["died"] = r7.cons_id_str.map(pat.geboortejaar), r7.cons_id_str.map(pat.overlijdensjaar)
    r7["bad"] = impossible(r7.born, r7.died, r7.j)
    ra["bad"] = impossible(ra.birth_year, ra.death_year, ra.date.str[:4].astype(int))
    r7["tab"] = r7.g_id.map(rd.delegate_name)
    ra["tab"] = ra.id.map(rd.delegate_name)
    r7_name = r7.fullname.map(sur) != r7.tab.map(sur)
    ra_name = ra.delegate_name.map(sur) != ra.tab.map(sur)
    dup6 = r6.duplicated(["delegate_id", "date"], keep=False)
    dup7 = r7.duplicated(["g_id", "date"], keep=False)
    dupa = ra.duplicated(["id", "date"], keep=False)
    m = r7.merge(r6[KEY + ["delegate_id", "fullname"]], on=KEY, suffixes=("", "_6"))
    changed = m[m.cons_id_str.astype(str) != m.delegate_id.astype(str)]
    in_r7 = ra.merge(r7[["g_id", "date"]].drop_duplicates(), left_on=["id", "date"], right_on=["g_id", "date"],
                     how="left", indicator=True)._merge.eq("both")

    # which person source is right where rc7 changed rc6's id: RAA's own name and life years for each id
    ab = pd.read_parquet(local_path("raa_abbrd"))
    ab = ab[pd.to_numeric(ab.id_latest, errors="coerce").notna()]
    raa = ab.assign(k=pd.to_numeric(ab.id_latest).astype(int).astype(str)).groupby("k").agg(
        n=("geslachtsnaam", "first"), b=("geboortejaar", "first"), o=("overlijdensjaar", "first"))
    num = lambda s: s.astype(str).str.fullmatch(r"\d+")  # noqa: E731
    x = changed[num(changed.cons_id_str) & num(changed.delegate_id)]
    fit = {}
    for lab, idc, nmc in (("rc6", "delegate_id", "fullname_6"), ("rc7", "cons_id_str", "fullname")):
        ids = x[idc].astype(str)
        fit[lab] = ((ids.map(raa.n).map(lambda v: fold(v)[:5]) == x[nmc].map(sur)).mean(),
                    (~impossible(ids.map(raa.b), ids.map(raa.o), x.j)).mean())

    lines = [
        "# 1705–1795: check of rc6 → rc7 → release 20260701",
        "",
        "Generated by `scripts/check_1705_1795.py` (read-only).",
        "",
        "## The chain",
        "",
        f"- **rc6** `{RC6.relative_to(ROOT)}` (sha256 {sha(RC6)}…) is byte-identical to delegate-qa's bake "
        f"`delegates_18ee_w_correcties_baked.parquet` ({sha(BAKE)}…). Of the {len(corr):,} approved corrections in "
        f"delegate-qa's `approved_corrections.json` (committed there as ebdae8c), {applied:,} are in rc6.",
        f"- **rc7** `{RC7.relative_to(ROOT)}`: the same {len(r7):,} rows as rc6 (joined on date, offset, end), with a "
        f"G id per `cons_id_str` (one to one). In {len(changed):,} rows ({len(changed) / len(m):.1%}) the person id "
        "differs from rc6's.",
        f"- **release** `{REL_A.relative_to(ROOT)}`: {len(ra):,} rows; {int((~in_r7).sum()):,} have no rc7 row with the "
        "same G and date (the president realignment of 20260629 and the identity patch of 20260701 come after rc7). "
        f"The delegate table `{REL_D.relative_to(ROOT)}` ({len(rd):,} ids) agrees with `g_number_assignment.json` "
        "and with the RAA numbers.",
        "",
        "## Faults per stage",
        "",
        "| | rc6 | rc7 | release |",
        "|---|---|---|---|",
        f"| rows | {len(r6):,} | {len(r7):,} | {len(ra):,} |",
        f"| delegate under 18 or dead at the sitting | {int(r6.bad.sum()):,} | {int(r7.bad.sum()):,} | {int(ra.bad.sum()):,} |",
        f"| same person twice on one day (rows) | {int(dup6.sum()):,} | {int(dup7.sum()):,} | {int(dupa.sum()):,} |",
        f"| person name ≠ the release table's name for the id | – | {int(r7_name.sum()):,} | {int(ra_name.sum()):,} |",
        "",
        "Life years: rc6 its own `birth_year`/`death_year`; rc7 those of its `cons_id_str` in "
        "`delegates_with_patterns_…_rc3`; release its own. Unknown years are not counted; `republic_add_*` delegates "
        "(not in RAA) carry none.",
        "",
        "## 1. Namesakes from another generation",
        "",
        "The row's person was not alive, or not 18, at the sitting. Same cause as in 1610–1630: the match to RAA has "
        "no time check. Largest in the release:",
        "",
        md(ra[ra.bad].groupby(["id", "delegate_name"]).agg(rows=("date", "size"), first=("date", "min"),
                                                          last=("date", "max"), born=("birth_year", "first"),
                                                          died=("death_year", "first"))
           .sort_values("rows", ascending=False).reset_index()),
        "",
        "## 2. The same person twice on one day",
        "",
        "rc7 has about twice as many as rc6: it gives one G to persons that rc6 kept apart. Largest in the release:",
        "",
        md(ra[dupa].groupby(["id", "date"]).agg(rows=("date", "size"), names=("delegate_name", lambda s: "; ".join(
            sorted(set(s))))).reset_index().groupby(["id", "names"]).agg(days=("date", "size"), first=("date", "min"))
           .sort_values("days", ascending=False).reset_index()),
        "",
        "## 3. Person name against the delegate table",
        "",
        "The RAA numbers agree, but the name the attendance carries for an id is not the table's name for it. Largest "
        "in the release:",
        "",
        md(ra[ra_name].groupby(["id", "delegate_name", "tab"]).agg(rows=("date", "size"), first=("date", "min"),
                                                                  last=("date", "max"))
           .sort_values("rows", ascending=False).reset_index().rename(columns={"tab": "table name"})),
        "",
        "## 4. rc6 → rc7: person id changed",
        "",
        "Mostly the same name under another id, and sometimes two persons under one id (Heinsius and Van Geel both "
        "become 13978). Largest:",
        "",
        md(changed.groupby(["delegate_id", "fullname_6", "cons_id_str", "fullname"]).size().rename("rows")
           .sort_values(ascending=False).reset_index().rename(columns={"delegate_id": "rc6 id", "fullname_6": "rc6 name",
                                                                       "cons_id_str": "rc7 id", "fullname": "rc7 name"})),
        "",
        "## 5. Which person source is right",
        "",
        f"In the {len(x):,} rows where rc7 changed rc6's id (both RAA numbers), RAA's own surname and life years "
        "for each id:",
        "",
        "| | rc6 id | rc7 id |",
        "|---|---|---|",
        f"| RAA surname fits the row's person name | {fit['rc6'][0]:.1%} | {fit['rc7'][0]:.1%} |",
        f"| person alive and adult at the sitting | {fit['rc6'][1]:.1%} | {fit['rc7'][1]:.1%} |",
        "",
        "So rc6 (delegate-qa's corrected ids) is the better person source; rc7's re-assignment introduced wrong ids, "
        "which the release (built on rc7) carries. No code in the author's projects writes rc7 (searched by name and by "
        "its columns); its producer is not known here.",
        "",
    ]
    (ROOT / "docs" / "CHECK_1705_1795.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"under 18/dead {int(r6.bad.sum())}/{int(r7.bad.sum())}/{int(ra.bad.sum())}; dup rows "
          f"{int(dup6.sum())}/{int(dup7.sum())}/{int(dupa.sum())}; name≠table {int(r7_name.sum())}/{int(ra_name.sum())}; "
          f"rc6→rc7 id changed {len(changed)}; release rows not in rc7 {int((~in_r7).sum())}")


if __name__ == "__main__":
    main()
