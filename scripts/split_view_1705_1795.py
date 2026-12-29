# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow", "openpyxl", "tabulate"]
# ///
"""A split view: attendance rows whose written form holds two delegates run together ("van Slingelandt Bout",
"Burmania Rengers"). The user, 2026-12-22: "we should think about a split for concatenated names" — "pretty
common" — "i opted for 2 assignments to 1 row" — "but they are hard to spot for me".

The old splits (``staged_splits.json``, 423) sit on the wrong rows (their keys were the notebook's row numbers,
read by the key migration as the app's; the second man's name fits the row in 1% of them) and are not used.
They came from the user's review list ``supicious_patterns_corrected.csv`` (person, written form, neighbour,
mark: blank = run together, the left man right; 2 = run together, the left man wrong too; 1 = the whole row is
another man; x = no split). That list is matched here again by the row's own text.

Candidates
  list       a pair of the review list with mark blank or 2, by the row's text (lowerpattern)
  detector   the form splits at a word boundary into two halves that each name a different man with an SG
             term that year (RAA terms, carried on by attendance), and no one man's name and lordships cover
             both halves (Lynden tot Hemmen is one man)
A list pair counts only when both halves hold a name word and no one man's name and lordships cover the form
(blank is also an unmarked line). A half is resolved to one man: the only fitting candidate (alive and 18+, best
name and lordship fit, with an SG term then; else the only one alive); the list's ids (made with older ids, often
wrong) only where that fails.

Evidence per block: the review list's mark; how often the right man is missing from the day's list (a run-
together name hides him there); whether the left man is on the day's list elsewhere (then the row is not his).

    uv run scripts/split_view_1705_1795.py build          # review/split_1705_1795.xlsx
    uv run scripts/split_view_1705_1795.py apply [--write] # the marks -> worksheet splits_reviewed.json

The sheet: one block per (form, left man, right man); its first line carries the mark: "split" (pre-filled
where the review list said so and both halves resolve), "one man" (no split; the row keeps its man), "unsure".
Timelines as in the decide view: the man now on the rows, the left man, the right man.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).parent))
from add_raa_evidence import Raa, attested_days, words  # noqa: E402
from decide_view_1705_1795 import (LEGEND, Y_AXIS, day_links, state_words, year_colours)  # noqa: E402
from rule_choice_1705_1795 import name_score  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
WS = local_path("worksheet")
LIST = WS / "supicious_patterns_corrected.csv"
OUT_SHEET = ROOT / "review" / "split_1705_1795.xlsx"
SPLITS = WS / "splits_reviewed.json"
DATE = "20261222_recovered"
SPLIT, ONE, UNSURE = "split", "one man", "unsure"
MARKS = [SPLIT, ONE, UNSURE]


def load_rows(date: str) -> pd.DataFrame:
    x = pd.read_parquet(ROOT / "1705_1795/audit" / date / "remaining_problems_rows.parquet",
                        columns=["src_row", "j", "delegate_id", "form", "lowerpattern", "fullname", "type"])
    b = pd.read_parquet(ROOT / f"1705_1795/consolidated/attendance_long_1705_1795_{date}.parquet",
                        columns=["src_row", "m", "d", "offset"])
    x = x.merge(b, on="src_row")
    x["day"] = pd.to_datetime(dict(year=x["j"], month=x["m"], day=x["d"]), errors="coerce")
    x["date"] = x["day"].dt.strftime("%Y-%m-%d")
    co = json.loads((WS / "corrections.json").read_text())
    x["now"] = [str(co[str(s)]["to_id"]) if str(s) in co else str(d) for s, d in zip(x["src_row"], x["delegate_id"])]
    x["lp"] = x["lowerpattern"].fillna("").str.lower().str.strip()
    x["form"] = x["form"].fillna("")
    return x


def review_list() -> pd.DataFrame:
    d = pd.read_csv(LIST, sep=";", dtype=str, keep_default_na=False)
    d.columns = [c.lstrip("\ufeff") for c in d.columns]
    d["lp"] = d["pattern_normalised"].str.lower().str.strip()
    d["mark"] = d["ignore"].str.strip()
    to, nb = d["to_delegate_id"].str.strip(), d["neighbor_did"].str.strip()
    d["left"] = [t if m == "2" else did for m, t, did in zip(d["mark"], to, d["delegate_id"])]
    d["right"] = [n if m == "2" else (t or n) for m, t, n in zip(d["mark"], to, nb)]
    return d


def name_words(text) -> list[str]:
    from add_raa_evidence import PARTICLES
    return [w for w in words(text) if len(w) >= 4 and w not in PARTICLES]


class Resolver:
    def __init__(self, raa):
        self.raa, self.cache = raa, {}

    def fits(self, c, day) -> bool:
        return self.raa.alive(c, day) is True

    def half(self, text: str, day) -> str:
        """The one man a half names on a day: best name/lordship fit, with an SG term; else the only alive."""
        k = (text, day.year)
        if k in self.cache:
            return self.cache[k]
        cs = [c for c in self.raa.by_name(text) if self.fits(c, day)]
        out = ""
        if cs:
            sc = {c: name_score(self.raa, c, text)[0] for c in cs}
            top = max(sc.values())
            best = [c for c in cs if sc[c] == top]
            sg = [c for c in best if self.raa.in_sg(c, day)]
            if len(sg) == 1:
                out = str(sg[0])
            elif not sg and len(best) == 1:
                out = str(best[0])
        self.cache[k] = out
        return out

    def one_man(self, form: str, day) -> bool:
        """One man's name and lordships cover every name word of the form."""
        from difflib import SequenceMatcher
        from rule_choice_1705_1795 import spell
        ws = [w for w in words(form) if len(w) >= 4]
        for c in self.raa.by_name(form):
            if not self.fits(c, day):
                continue
            # surname, lordships and the tussenvoegsel: the RAA files the first half of some double names there
            # (Joan "Abbekerk" Crap)
            ks = {spell(k) for k in self.raa.keys(c)} | {spell(k) for k in name_words(self.raa.person(c)["tussenvoegsel"] or "")}
            if all(any(spell(w)[:1] == k[:1] and SequenceMatcher(None, spell(w), k).ratio() >= 0.8 for k in ks)
                   for w in ws):
                return True
        return False


def detect(x: pd.DataFrame, res: Resolver) -> dict:
    """form -> {year: (left text, right text)} for forms that read as two SG men."""
    u = x.loc[x["form"] != "", ["form", "j"]].drop_duplicates()
    u = u[[len([w for w in words(f) if len(w) >= 4]) >= 2 for f in u["form"]]]
    out = defaultdict(dict)
    for f, y in zip(u["form"], u["j"]):
        day = pd.Timestamp(int(y), 6, 30)
        if res.one_man(f, day):
            continue
        ws = f.split()
        for i in range(1, len(ws)):
            lt, rt = " ".join(ws[:i]), " ".join(ws[i:])
            if not [w for w in words(lt) if len(w) >= 4] or not [w for w in words(rt) if len(w) >= 4]:
                continue
            L = {c for c in res.raa.by_name(lt) if res.raa.in_sg(c, day) and res.fits(c, day)}
            R = {c for c in res.raa.by_name(rt) if res.raa.in_sg(c, day) and res.fits(c, day)}
            if L and R and not (L & R):
                out[f][int(y)] = (lt, rt)
                break
    return out


def candidates(x: pd.DataFrame, res: Resolver) -> pd.DataFrame:
    """One line per row that may hold two men: src_row, left id, right id, source, the list's mark."""
    rl = review_list()
    lst = rl[rl["mark"].isin(["", "2", "1", "x"])]
    by_lp = {lp: g for lp, g in lst.groupby("lp")}
    det = detect(x, res)
    rows = []
    for r in x.itertuples(index=False):
        src, mark, left, right, lt, rt, list_ids = "", "", "", "", "", "", ("", "")
        if r.lp in by_lp:
            g = by_lp[r.lp]
            m = g[g["delegate_id"] == str(r.delegate_id)]
            e = (m if len(m) else g).iloc[0]
            mark = e["mark"] or "blank"
            if mark in ("x", "1"):
                continue          # the user: no split here
            lt, rt = e["left_half"], e["right_half"]
            # blank is also an unmarked line: only a pair whose halves both hold a name word and that no one
            # man's name covers counts ("van | grovestins", "steenlacq" do not)
            if name_words(lt) and name_words(rt) and not res.one_man(r.form or r.lp, r.day):
                src = "list"
                list_ids = (e["left"], e["right"])
            else:
                lt = rt = ""
        if not src and r.form in det and int(r.j) in det[r.form]:
            src = "detector"
            lt, rt = det[r.form][int(r.j)]
        if not src:
            continue
        left, right = res.half(lt, r.day), res.half(rt, r.day)      # resolved fresh; the list's ids (made with
        if src == "list":                                             # older ids) only where that fails
            left, right = left or list_ids[0], right or list_ids[1]
        rows.append({"src_row": int(r.src_row), "date": r.date, "j": int(r.j), "form": r.form or r.lp,
                     "written": r.lowerpattern, "now": r.now, "type": r.type, "source": src, "list_mark": mark,
                     "left_text": lt, "right_text": rt, "left": left, "right": right})
    return pd.DataFrame(rows)


def day_evidence(c: pd.DataFrame, x: pd.DataFrame) -> pd.DataFrame:
    rows_of_day = x.groupby(["date", "now"]).size().to_dict()
    # on another row of the day (the row itself does not count)
    c["right_elsewhere"] = [bool(rt) and rows_of_day.get((d, rt), 0) - (1 if rt == n else 0) > 0
                            for d, rt, n in zip(c["date"], c["right"], c["now"])]
    c["left_elsewhere"] = [bool(lt) and rows_of_day.get((d, lt), 0) - (1 if lt == n else 0) > 0
                           for d, lt, n in zip(c["date"], c["left"], c["now"])]
    return c


def blocks(c: pd.DataFrame, raa) -> pd.DataFrame:
    g = c.groupby(["form", "left", "right"], dropna=False)
    out = []
    for (form, left, right), h in g:
        y0, y1 = int(h["j"].min()), int(h["j"].max())
        lab = lambda i: raa.label(int(i)) if str(i).isdigit() else (str(i) or "?")
        nowc = h["now"].value_counts()
        ev = []
        if (h["source"] == "list").any():
            ev.append(f"your review list: {', '.join(sorted(set(h['list_mark'])))}")
        if (h["source"] == "detector").any():
            ev.append("detector: two SG men")
        if right:
            miss = int((~h["right_elsewhere"]).sum())
            ev.append(f"right man missing from the day's list on {miss} of {len(h)} days")
        if left and h["left_elsewhere"].any():
            ev.append(f"⚠ left man elsewhere on the day's list on {int(h['left_elsewhere'].sum())} days")
        both = bool(left) and bool(right) and left != right
        pre = SPLIT if both and (h["source"] == "list").any() else ""
        out.append({"mark": pre, "form": form, "period": f"{y0}–{y1}" if y0 != y1 else str(y0), "rows": len(h),
                    "now": nowc.index[0], "now_name": lab(nowc.index[0]), "left": left, "left_name": lab(left),
                    "right": right, "right_name": lab(right), "evidence": "; ".join(ev),
                    "warn": "" if both else "⚠ a half does not resolve to one man: set the ids in 'more'",
                    "years": set(h["j"]), "day": h["date"].min(),
                    "key": f"{form}|{left}|{right}", "src_rows": " ".join(str(s) for s in sorted(h["src_row"]))})
    B = pd.DataFrame(out)
    return B.sort_values(["rows", "key"], ascending=[False, True]).reset_index(drop=True)


def write(path: Path, B: pd.DataFrame, raa, life: pd.DataFrame) -> None:
    left = ["mark", "form", "who", "then", "why / warning"]
    more = B.drop(columns=["years"])[["key", "form", "period", "rows", "now", "now_name", "left", "left_name", "right",
                                     "right_name", "evidence", "src_rows"]]
    more = more.assign(left_override="", right_override="")
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame(columns=left).to_excel(xw, sheet_name="split", index=False)
        more.to_excel(xw, sheet_name="more", index=False)
        pd.DataFrame([{"build": DATE, "built_on": f"{dt.date.today():%Y-%m-%d}",
                       "script": "scripts/split_view_1705_1795.py",
                       "marks": "split / one man / unsure on the block's first line; ids to override in 'more'"}]) \
            .to_excel(xw, sheet_name="info", index=False)
    wb = load_workbook(path)
    sh = wb["split"]
    fill = lambda col: PatternFill("solid", fgColor=col)
    links = day_links(sorted(set(B["day"])))
    x0 = len(left) + 1
    key_col = x0 + len(Y_AXIS) + 1
    sh.cell(1, key_col).value = "key"
    for y in Y_AXIS:
        if y % 10 == 0 and y + 9 <= Y_AXIS[-1]:
            c0 = x0 + y - Y_AXIS[0]
            sh.merge_cells(start_row=1, start_column=c0, end_row=1, end_column=c0 + 9)
            sh.cell(1, c0).value = str(y)
            sh.cell(1, c0).font = Font(bold=True, size=8)
    r = 2
    sh.cell(r, 2).value = "legend:"
    lc = x0
    for txt, col in LEGEND:
        sh.cell(r, lc).fill = fill(col)
        sh.cell(r, lc + 1).value = txt
        sh.cell(r, lc + 1).font = Font(size=8)
        lc += 14
    r += 1
    for b in B.to_dict("records"):
        top = r
        for tag, pid, name in (("now", b["now"], b["now_name"]), ("left", b["left"], b["left_name"]),
                               ("right", b["right"], b["right_name"])):
            lr = life.loc[str(pid)].to_dict() if str(pid) in life.index else None
            cols = year_colours(raa, pid, lr) if pid else {y: "FFFFFF" for y in Y_AXIS}
            sh.cell(r, 3).value = f"{tag}: {name}"
            sh.cell(r, 4).value = state_words(cols, b["years"]) if pid else ""
            for y in Y_AXIS:
                c = sh.cell(r, x0 + y - Y_AXIS[0])
                c.fill = fill(cols.get(y, "FFFFFF"))
                if y in b["years"]:
                    c.value = "●"
                    c.font = Font(size=7)
                    c.alignment = Alignment(horizontal="center")
            r += 1
        sh.cell(top, 1).value = b["mark"]
        for i in range(top, r):
            sh.cell(i, 1).fill = fill("FFF2CC")
        sh.cell(top, 2).value = f"{b['form']} ({b['rows']} rows, {b['period']})"
        if links.get(b["day"]):
            sh.cell(top, 2).hyperlink = links[b["day"]]
            sh.cell(top, 2).font = Font(color="0563C1", underline="single")
        sh.cell(top, 5).value = b["evidence"]
        if b["warn"]:
            sh.cell(top + 1, 5).value = b["warn"]
            sh.cell(top + 1, 5).fill = fill("FFEB9C")
        sh.cell(top, key_col).value = b["key"]
        for c in range(1, x0 + len(Y_AXIS)):
            sh.cell(r - 1, c).border = Border(bottom=Side(style="thin", color="999999"))
    sh.column_dimensions[get_column_letter(key_col)].hidden = True
    for j, w in enumerate([9, 34, 40, 18, 60], 1):
        sh.column_dimensions[get_column_letter(j)].width = w
    for y in Y_AXIS:
        sh.column_dimensions[get_column_letter(x0 + y - Y_AXIS[0])].width = 1.6
    sh.freeze_panes = sh.cell(3, x0)
    dv = DataValidation(type="list", formula1='"' + ",".join(MARKS) + '"', allow_blank=True)
    sh.add_data_validation(dv)
    dv.add(f"A3:A{max(r, 3)}")
    wb.save(path)


def read_marks(path: Path) -> dict:
    wb = load_workbook(path, read_only=True)
    sh = wb["split"]
    rows = list(sh.iter_rows(values_only=True))
    kc = list(rows[0]).index("key")
    return {str(r[kc]): str(r[0] or "").strip() for r in rows[1:] if len(r) > kc and r[kc]}


def build(a) -> int:
    if (a.sheet.parent / f"~${a.sheet.name}").exists():
        sys.exit("the split sheet is open in Excel; close it first")
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, DATE))
    raa.build_index()
    x = load_rows(DATE)
    c = day_evidence(candidates(x, Resolver(raa)), x)
    B = blocks(c, raa)
    if a.sheet.exists():                       # marks made already stay (by key); backup first
        old = read_marks(a.sheet)
        B["mark"] = [old.get(k) or m for k, m in zip(B["key"], B["mark"])]
        a.sheet.with_name(f"{a.sheet.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx").write_bytes(a.sheet.read_bytes())
    life = pd.read_parquet(ROOT / "1705_1795/audit" / DATE / "remaining_problems_rows.parquet",
                           columns=["delegate_id", "born", "died", "hyp_born", "hyp_died"]).drop_duplicates("delegate_id")
    life = life.set_index(life["delegate_id"].astype(str))
    write(a.sheet, B, raa, life)
    c.to_parquet(a.sheet.with_suffix(".rows.parquet"), index=False)
    print(f"candidate rows {len(c)} (list {int((c['source'] == 'list').sum())}, detector "
          f"{int((c['source'] == 'detector').sum())}); blocks {len(B)}, pre-marked split {int((B['mark'] == SPLIT).sum())} "
          f"({int(B.loc[B['mark'] == SPLIT, 'rows'].sum())} rows); a half unresolved {int((B['warn'] != '').sum())}")
    print(f"wrote {a.sheet.relative_to(ROOT)}")
    return 0


def apply(a) -> int:
    if (a.sheet.parent / f"~${a.sheet.name}").exists():
        sys.exit("the split sheet is open in Excel; close it first")
    marks = read_marks(a.sheet)
    more = pd.read_excel(a.sheet, sheet_name="more", dtype=str).fillna("").set_index("key")
    c = pd.read_parquet(a.sheet.with_suffix(".rows.parquet"))
    raa = Raa()
    typed = typed_halves(a.sheet, raa)        # names typed over a half count as overrides
    now = f"{dt.datetime.now():%Y-%m-%dT%H:%M:%S}"
    new, skipped = {}, []
    for key, m in marks.items():
        if key not in more.index:
            continue
        e = more.loc[key]
        ty = typed.get(key, {})
        left = e["left_override"] or ty.get("left") or e["left"]
        right = e["right_override"] or ty.get("right") or e["right"]
        # unmarked, but both halves named by the user and different: a split (as in auto, 'your names')
        if not m and ty and left and right and left != right:
            m = SPLIT
            marks[key] = m
        if m != SPLIT:
            continue
        if not (left and right) or left == right:
            skipped.append(key)
            continue
        for s in str(e["src_rows"]).split():
            new[s] = {"left_id": left, "right_id": right, "source": "split_view", "updated_at": now,
                      "note": f"{key}; {e['evidence']}"}
    old = json.loads(SPLITS.read_text()) if SPLITS.exists() else {}
    print(f"split blocks {sum(m == SPLIT for m in marks.values())}, rows {len(new)}; skipped (a half without an id) "
          f"{len(skipped)}; in {SPLITS.name} before: {len(old)}")
    if a.write:
        if SPLITS.exists():
            SPLITS.with_name(f"{SPLITS.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.json").write_bytes(SPLITS.read_bytes())
        old.update(new)
        SPLITS.write_text(json.dumps(dict(sorted(old.items(), key=lambda kv: int(kv[0]))), ensure_ascii=False, indent=1))
        print(f"written: {SPLITS} ({len(old)} rows)")
    else:
        print("dry run: nothing written (use --write)")
    return 0


AUTO_CSV = ROOT / "review" / "split_1705_1795.auto.csv"


def typed_halves(path: Path, raa) -> dict:
    """Names the user typed over a block's left/right line ('left: ?' -> 'left: Philip Jacob Brakell 1734-1808'):
    key -> {'left'|'right': id}. An id in brackets counts; else the RAA label must match exactly. Text that names
    nobody ('left: heemstede') is left out (the block's mark says what it means)."""
    import re
    labels = {}
    for pid in raa.p.index:
        labels.setdefault(" ".join(raa.label(raa.pid(pid)).split()), raa.pid(pid))
    wb = load_workbook(path, read_only=True)
    rows = list(wb["split"].iter_rows(values_only=True))
    kc = list(rows[0]).index("key")
    out, key = defaultdict(dict), None
    for r in rows[1:]:
        if len(r) > kc and r[kc]:
            key = str(r[kc])
        t = str(r[2] or "").strip() if len(r) > 2 else ""
        m = re.match(r"^(left|right):\s*(.+)$", t)
        if not key or not m or m.group(2).strip() == "?":
            continue
        side, name = m.group(1), " ".join(m.group(2).split())
        built = key.split("|")[1 if side == "left" else 2]
        if built and name == " ".join(raa.label(int(built)).split()):
            continue
        i = re.search(r"\((\d+)\)\s*$", name)
        pid = int(i.group(1)) if i else labels.get(name)
        if pid:
            out[key][side] = str(raa.pid(pid))
    return dict(out)


def auto(a) -> int:
    """Settle what the evidence settles, show only the rest (user, 2026-12-23: "accept everything that is resolved
    and only present me the remaining unknowns, this is taking too much time"; and use the reviewed blocks to fill
    in others). Per block (the user's own marks stay):

      fill   a half without a man: the man now on the rows when his name or lordships fit it (and he is not the
             other half's man); else the only man of that name, alive, who sat on every day of the block (an RAA SG
             term or fine rows within 30 days) and is not the other half's man
      split  both halves name different men, the right man is not on the day's list elsewhere on every day, the
             left man on none (as 'van burum rouse', marked split by the user)
      one    a half is the other man's own name, lordship or tussenvoegsel ('heemstede ploos van amstel', marked
             one man by the user)
      open   the rest: to --out (only these blocks)

    --write: the splits (with the user's) go to splits_reviewed.json (source split_auto / split_view), every
    decision with its basis to split_1705_1795.auto.csv, and the open blocks to the new sheet --out."""
    from bisect import bisect_left
    from difflib import SequenceMatcher
    from rule_choice_1705_1795 import fine_rows, spell
    if (a.sheet.parent / f"~${a.sheet.name}").exists():
        sys.exit("the split sheet is open in Excel; close it first")
    raa = Raa()
    raa.extend_by_attendance(attested_days(raa, DATE))
    raa.build_index()
    x = load_rows(DATE)
    c = pd.read_parquet(a.sheet.with_suffix(".rows.parquet"))
    B = blocks(c, raa)
    marks = read_marks(a.sheet)
    typed = {} if a.no_typed else typed_halves(a.sheet, raa)
    print(f"names you typed: {sum(len(v) for v in typed.values())} halves in {len(typed)} blocks")
    more = pd.read_excel(a.sheet, sheet_name="more", dtype=str).fillna("").set_index("key")
    f = fine_rows(DATE).dropna(subset=["day"])
    f = f[f["type"] == "ok"]
    f["pid"] = [raa.pid(i) for i in f["delegate_id"]]
    days_by = f.dropna(subset=["pid"]).groupby("pid")["day"].apply(lambda s: sorted(set(s))).to_dict()
    on_day = x.groupby("date")["now"].apply(lambda s: s.value_counts().to_dict()).to_dict()

    def sat(p, d):
        if raa.in_sg(p, d):
            return True
        ds = days_by.get(p, [])
        i = bisect_left(ds, d - pd.Timedelta(days=30))
        return i < len(ds) and ds[i] <= d + pd.Timedelta(days=30)

    def own(p, text):          # the text is all p's own name words (surname, lordships, tussenvoegsel)
        r = raa.person(int(p))
        if r is None:
            return False
        ks = {spell(k) for k in raa.keys(int(p))} | {spell(k) for k in name_words(r["tussenvoegsel"] or "")}
        ws = name_words(text)
        return bool(ws) and all(any(SequenceMatcher(None, spell(w), k).ratio() >= 0.8 for k in ks) for w in ws)

    out = []
    for b in B.to_dict("records"):
        key = b["key"]
        e = more.loc[key] if key in more.index else None
        h = c[(c["form"] + "|" + c["left"].astype(str) + "|" + c["right"].astype(str)) == key]
        days = [pd.Timestamp(d) for d in h["date"]]
        lt, rt = h["left_text"].iloc[0], h["right_text"].iloc[0]
        left = (e["left_override"] if e is not None and e["left_override"] else b["left"])
        right = (e["right_override"] if e is not None and e["right_override"] else b["right"])
        ty = typed.get(key, {})
        left, right = ty.get("left", left), ty.get("right", right)
        user_ids = bool(ty)
        now = b["now"]
        basis = []
        if left and left == right and not user_ids:
            # the cut sits in the wrong place ('uytterwyck tot | alerdinck gockinga': his lordship went right):
            # another cut whose left part is all his own name and whose right part names another man who sat then
            ws_ = str(b["form"]).split()
            for i in range(len(ws_) - 1, 0, -1):
                lt2, rt2 = " ".join(ws_[:i]), " ".join(ws_[i:])
                if not name_words(rt2) or not own(left, lt2):
                    continue
                cs = [p for p in raa.by_name(rt2) if str(p) != left
                      and all(raa.alive(p, d) is True and sat(p, d) for d in days)]
                if len(cs) == 1:
                    lt, rt, right = lt2, rt2, str(cs[0])
                    basis.append(f"cut as '{lt2} | {rt2}': {raa.label(cs[0])} (the only one of that name who sat then)")
                    break
            if left == right:          # the mirror: the right part is his, the left part another man ('changuion geelvinck')
                for i in range(1, len(ws_)):
                    lt2, rt2 = " ".join(ws_[:i]), " ".join(ws_[i:])
                    if not name_words(lt2) or not own(right, rt2):
                        continue
                    cs = [p for p in raa.by_name(lt2) if str(p) != right
                          and all(raa.alive(p, d) is True and sat(p, d) for d in days)]
                    if len(cs) == 1:
                        lt, rt, left = lt2, rt2, str(cs[0])
                        basis.append(f"cut as '{lt2} | {rt2}': {raa.label(cs[0])} (the only one of that name who sat then)")
                        break
        for side in ("left", "right"):
            if (left if side == "left" else right):
                continue
            text, other = (lt, right) if side == "left" else (rt, left)
            pick = ""
            if now and now != other and name_score(raa, int(now), text)[0] > 0:
                pick, why = now, "the man now on the rows fits it"
            else:
                cs = [p for p in raa.by_name(text) if str(p) != other
                      and all(raa.alive(p, d) is True and sat(p, d) for d in days)]
                if len(cs) == 1:
                    pick, why = str(cs[0]), "the only one of that name who sat then"
            if pick:
                basis.append(f"{side} half '{text}': {raa.label(int(pick))} ({why})")
                left, right = (pick, right) if side == "left" else (left, pick)
        user = marks.get(key, "")
        pre = b["mark"]                                   # the build's pre-fill (the review list)
        decision, why = "", ""
        if user and user != pre:
            decision, why = user, "your mark"
        elif user_ids and left and right and left != right:
            decision, why = SPLIT, "your names"
        elif left and right and left != right:
            r_else = sum(on_day.get(d, {}).get(right, 0) - (1 if right == r_now else 0) > 0
                         for d, r_now in zip(h["date"], h["now"]))
            l_else = sum(on_day.get(d, {}).get(left, 0) - (1 if left == r_now else 0) > 0
                         for d, r_now in zip(h["date"], h["now"]))
            if l_else == 0 and r_else < len(h):
                decision = SPLIT
                why = ("your review list; " if pre == SPLIT else "") + \
                    f"the right man missing from the day's list on {len(h) - r_else} of {len(h)} days, the left man not elsewhere"
            else:
                why = f"day's list: left man elsewhere on {l_else}, right man on {r_else} of {len(h)} days"
        elif bool(left) != bool(right):
            man, text = (left, rt) if left else (right, lt)
            if own(man, text):
                decision, why = ONE, f"'{text}' is {raa.label(int(man))}'s own name or lordship"
        out.append({"key": key, "form": b["form"], "rows": b["rows"], "period": b["period"], "decision": decision,
                    "by": "you" if why in ("your mark", "your names") else ("auto" if decision else ""), "left": left, "right": right,
                    "left_name": raa.label(int(left)) if left else "", "right_name": raa.label(int(right)) if right else "",
                    "basis": "; ".join(basis + [why]) if why else "; ".join(basis), "src_rows": b["src_rows"]})
    D = pd.DataFrame(out)
    s = D.assign(decision=D["decision"].replace("", "open")).groupby(["decision", "by"]).agg(
        blocks=("key", "size"), rows=("rows", "sum"))
    print(s.to_markdown())
    filled = D["basis"].str.contains("half '").sum()
    print(f"halves filled in: {filled} blocks")
    if not a.write:
        D.to_csv(AUTO_CSV.with_suffix(".dryrun.csv"), index=False)
        print(f"dry run: nothing written (use --write); decisions in {AUTO_CSV.with_suffix('.dryrun.csv').name}")
        return 0
    D.to_csv(AUTO_CSV, index=False)
    now_ts = f"{dt.datetime.now():%Y-%m-%dT%H:%M:%S}"
    new = {}
    for r in D[D["decision"] == SPLIT].itertuples(index=False):
        for s_ in str(r.src_rows).split():
            new[s_] = {"left_id": r.left, "right_id": r.right, "source": "split_view" if r.by == "you" else "split_auto",
                       "updated_at": now_ts, "note": f"{r.key}; {r.basis}"}
    old = json.loads(SPLITS.read_text()) if SPLITS.exists() else {}
    if SPLITS.exists():
        SPLITS.with_name(f"{SPLITS.stem}.bak_{dt.datetime.now():%Y%m%d_%H%M%S}.json").write_bytes(SPLITS.read_bytes())
    old.update(new)
    SPLITS.write_text(json.dumps(dict(sorted(old.items(), key=lambda kv: int(kv[0]))), ensure_ascii=False, indent=1))
    print(f"written: {SPLITS} ({len(old)} rows, {len(new)} from this run); decisions: {AUTO_CSV.relative_to(ROOT)}")
    if a.no_sheet:
        print("no sheet written (--no-sheet)")
        return 0
    rest = D[D["decision"] == ""].set_index("key")
    O = B[B["key"].isin(rest.index)].copy()
    O["left"], O["right"] = O["key"].map(rest["left"]), O["key"].map(rest["right"])
    lab = lambda i: raa.label(int(i)) if str(i).isdigit() else "?"
    O["left_name"], O["right_name"] = O["left"].map(lab), O["right"].map(lab)
    O["evidence"] = O["evidence"] + O["key"].map(lambda k: f"; {rest.at[k, 'basis']}" if rest.at[k, "basis"] else "")
    O["warn"] = ["" if (l and r_ and l != r_) else "⚠ a half does not resolve to one man: set the ids in 'more'"
                 for l, r_ in zip(O["left"], O["right"])]
    O["mark"] = ""
    for prev in (a.keep_from or []):       # marks and typed names from an earlier sheet of open blocks (by key)
        if (prev.parent / f"~${prev.name}").exists():
            sys.exit(f"{prev.name} is open in Excel; close it first")
        pm, pt = read_marks(prev), typed_halves(prev, raa)
        O["mark"] = [pm.get(k) or m for k, m in zip(O["key"], O["mark"])]
        for side in ("left", "right"):
            O[side] = [pt.get(k, {}).get(side, v) for k, v in zip(O["key"], O[side])]
            O[f"{side}_name"] = O[side].map(lab)
        print(f"kept from {prev.name}: {sum(bool(pm.get(k)) for k in O['key'])} marks, "
              f"{sum(len(pt.get(k, {})) for k in O['key'])} typed names")
    if a.out.exists():
        sys.exit(f"{a.out.name} exists; give a new --out (the user's sheets are never overwritten)")
    life = pd.read_parquet(ROOT / "1705_1795/audit" / DATE / "remaining_problems_rows.parquet",
                           columns=["delegate_id", "born", "died", "hyp_born", "hyp_died"]).drop_duplicates("delegate_id")
    life = life.set_index(life["delegate_id"].astype(str))
    write(a.out, O.reset_index(drop=True), raa, life)
    c.to_parquet(a.out.with_suffix(".rows.parquet"), index=False)
    print(f"open blocks {len(O)} ({int(O['rows'].sum())} rows) -> {a.out.resolve().relative_to(ROOT)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "apply", "auto"):
        s = sub.add_parser(name)
        s.add_argument("--sheet", type=Path, default=OUT_SHEET)
        if name in ("apply", "auto"):
            s.add_argument("--write", action="store_true")
        if name == "auto":
            s.add_argument("--out", type=Path, default=ROOT / "review" / "split_1705_1795.v2.xlsx")
            s.add_argument("--keep-from", type=Path, nargs="*", help="carry marks and typed names from these sheets")
            s.add_argument("--no-sheet", action="store_true", help="write the splits only, not the sheet of open blocks")
            s.add_argument("--no-typed", action="store_true", help="leave the names typed in the sheet out (a check)")
    a = ap.parse_args(argv)
    return {"build": build, "apply": apply, "auto": auto}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
