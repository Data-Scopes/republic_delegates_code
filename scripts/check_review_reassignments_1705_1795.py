"""List the review reassignments (1705-1795) where the written form no longer fits the person.

For each row, compare the attendance-list code's id (old release rows, 18thc_delegates.json in the old delegate files)
with the rc6 id (after the delegate-qa review), joined on day and character offsets. A row is flagged
when the form fits the code's person (surname, lordship or a name word) and does not fit the review's
person. Those are the rows where the scan says one name and the data another.

Writes review/review_reassignments_1705_1795.xlsx: one row per (code person, review person) pair, with a
verdict dropdown, and a sheet with every form and day.

Obvious mistakes are reversed, not asked: the form fits the code's person closely (>= 0.9), the code's person
was not dead or under 18 on the day (unknown life years allowed), and the review's person was dead or under 18 (RAA life years).
Those rows go to 1705_1795/corrections/obvious_review_reversals.csv, which the release build applies; the
sheet shows them in the "reversed" column so they need no verdict.

Some forms are excluded from automatic reversal when appointment commissions show another man fits the
written surname (``docs/QUALITY_1705_1795.md`` §3): ``slicher`` → Wichbolt Anthonisz. Slichers (Gelderland),
not Wigbold Slicher (Holland).
"""
import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
OLD = local_path("old_delegates") / "18thc_delegates.json"
RC6 = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet"
RAA = local_path("raa_abbrd")
OUT = ROOT / "review/review_reassignments_1705_1795.xlsx"
REVERSALS = ROOT / "1705_1795/corrections/obvious_review_reversals.csv"
OBVIOUS = 0.9
KEY = ["j", "m", "d", "offset", "end"]
FITS, NOT_FITS = 0.8, 0.6
PRE = {"van", "de", "der", "den", "ten", "ter", "tot", "het", "la", "le", "du", "vander", "vanden", "vande",
       "thoe", "en", "heer"}
VERDICTS = ["review right", "code right", "other person", "unsure"]
# Written forms where life-years-ok does not mean the code person wins (see QUALITY_1705_1795 §3).
SKIP_AUTO_REVERSAL_PATTERNS = frozenset({"slicher"})


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return s.replace("y", "ij").replace("ck", "k").replace("gh", "g").replace("dt", "d")


def words(s) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", norm(s)) if w not in PRE and len(w) >= 3]


def resolve_id(v) -> str:
    v = str(v)
    m = re.search(r"'to_id': '([^']+)'", v) if v.startswith("{") else None
    return m.group(1) if m else v


def fit(form: str, person_words: set[str]) -> float:
    """Best match of any word of the form against the person's surname, lordship and name words."""
    fw = [w for w in words(form) if len(w) >= 4] or words(form)
    if not fw or not person_words:
        return 0.0
    return max(SequenceMatcher(None, a, b).ratio() for a in fw for b in person_words)


def main() -> None:
    old = pd.DataFrame(json.loads(OLD.read_text()))[KEY + ["lowerpattern", "delegate_id"]]
    old["delegate_id"] = old.delegate_id.astype(str)
    new = pd.read_parquet(RC6, columns=KEY + ["delegate_id"])
    new["delegate_id"] = new.delegate_id.map(resolve_id)
    x = old.merge(new, on=KEY, suffixes=("_code", "_review")).drop_duplicates()
    x = x[x.delegate_id_code != x.delegate_id_review]

    raa = pd.read_parquet(RAA)
    raa["id"] = raa.id_latest.astype(str)
    pw, info = {}, {}
    for pid, g in raa.groupby("id"):
        ws = set()
        for col in ("geslachtsnaam", "heerlijkheid", "fullname", "trname"):
            for v in g[col].dropna():
                ws.update(words(v))
        pw[pid] = ws
        r = g.iloc[0]
        info[pid] = (str(r.fullname), str(r.provincie), r.geboortejaar, r.overlijdensjaar)

    trip = x.groupby(["lowerpattern", "delegate_id_code", "delegate_id_review"]).size().reset_index(name="rows")
    trip["fit_code"] = [fit(f, pw.get(i, set())) for f, i in zip(trip.lowerpattern, trip.delegate_id_code)]
    trip["fit_review"] = [fit(f, pw.get(i, set())) for f, i in zip(trip.lowerpattern, trip.delegate_id_review)]
    bad = trip[(trip.fit_code >= FITS) & (trip.fit_review < NOT_FITS)]
    rows = x.merge(bad[["lowerpattern", "delegate_id_code", "delegate_id_review", "fit_code"]])
    rows["date"] = [f"{j}-{m:02d}-{d:02d}" for j, m, d in zip(rows.j, rows.m, rows.d)]

    def can_sit(i, year):
        """True / False by RAA life years (18 or older, not dead); None when the years don't decide."""
        if i not in info:
            return None
        b, dd = pd.to_numeric(info[i][2], errors="coerce"), pd.to_numeric(info[i][3], errors="coerce")
        if (pd.notna(b) and year - b < 18) or (pd.notna(dd) and year > dd):
            return False
        return True if pd.notna(b) and pd.notna(dd) else None

    def young(i, year):
        """18-24 on the day: 25 was the customary minimum age, not a law, so only a signal for the check."""
        b = pd.to_numeric(info[i][2], errors="coerce") if i in info else float("nan")
        return bool(pd.notna(b) and 18 <= year - b < 25)

    rows["code under 25"] = [young(i, y) for i, y in zip(rows.delegate_id_code, rows.j)]
    rows["review under 25"] = [young(i, y) for i, y in zip(rows.delegate_id_review, rows.j)]
    rows["code can sit"] = [can_sit(i, y) for i, y in zip(rows.delegate_id_code, rows.j)]
    rows["review can sit"] = [can_sit(i, y) for i, y in zip(rows.delegate_id_review, rows.j)]
    rows["reversed"] = ((rows.fit_code >= OBVIOUS) & (rows["code can sit"] != False)  # noqa: E712
                        & (rows["review can sit"] == False))  # noqa: E712
    rows.loc[rows.lowerpattern.str.lower().isin(SKIP_AUTO_REVERSAL_PATTERNS), "reversed"] = False
    rev = rows[rows.reversed]
    REVERSALS.parent.mkdir(parents=True, exist_ok=True)
    rev.assign(from_id=rev.delegate_id_review, to_id=rev.delegate_id_code,
               reason="form fits the code's person; the review's person was dead or under 18")[
        KEY + ["lowerpattern", "from_id", "to_id", "reason"]].sort_values(KEY).to_csv(REVERSALS, index=False)

    def person(i, k):
        return info.get(i, ("?", "?", None, None))[k]

    def life(i):
        _, _, b, dd = info.get(i, ("", "", None, None))
        f = lambda v: "?" if pd.isna(v) else str(int(v))
        return f"{f(b)}–{f(dd)}"

    pairs = (rows.groupby(["delegate_id_code", "delegate_id_review"])
             .agg(rows=("date", "size"), reversed=("reversed", "sum"),
                  **{"code under 25": ("code under 25", "sum"), "review under 25": ("review under 25", "sum")},
                  first=("date", "min"), last=("date", "max"),
                  forms=("lowerpattern", lambda s: "; ".join(f"{k} ({v})" for k, v in s.value_counts().head(5).items())),
                  sample_days=("date", lambda s: ", ".join(sorted(s.unique())[:: max(1, s.nunique() // 4)][:5])))
             .reset_index().sort_values("rows", ascending=False))
    pairs.insert(0, "code person", [person(i, 0) for i in pairs.delegate_id_code])
    pairs.insert(1, "code province", [person(i, 1) for i in pairs.delegate_id_code])
    pairs.insert(2, "code life", [life(i) for i in pairs.delegate_id_code])
    pairs.insert(3, "review person", [person(i, 0) for i in pairs.delegate_id_review])
    pairs.insert(4, "review province", [person(i, 1) for i in pairs.delegate_id_review])
    pairs.insert(5, "review life", [life(i) for i in pairs.delegate_id_review])
    pairs.insert(6, "other province", pairs["code province"] != pairs["review province"])
    pairs["verdict"] = ""
    pairs["note"] = ""

    detail = rows.sort_values(["delegate_id_code", "delegate_id_review", "date"])[
        ["date", "offset", "end", "lowerpattern", "delegate_id_code", "delegate_id_review", "reversed",
         "code under 25", "review under 25"]]
    detail.insert(4, "code person", [person(i, 0) for i in detail.delegate_id_code])
    detail.insert(5, "review person", [person(i, 0) for i in detail.delegate_id_review])

    OUT.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUT) as w:
        pairs.to_excel(w, sheet_name="pairs", index=False)
        detail.to_excel(w, sheet_name="rows", index=False)
    wb = load_workbook(OUT)
    ws = wb["pairs"]
    cols = list(pairs.columns)
    col = lambda name: ws.cell(1, cols.index(name) + 1).column_letter
    n = len(pairs) + 1
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"{col('verdict')}2:{col('verdict')}{n}")
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for r in range(2, n + 1):
        for name in ("verdict", "note"):
            ws[f"{col(name)}{r}"].fill = yellow
    for c in ws[1]:
        c.font = Font(bold=True)
    for s in wb.worksheets:
        s.freeze_panes = "A2"
        s.auto_filter.ref = s.dimensions
        for c in s[1]:
            s.column_dimensions[c.column_letter].width = min(45, max(10, len(str(c.value)) + 2))
    wb.save(OUT)
    # links to the day's sitting in the Goetgevonden app (scripts/add_app_links.py)
    import subprocess, sys
    subprocess.run([sys.executable, str(Path(__file__).with_name("add_app_links.py")), str(OUT)], check=False)
    print(f"{len(x)} rows moved by the review; {len(rows)} no longer fit the form, "
          f"in {len(pairs)} pairs ({int(pairs['other province'].sum())} to another province) -> {OUT.name}")
    left = pairs[pairs.rows > pairs.reversed]
    print(f"reversed as obvious: {len(rev)} rows -> {REVERSALS.name}; left for review: "
          f"{int((left.rows - left.reversed).sum())} rows in {len(left)} pairs")


if __name__ == "__main__":
    main()
