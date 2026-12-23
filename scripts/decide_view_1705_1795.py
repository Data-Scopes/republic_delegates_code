# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""A decide view on the review-the-rest sheet: colours and groups, so that nobody has to match ids, years or
names by hand (user, 2026-12-22: "how do i review without seeing more than strictly necessary … i need
colors and groups and not have to match stuff by myself").

Input: ``review/review_rest_1705_1795.xlsx`` (``review_rest_1705_1795.py``) and the build's problem rows.
Output: ``review/decide_1705_1795.xlsx``:

  decide       one block per group (person + form + period), grouped by family (the first name word of the
               form; a grey header line per family, foldable), families by size. Per block one line for the man
               on the rows now and one per candidate (up to three), each with a timeline 1700–1800, one narrow
               cell per year: pink = child (under 18), dark grey = dead, light grey = adult without office,
               green = in the SG, light green = another office; ● = the years of the group's rows (the same
               on every line). So the pattern shows at a glance (user: "humans see patterns, but not numbers"):
               the dots on pink or grey for the man now, on green for the right candidate. You mark the line of
               the right person with "✔ this one" (the "now" line if the man on the rows is right); "unsure"
               or "none of these" on any line of the block. Next to each name
               the same in words ("a child then", "dead then", "in the SG then"); evidence and warnings in
               words (⚠ confusable …, ⚠ short name). The form links to the day in Goetgevonden. Nobody types
               an id or compares years.
               Part (colour of the part cell): A green = the evidence agrees (the only one in the SG that
               day, a vote, or an RAA deputy never seen otherwise) and no warning; B amber = a suggestion
               with a warning, or resting on an office only; C pink = no single suggestion.
  spot_check   20 rows drawn from part A (seed 20261222), each with its day's list around it: is the
               suggestion right for this row? right / wrong (user, 2026-12-22).
  more         everything else per group, for when there is doubt.

Commands:
  build      make the view; keeps the choices by key (backup); refuses while Excel has it open
  accept-a   when the 20 spot checks are marked and at most 1 is wrong: mark candidate 1 of every
             part-A group not yet marked (note: "part A, spot check k right of n")
  apply      the choices -> the review-the-rest sheet (``mark``: 1 = accept, 2/3 = other with that
             candidate's id, keep, reject = unsure with a note) -> its apply step (corrections.json,
             provenance log). Dry run without --write.

Run: ``uv run scripts/decide_view_1705_1795.py build --date 20261222_recovered``
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
import review_rest_1705_1795 as rr  # noqa: E402

REST = ROOT / "review" / "review_rest_1705_1795.xlsx"
SHEET = ROOT / "review" / "decide_1705_1795.xlsx"
RULES = ROOT / "review" / "decide_1705_1795.rule_choices.csv"     # rule_choice_1705_1795.py choose
RECHECK = ROOT / "review" / "recheck_terms_1705_1795.csv"          # recheck_terms_1705_1795.py: part T
RECHECKED = "re-checked after the longer SG terms"
SEED, N_SPOT, MAX_WRONG = 20261222, 20, 1
THIS, UNSURE, NONE = "✔ this one", "unsure", "none of these"
MARKS = [THIS, UNSURE, NONE]
GREEN, AMBER, PINK, RED, GREY = "C6EFCE", "FFEB9C", "FFC7CE", "F4B6B6", "D9D9D9"
LIFE = re.compile(r"(\d{4}|\?)-(\d{4}|\?)( \(hyp\.\))?\s*$")


def parse_candidates(s: str) -> list[dict]:
    """'id label [SG x%, alive y%; terms] || …' -> [{id, label, sg, born, died, hyp}]."""
    out = []
    for part in [p for p in str(s or "").split(" || ") if p.strip()]:
        m = re.match(r"(\d+) (.*?) \[SG (\d+)%, alive (\d+)%; (.*)\]$", part.strip())
        if not m:
            continue
        label = m.group(2)
        lm = LIFE.search(label)
        out.append({"id": m.group(1), "label": label, "sg": int(m.group(3)), "terms": m.group(5),
                    "born": int(lm.group(1)) if lm and lm.group(1) != "?" else None,
                    "died": int(lm.group(2)) if lm and lm.group(2) != "?" else None,
                    "hyp": bool(lm and lm.group(3))})
    return out


def age_text(born, died, y0: int, y1: int, hyp: bool = False) -> tuple[str, bool]:
    """('aged 43–47', fits) or ('died 1724, rows to 1752', False), compared already."""
    h = " (estimated)" if hyp else ""
    if died is not None and y1 > died:
        return f"died {died}, rows to {y1}{h}", False
    if born is not None:
        a0, a1 = y0 - born, y1 - born
        return (f"aged {a0}–{a1}{h}" if a0 != a1 else f"aged {a0}{h}"), a0 >= 18
    return "life unknown", True


def plain(age: str) -> str:
    """age_text in words: 'a child then' / 'dead then' / 'fits' / 'life unknown'."""
    s = str(age)
    if s.startswith("died"):
        return "dead then"
    if m := re.match(r"aged (\d+)", s):
        return "a child then" if int(m.group(1)) < 18 else "fits"
    return "life unknown" if "unknown" in s else s


def name_of(label: str) -> str:
    return LIFE.sub("", str(label)).strip()


def evidence(basis: str, unseen: str) -> str:
    b = str(basis)
    if "vote" in b and "check" not in b.split(":")[-1]:
        e = "the same form nearby points to him"
    elif "office then" in b:
        e = "only one in an RAA office then (no SG term known)"
    elif m := re.search(r"in the SG (\d+)%", b):
        e = f"only one with an SG term in the RAA then ({m.group(1)}% of the days; the RAA misses terms)" if int(m.group(1)) > 0 else "only one alive then"
    else:
        e = ""
    if unseen:
        e += ("; " if e else "") + "RAA deputy in his term, never seen otherwise"
    return e


def warnings(basis: str) -> str:
    w = []
    if m := re.search(r"confusable names (.*?), check extra", str(basis)):
        w.append(f"⚠ confusable: {m.group(1)}")
    if "short surname" in str(basis):
        w.append("⚠ short name")
    return "; ".join(w)


def part(g) -> str:
    if not g["suggestion"]:
        return "C"
    strong = bool(g["suggestion_is_unseen_deputy"]) or "vote" in g["basis"] or re.search(r"in the SG [1-9]", g["basis"])
    return "A" if strong and not warnings(g["basis"]) else "B"


def family(form: str) -> str:
    from add_raa_evidence import words
    ws = [w for w in words(form) if len(w) >= 3]
    return ws[0] if ws else (form or "?")


def build_view(date: str) -> dict[str, pd.DataFrame]:
    G = pd.read_excel(REST, sheet_name="groups", dtype=str).fillna("")
    recheck = {}
    if RECHECK.exists():      # decided groups whose choice the longer SG terms put in doubt: part T, line 1 ticked
        Rc = pd.read_csv(RECHECK, dtype=str).fillna("")
        recheck = {r["key"]: r for r in Rc.to_dict("records")}
    recheck = {k: v for k, v in recheck.items()                # re-checked already: not shown again
               if not G.loc[G["key"] == k, "note"].str.contains(RECHECKED, regex=False).any()}
    G = G[(G["verdict"] == "") | G["key"].isin(recheck)]     # decided already: not shown, except part T
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    x = pd.read_parquet(ROOT / "1705_1795/audit" / date / "remaining_problems_rows.parquet",
                        columns=["delegate_id", "born", "died", "hyp_born", "hyp_died"]).drop_duplicates("delegate_id")
    life = x.set_index(x["delegate_id"].astype(str))
    rules = {}
    if RULES.exists():         # the user's rule, with a name warning: shown as part R, line 1 pre-marked
        Ru = pd.read_csv(RULES, dtype=str).fillna("")
        rules = {r["key"]: r for r in Ru[Ru["rule"] != ""].to_dict("records")}   # unwritten rule picks: all shown
    out = []
    for g in G.to_dict("records"):
        y0, y1 = int(g["first"][:4]), int(g["last"][:4])
        cid = g["current_id"]
        lr = life.loc[cid] if cid in life.index else None
        born = lr["born"] if lr is not None and pd.notna(lr["born"]) else (lr["hyp_born"] if lr is not None and pd.notna(lr["hyp_born"]) else None)
        died = lr["died"] if lr is not None and pd.notna(lr["died"]) else (lr["hyp_died"] if lr is not None and pd.notna(lr["hyp_died"]) else None)
        now_txt, _ = age_text(int(born) if born is not None else None, int(died) if died is not None else None, y0, y1,
                              lr is not None and pd.isna(lr["born"]) and pd.isna(lr["died"]))
        cands = parse_candidates(g["candidates"])
        ru = rules.get(g["key"])
        rc = recheck.get(g["key"]) if g["verdict"] else None
        first_id, first_name = (ru["chosen_id"], ru["chosen"]) if ru else (g["suggestion"], g["suggestion_name"])
        if rc:
            first_id, first_name = rc["chosen_id"], rc["chosen"]
            rivals = rc["now_also_sg_ids"].split()
            have = {c["id"] for c in cands}
            by_id = {c["id"]: c for c in cands}
            cands = [by_id[r] if r in have else rival_cand(r) for r in rivals] \
                + [c for c in cands if c["id"] not in rivals]          # the rivals on lines 2-3
        if first_id:
            first = next((c for c in cands if c["id"] == first_id), None)
            if first is None:
                lm = LIFE.search(first_name)
                first = {"id": first_id, "label": first_name,
                         "born": int(lm.group(1)) if lm and lm.group(1) != "?" else None,
                         "died": int(lm.group(2)) if lm and lm.group(2) != "?" else None, "hyp": bool(lm and lm.group(3))}
            cands = [first] + [c for c in cands if c["id"] != first["id"]]
        cands = cands[:3]
        rec = {"choice": "", "part": "T" if rc else ("R" if ru else part(g)), "form": g["form"], "current_id": cid, "period": f"{y0}–{y1}" if y0 != y1 else str(y0),
               "rows": int(g["rows"]), "now on the rows": name_of(g["current_name"]), "now: life": now_txt,
               "warning": warnings(g["basis"]),
               "evidence for 1": (f"chosen earlier ({rc['decided_by']}); with the longer SG terms another candidate"
                                  f" has one too: line 2" if rc else
                                  f"rule {ru['rule']}: {ru['basis']}" if ru else
                                  evidence(g["basis"], g["suggestion_is_unseen_deputy"]) if g["suggestion"] else "")}
        for i in range(3):
            c = cands[i] if i < len(cands) else None
            rec[f"{i + 1}"] = name_of(c["label"]) if c else ""
            rec[f"{i + 1}: life"] = age_text(c["born"], c["died"], y0, y1, c["hyp"])[0] if c else ""
            rec[f"_id{i + 1}"] = c["id"] if c else ""
        rec["day"] = g["first"]
        rec["family"] = family(g["form"])
        rec["key"] = g["key"]
        out.append(rec)
    D = pd.DataFrame(out)
    fam_rows = D.groupby("family")["rows"].sum()
    D["fam_rows"] = D["family"].map(fam_rows)
    D["fam_r"] = D["family"].map(D.groupby("family")["part"].agg(lambda p: p.isin(["R", "T"]).any()))
    D = D.sort_values(["fam_r", "fam_rows", "family", "day", "key"],      # families with part R first
                      ascending=[False, False, True, True, True]).reset_index(drop=True)
    # spot check: rows of part-A groups
    A = set(D.loc[D["part"] == "A", "key"])
    if not A:      # part A decided and applied already: the spot check stays as it was (build keeps it)
        return {"decide": D, "spot_check": pd.DataFrame(), "more": more_tab(G, D, rules)}
    RA = R[R["key"].isin(A)].sample(n=min(N_SPOT, int(R["key"].isin(A).sum())), random_state=SEED) \
        .sort_values(["date", "src_row"])
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{date}.parquet",
                        columns=["src_row", "j", "m", "d", "offset", "lowerpattern"])
    b["date"] = [f"{j:04d}-{m:02d}-{d:02d}" for j, m, d in zip(b["j"], b["m"], b["d"])]
    lists = {d: g.sort_values("offset")[["src_row", "lowerpattern"]].values.tolist()
             for d, g in b[b["date"].isin(set(RA["date"]))].groupby("date")}
    dk = D.set_index("key")
    S = pd.DataFrame([{
        "suggestion right?": "", "date": r.date, "written": r.written,
        "now on the row": dk.at[r.key, "now on the rows"], "now: then": plain(dk.at[r.key, "now: life"]),
        "suggestion": dk.at[r.key, "1"], "suggestion: then": plain(dk.at[r.key, "1: life"]),
        "evidence": dk.at[r.key, "evidence for 1"],
        "the list around it": " · ".join(f"»{w}«" if int(s) == int(r.src_row) else str(w)
                                         for s, w in neighbours(lists.get(r.date, []), int(r.src_row))),
        "day": r.date, "src_row": r.src_row, "key": r.key} for r in RA.itertuples(index=False)])
    return {"decide": D, "spot_check": S, "more": more_tab(G, D, rules)}


def rival_cand(pid: str) -> dict:
    from add_raa_evidence import Raa
    global _RAA
    if "_RAA" not in globals():
        _RAA = Raa()
    lab = _RAA.label(int(pid))
    lm = LIFE.search(lab)
    return {"id": pid, "label": lab, "born": int(lm.group(1)) if lm and lm.group(1) != "?" else None,
            "died": int(lm.group(2)) if lm and lm.group(2) != "?" else None, "hyp": bool(lm and lm.group(3))}


def more_tab(G: pd.DataFrame, D: pd.DataFrame, rules: dict) -> pd.DataFrame:
    """The groups' full records, in the view's order, with the rule's choice (part R) beside them."""
    M = G.set_index("key").loc[D["key"]].reset_index()
    M["rule"] = M["key"].map(lambda k: rules[k]["rule"] if k in rules else "")
    M["rule_id"] = M["key"].map(lambda k: rules[k]["chosen_id"] if k in rules else "")
    M["rule_basis"] = M["key"].map(lambda k: rules[k]["basis"] if k in rules else "")
    # the ids on lines 1-3 of each block, as shown: apply reads them (no re-ordering there)
    M["lines"] = M["key"].map(D.set_index("key").apply(lambda r: " ".join(x for x in (r["_id1"], r["_id2"], r["_id3"]) if x), axis=1))
    M["part"] = M["key"].map(D.set_index("key")["part"])
    return M


def neighbours(lst: list, row: int, k: int = 4) -> list:
    i = next((n for n, (s, _) in enumerate(lst) if int(s) == row), None)
    return lst if i is None else lst[max(0, i - k): i + k + 1]


Y_AXIS = list(range(1700, 1801))
CHILD, DEAD, ADULT, SG_C, OFFICE, UNKNOWN = "F8CBAD", "7F7F7F", "EDEDED", "4CAF50", "C6EFCE", "FFFFFF"
LEGEND = [("child (under 18)", CHILD), ("dead", DEAD), ("adult, no office", ADULT), ("SG term (RAA)", SG_C),
          ("another office", OFFICE), ("● = the years of the rows", UNKNOWN)]


def year_colours(raa, pid, life_row=None) -> dict[int, str]:
    """Colour per year for one person: child, dead, adult, SG, other office (RAA; hypothetical life where
    the RAA has no dates); for an added delegate the build's life years only."""
    out = {}
    if str(pid).isdigit():
        q = raa.pid(pid)
        b, d, _ = raa.life(q)
        sg = [(t_[0].year, t_[1].year) for t_ in raa.terms.get(q, [])]
        c = raa.career(q)
        off = list(zip(c["start"].dt.year, c["end"].dt.year)) if len(c) else []
    else:
        b = life_row.get("born") if life_row is not None else None
        d = life_row.get("died") if life_row is not None else None
        b = b if b is not None and not pd.isna(b) else (life_row.get("hyp_born") if life_row is not None else None)
        d = d if d is not None and not pd.isna(d) else (life_row.get("hyp_died") if life_row is not None else None)
        b = None if b is None or pd.isna(b) else int(b)
        d = None if d is None or pd.isna(d) else int(d)
        sg, off = [], []
    for y in Y_AXIS:
        if d is not None and y > d:
            out[y] = DEAD
        elif b is not None and y < b + 18:
            out[y] = CHILD
        elif any(a <= y <= z for a, z in sg):
            out[y] = SG_C
        elif any(a <= y <= z for a, z in off):
            out[y] = OFFICE
        elif b is None and d is None:
            out[y] = UNKNOWN
        else:
            out[y] = ADULT
    return out


def state_words(cols: dict, years: set) -> str:
    """What the timeline says about the years of the rows, in words."""
    seen = [cols.get(y) for y in years]
    if any(c == DEAD for c in seen):
        return "dead then"
    if any(c == CHILD for c in seen):
        return "a child then"
    if all(c == SG_C for c in seen):
        return "SG term (RAA) then"
    if any(c in (SG_C, OFFICE) for c in seen):
        return "in office then"
    if all(c == UNKNOWN for c in seen):
        return "life unknown"
    return "alive, no office known"


def day_links(days: list[str]) -> dict[str, str]:
    """Goetgevonden link per day (``add_app_links``: the day's first resolution, or the nearest day within 3)."""
    try:
        from add_app_links import FLAT, app_link, first_resolutions
        if not FLAT.exists() or not days:
            return {}
        first = first_resolutions(FLAT, int(days[0][:4]) - 1, int(days[-1][:4]) + 1)
        out = {}
        for d in days:
            v = app_link(d, first)
            if isinstance(v, tuple):
                out[d] = v[1]
        return out
    except Exception as e:  # the links are a help, not a must
        print(f"no day links: {e}")
        return {}


def write(path: Path, tabs: dict[str, pd.DataFrame], raa, row_years: dict, life: pd.DataFrame) -> None:
    D = tabs["decide"]
    left = ["the right one", "part", "form", "who", "then", "why / warning"]
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame(columns=left).to_excel(xw, sheet_name="decide", index=False)
        tabs["spot_check"].to_excel(xw, sheet_name="spot_check", index=False)
        tabs["more"].to_excel(xw, sheet_name="more", index=False)
    wb = load_workbook(path)
    sh = wb["decide"]
    fill = lambda c: PatternFill("solid", fgColor=c)
    links = day_links(sorted(set(D["day"])))
    x0 = len(left) + 1                          # first timeline column
    key_col = x0 + len(Y_AXIS) + 1
    sh.cell(1, key_col).value = "key"
    # axis: decade labels over merged cells
    for y in Y_AXIS:
        if y % 10 == 0 and y + 9 <= Y_AXIS[-1]:
            c0 = x0 + y - Y_AXIS[0]
            sh.merge_cells(start_row=1, start_column=c0, end_row=1, end_column=c0 + 9)
            sh.cell(1, c0).value = str(y)
            sh.cell(1, c0).font = Font(bold=True, size=8)
    r = 2
    # legend line
    sh.cell(r, 3).value = "legend:"
    lc = x0
    for txt, col in LEGEND:
        sh.cell(r, lc).fill = fill(col)
        sh.cell(r, lc + 1).value = txt
        sh.cell(r, lc + 1).font = Font(size=8)
        lc += 14
    r += 1
    for fam, g in D.groupby("family", sort=False):
        sh.cell(r, 3).value = f"{fam}"
        for c in range(1, x0 + len(Y_AXIS)):
            sh.cell(r, c).fill = fill(GREY)
        sh.cell(r, 3).font = Font(bold=True)
        r += 1
        for rec in g.to_dict("records"):
            yrs = row_years.get(rec["key"], set())
            lines = [("now", rec["current_id"], rec["now on the rows"])] + \
                    [(str(i + 1), rec[f"_id{i + 1}"], rec[f"{i + 1}"]) for i in range(3) if rec[f"_id{i + 1}"]]
            top = r
            for tag, pid, name in lines:
                lr = life.loc[str(pid)].to_dict() if str(pid) in life.index else None
                cols = year_colours(raa, pid, lr)
                sh.cell(r, 4).value = f"{tag}: {name}"
                sh.cell(r, 5).value = state_words(cols, yrs)
                if tag == "now":
                    sh.cell(r, 4).font = Font(bold=True)
                if tag == "1" and rec["evidence for 1"]:
                    sh.cell(r, 6).value = rec["evidence for 1"]
                for y in Y_AXIS:
                    c = sh.cell(r, x0 + y - Y_AXIS[0])
                    c.fill = fill(cols[y])
                    if y in yrs:
                        c.value = "●"
                        c.font = Font(size=7, color="000000")
                        c.alignment = Alignment(horizontal="center")
                sh.row_dimensions[r].outline_level = 1
                r += 1
            ch = rec["choice"]
            line_of = {"keep": 0, "1": 1, "2": 2, "3": 3}
            if ch in line_of and line_of[ch] < len(lines):
                sh.cell(top + line_of[ch], 1).value = THIS
            elif ch in ("unsure", "reject"):
                sh.cell(top, 1).value = UNSURE if ch == "unsure" else NONE
            for rr_ in range(top, r):
                sh.cell(rr_, 1).fill = fill("FFF2CC")
            sh.cell(top, 2).value = rec["part"]
            sh.cell(top, 2).fill = fill({"A": GREEN, "B": AMBER, "C": PINK, "R": "BDD7EE", "T": "D9C3E9"}[rec["part"]])
            sh.cell(top, 3).value = rec["form"]
            if links.get(rec["day"]):
                sh.cell(top, 3).hyperlink = links[rec["day"]]
                sh.cell(top, 3).font = Font(color="0563C1", underline="single")
            if rec["warning"]:
                sh.cell(top, 6).value = rec["warning"] + (f"; {sh.cell(top, 6).value}" if sh.cell(top, 6).value else "")
                sh.cell(top, 6).fill = fill(AMBER)
            if len(lines) > 1 and rec["evidence for 1"]:
                sh.cell(top + 1, 6).value = rec["evidence for 1"]
            sh.cell(top, key_col).value = rec["key"]
            for c in range(1, x0 + len(Y_AXIS)):
                sh.cell(r - 1, c).border = Border(bottom=Side(style="thin", color="999999"))
    sh.sheet_properties.outlinePr.summaryBelow = False
    for j, w in enumerate([8, 5, 18, 36, 18, 44], 1):
        sh.column_dimensions[get_column_letter(j)].width = w
        sh.cell(1, j).font = Font(bold=True)
    for y in Y_AXIS:
        sh.column_dimensions[get_column_letter(x0 + y - Y_AXIS[0])].width = 1.4
    sh.column_dimensions[get_column_letter(key_col)].hidden = True
    sh.freeze_panes = sh.cell(3, x0)
    dv = DataValidation(type="list", formula1='"' + ",".join(MARKS) + '"', allow_blank=True)
    sh.add_data_validation(dv)
    dv.add(f"A3:A{r}")
    sp = wb["spot_check"]
    dv2 = DataValidation(type="list", formula1='"right,wrong"', allow_blank=True)
    sp.add_data_validation(dv2)
    if sp.max_row >= 2:
        dv2.add(f"A2:A{sp.max_row}")
    for j, w in enumerate([8, 11, 18, 28, 16, 28, 16, 36, 90, 11, 9, 10], 1):
        sp.column_dimensions[sp.cell(1, j).column_letter].width = w
        sp.cell(1, j).font = Font(bold=True)
    for i in range(2, sp.max_row + 1):
        sp.cell(i, 1).fill = fill("FFF2CC")
        sp.cell(i, 4).fill = sp.cell(i, 5).fill = fill(RED)
        sp.cell(i, 6).fill = sp.cell(i, 7).fill = fill(GREEN)
    wb.save(path)


def choice_of(tag: str, value: str) -> str:
    """One mark on one line -> the block's choice. The line of the right person counts (user, 2026-12-22:
    "only indicated the right choice"); older files had a number or keep on the block's first line."""
    v = str(value or "").strip().lower()
    if not v:
        return ""
    if v == "unsure":
        return "unsure"
    if v in ("reject", "none of these"):
        return "reject"
    if tag in ("1", "2", "3"):
        return tag
    return v if v in ("1", "2", "3") else "keep"      # the "now" line: the man on the rows is right


def read_choices(path: Path) -> pd.DataFrame:
    """choice per key: walk the blocks (the key on the block's first line, the person tag at the start of
    the 'who' cell), the first marked line of a block decides."""
    wb = load_workbook(path, read_only=True)
    sh = wb["decide"]
    rows = list(sh.iter_rows(values_only=True))
    head = list(rows[0])
    kc = head.index("key")
    out, key, part_ = {}, None, ""
    for r in rows[1:]:
        if len(r) > kc and r[kc]:
            key, part_ = str(r[kc]), str(r[1] or "")
            out.setdefault(key, {"choice": "", "part": part_, "key": key})
        if key is None or len(r) < 4 or not r[3]:
            continue
        tag = str(r[3]).split(":")[0].strip()
        ch = choice_of(tag, r[0])
        if ch and not out[key]["choice"]:
            out[key]["choice"] = ch
    return pd.DataFrame(list(out.values()), columns=["choice", "part", "key"])


def build(a) -> int:
    if (a.sheet.parent / f"~${a.sheet.name}").exists() or (REST.parent / f"~${REST.name}").exists():
        sys.exit("a sheet is open in Excel; close it first")
    tabs = build_view(a.date)
    keep = {}
    if a.sheet.exists():
        try:
            old = read_choices(a.sheet)
        except ValueError:          # not a decide sheet (a broken write): no choices in it
            old = pd.DataFrame(columns=["choice", "part", "key"])
        keep = {k: v for k, v in zip(old["key"], old["choice"]) if v}
    for f in a.also_from or []:          # choices from another copy (a backup): only where none is made yet
        o = read_choices(Path(f))
        for k, v in zip(o["key"], o["choice"]):
            if v and not keep.get(k):
                keep[k] = v
                print(f"choice from {Path(f).name}: {k} -> {v}")
    # the spot check marks carry over; with part A done the old spot check stays (from the newest copy
    # that has one: the sheet itself, else its backups)
    copies = ([a.sheet] if a.sheet.exists() else []) + sorted(a.sheet.parent.glob(f"{a.sheet.stem}.bak_*.xlsx"), reverse=True)
    for f in copies:
        try:
            sp = pd.read_excel(f, sheet_name="spot_check", dtype=str).fillna("")
        except (ValueError, KeyError):
            continue
        if sp.empty:
            continue
        col = "suggestion right?" if "suggestion right?" in sp.columns else "right?"
        if tabs["spot_check"].empty:
            tabs["spot_check"] = sp.rename(columns={col: "suggestion right?"})
        else:
            spk = dict(zip(sp["src_row"], sp[col]))
            tabs["spot_check"]["suggestion right?"] = tabs["spot_check"]["src_row"].astype(str).map(spk).fillna("")
        break
    if a.sheet.exists():
        bak = a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
        bak.write_bytes(a.sheet.read_bytes())
    tabs["decide"]["choice"] = tabs["decide"]["key"].map(keep).fillna("")
    r_ = tabs["decide"]["part"].isin(["R", "T"]) & (tabs["decide"]["choice"] == "")
    tabs["decide"].loc[r_, "choice"] = "1"            # the rule's choice, pre-marked: overwrite where wrong
    from add_raa_evidence import Raa, attested_days
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, a.date))      # the timelines show the carried-on terms
    R = pd.read_excel(REST, sheet_name="rows", dtype=str).fillna("")
    row_years = R.assign(y=R["date"].str[:4].astype(int)).groupby("key")["y"].agg(set).to_dict()
    life = pd.read_parquet(ROOT / "1705_1795/audit" / a.date / "remaining_problems_rows.parquet",
                           columns=["delegate_id", "born", "died", "hyp_born", "hyp_died"]).drop_duplicates("delegate_id")
    life = life.set_index(life["delegate_id"].astype(str))
    write(a.sheet, tabs, raa, row_years, life)
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "scripts/add_app_links.py"), str(a.sheet)], capture_output=True, text=True)
    print(r.stdout[-200:] or r.stderr[-200:])
    D = tabs["decide"]
    print("decided and applied already: not shown;",
          {p: f"{int((D['part'] == p).sum())} groups, {int(D.loc[D['part'] == p, 'rows'].sum())} rows" for p in "TRABC"},
          f"families {D['family'].nunique()}, spot checks {len(tabs['spot_check'])}")
    return 0


def accept_a(a) -> int:
    sp = pd.read_excel(a.sheet, sheet_name="spot_check", dtype=str).fillna("")
    col = "suggestion right?" if "suggestion right?" in sp.columns else "right?"
    n, wrong = int(sp[col].isin(["right", "wrong"]).sum()), int((sp[col] == "wrong").sum())
    if n < len(sp):
        sys.exit(f"spot check: {n} of {len(sp)} marked; mark them all first")
    if wrong > MAX_WRONG:
        sys.exit(f"spot check: {wrong} wrong of {n}; part A is not accepted as a whole")
    wb = load_workbook(a.sheet)
    sh = wb["decide"]
    head = [c.value for c in sh[1]]
    kc = head.index("key") + 1
    k, r = 0, 3
    while r <= sh.max_row:
        if sh.cell(r, kc).value and sh.cell(r, 2).value == "A":
            top, end = r, r + 1
            while end <= sh.max_row and not sh.cell(end, kc).value and str(sh.cell(end, 4).value or "")[:1] in "123":
                end += 1
            marked = any(sh.cell(i, 1).value for i in range(top, end))
            one = next((i for i in range(top, end) if str(sh.cell(i, 4).value or "").startswith("1:")), None)
            if not marked and one:
                sh.cell(one, 1).value = THIS
                k += 1
            r = end
        else:
            r += 1
    bak = a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    bak.write_bytes(a.sheet.read_bytes())
    wb.save(a.sheet)
    (a.sheet.with_suffix(".part_a_spot_check.txt")).write_text(f"part A, spot check {n - wrong} right of {n}\n")
    print(f"part A: chose 1 for {k} groups (spot check {n - wrong} right of {n})")
    return 0


def apply(a) -> int:
    if (a.sheet.parent / f"~${a.sheet.name}").exists() or (REST.parent / f"~${REST.name}").exists():
        sys.exit("a sheet is open in Excel; close it first")
    d = read_choices(a.sheet)
    spot = a.sheet.with_suffix(".part_a_spot_check.txt")
    spot_note = spot.read_text().strip() if spot.exists() else ""
    note = f"decide view {dt.date.today():%Y-%m-%d}"
    more = pd.read_excel(a.sheet, sheet_name="more", dtype=str).fillna("").set_index("key")
    get = lambda k, c: str(more.at[k, c]) if k in more.index and c in more.columns else ""
    part_of = d.set_index("key")["part"].to_dict()
    marks = {}
    for key, ch in zip(d["key"], d["choice"]):
        if not ch:
            continue
        sug, rule_id = get(key, "suggestion"), get(key, "rule_id")
        first = rule_id or sug           # line 1 of the block: the rule's choice (part R), else the suggestion
        if ch in ("keep", "reject", "unsure"):
            marks[key] = ({"keep": "keep"}.get(ch, "unsure"),
                          note + ("; rejected the suggestion" if ch == "reject" else ""), "")
            continue
        if get(key, "part") == "T" and ch == "1":      # part T: the earlier choice stands; recorded as re-checked
            v_, c_ = get(key, "verdict"), get(key, "chosen_id")
            if v_:
                marks[key] = (v_, f"{get(key, 'note')}; {RECHECKED}: kept ({note})", c_)
            continue
        ids = [c["id"] for c in parse_candidates(get(key, "candidates"))]
        ordered = get(key, "lines").split() or ([first] + [i for i in ids if i != first] if first else ids)[:3]
        idx = int(ch) - 1
        if idx >= len(ordered):
            continue
        pid = ordered[idx]
        n_ = note + (f"; candidate {ch}" if ch != "1" or not first else "")
        if get(key, "part") == "T":
            n_ += f"; {RECHECKED}: changed"
        elif ch == "1" and rule_id:
            n_ += f"; rule {get(key, 'rule')}: {get(key, 'rule_basis')} (user rule 2026-12-22), checked in the view"
        if ch == "1" and part_of.get(key) == "A" and spot_note:
            n_ += f"; {spot_note}"
        marks[key] = ("accept", n_, "") if pid == sug else ("other", n_, pid)
    done = len(marks)
    if a.write and marks:
        rr.mark_many(REST, marks)
    print(f"choices passed on: {done}")
    return rr.apply(REST, rr.WS, dt.date.today().strftime("%Y%m%d"), a.write)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "accept-a", "apply"):
        s = sub.add_parser(name)
        s.add_argument("--date", default="20261222_recovered")
        s.add_argument("--sheet", type=Path, default=SHEET)
        if name == "apply":
            s.add_argument("--write", action="store_true")
        if name == "build":
            s.add_argument("--also-from", nargs="*", help="also take the choices from these copies (backups)")
    a = ap.parse_args(argv)
    return {"build": build, "accept-a": accept_a, "apply": apply}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
