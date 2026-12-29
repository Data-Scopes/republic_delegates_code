"""Apply the user's decisions on the doubtful groups outside life in release 1.1.0 (2026-12-29, source ``manual``).

The user, 2026-12-29, on the suggestions shown in the chat: "yes, apply them". Groups come from
``review/outside_life_groups_1705_1795_20261229.xlsx`` (key = G|form|first year), plus two groups that the
outside-life check missed because the man has a birth year and no death year (Laas van Jongema, born 1550;
Gellius van Eysinga, born 1590): those rows are taken from the bake by their current id and year.

Kinds of decision:

- a move to another man (``corrections.json``);
- ``not_a_name`` for text that is no name;
- a new added delegate (``new_delegates.json``, ids from ``republic_add_172``) for a man not in the RAA;
- a split (``splits_reviewed.json``): the row keeps the left man and a copy gets the right man.

"keuvel" 1723 waits for the user ("could keuvel be heuvel?"); "johan van eso" 1720 and "van stapelen" 1779 are
left as they are. A move or a split's right half is not applied when that man already stands elsewhere in that
day's list (reported). Backups ``*.bak-before-outside_life_doubtful_20261229``; log
``1705_1795/corrections/manual_outside_life_doubtful_20261229.csv``. ``--dry-run`` only reports.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pandas as pd

from local_paths import local_path

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "review/outside_life_groups_1705_1795_20261229.xlsx"
BAKE = ROOT / "1705_1795/consolidated/attendance_long_1705_1795_20261229.parquet"
TAG, DATE = "outside_life_doubtful_20261229", "2026-12-29"
STAMP = f"{DATE}T00:00:00"

NEW = {  # new added delegates: id -> entry
    "republic_add_172": {"fullname": "Loeff, van der", "hlife": 1794, "provincie": "Zeeland",
                         "note": "'vander loeff' Apr-Nov 1794 in the Zeeland seats; no van der Loeff with an SG term in "
                                 "the RAA (the rows were linked to van der Goes, died 1789)"},
    "republic_add_173": {"fullname": "Huyssen van Kattendijke", "hlife": 1755, "provincie": "Zeeland",
                         "note": "'huyssen van kattendyke' Oct 1755 in the Zeeland seats; no Huyssen van Kattendijke "
                                 "alive in 1755 in the RAA"},
    "republic_add_174": {"fullname": "Lambrechtsen", "hlife": 1743, "provincie": "Zeeland",
                         "note": "'lambrechtsen' March 1743, four years before Willem Barend van Lambrechtsen "
                                 "(republic_add_044) was admitted in 1747: an earlier Lambrechtsen"},
    "republic_add_175": {"fullname": "Pous", "hlife": 1743, "provincie": "Zeeland",
                         "note": "'pous' June 1743 in the Zeeland seats; the only RAA Pous "
                                 "was born 1736"},
}

M, N, A, S = "move", "not_a_name", "added", "split"
D: dict[str, tuple] = {
    # moves
    "G008333|taets van amerongen|1787": (M, "18285", "Taets van Amerongen, Gerard Godert",
                                         "Utrecht seats; the Taets alive and of age (linked man died 1735)"),
    "G008333|taats van amerongen|1787": (M, "18285", "Taets van Amerongen, Gerard Godert", "as 'taets' 1787"),
    "G008333|taets van amerougen|1787": (M, "18285", "Taets van Amerongen, Gerard Godert", "as 'taets' 1787"),
    "G008143|de jonge van campens nienland|1763": (M, "15966", "Jonge van Campensnieuwland, Bonifacius de",
                                                   "his form (linked man died 1713)"),
    "G008110|lynaen van cantes|1750": (M, "17696", "Lynden van Cantes, Albert Adriaan van", "his form, alive"),
    "G008110|van lynaen|1757": (M, "17308", "Lynden tot Hemmen, Willem van", "the only van Lynden in the lists then"),
    "G008108|van lyn|1772": (N, "not_a_name", "no person: first half of 'van lyn | den van swanenburg'",
                             "Diederik van Lynden van Swanenburg (19633), already linked on the second half"),
    "G008110|vander oyen|1707": (M, "18935", "Schimmelpenninck van der Oye, Alexander", "Gelderland seats, alive"),
    # no name
    "G008043|jas|1706": (N, "not_a_name", "no person: 'jas'", "no name"),
    "G008516|breda|1719": (N, "not_a_name", "no person: 'na Breda by Oyen' (travel note)", "no name"),
    "G008516|na breda by oyen|1719": (N, "not_a_name", "no person: 'na Breda by Oyen' (travel note)", "no name"),
    "G008563|joannes mambrede|1720": (N, "not_a_name", "no person: 'joannes mambrede'", "no name"),
    # new added delegates
    "G007919|vander loeff|1794": (A, "republic_add_172", "Loeff, van der", NEW["republic_add_172"]["note"]),
    "G008582|huyssen van kattendyke|1755": (A, "republic_add_173", "Huyssen van Kattendijke",
                                            NEW["republic_add_173"]["note"]),
    "G008582|huissen van kattendyke|1755": (A, "republic_add_173", "Huyssen van Kattendijke",
                                            NEW["republic_add_173"]["note"]),
    "G008762|lambrechtsen|1743": (A, "republic_add_174", "Lambrechtsen", NEW["republic_add_174"]["note"]),
    "G008224|pous|1743": (A, "republic_add_175", "Pous", NEW["republic_add_175"]["note"]),
    # splits: (S, left, right, why)
    "G008009|vestrinck van hoorn|1769": (S, "16261", "20176", "Vestrinck | van Hoorn"),
    "G008009|vestrinckl van hoorn|1769": (S, "16261", "20176", "Vestrinck | van Hoorn"),
    "G008079|lestevenon romswinckel|1785": (S, "13998", "14006", "Lestevenon | Romswinckel"),
    "G008079|lestevenon: romswinckel|1785": (S, "13998", "14006", "Lestevenon | Romswinckel"),
    "G008126|van hoorn d alblaing van giessenburgh|1756": (S, "20176", "18379", "van Hoorn | d'Ablaing van Giessenburg"),
    "G008126|van hoornd dablaiug van giessenburgh|1756": (S, "20176", "18379", "van Hoorn | d'Ablaing van Giessenburg"),
    "G008226|iddekinge clant|1720": (S, "17853", "17562", "Iddekinge (the one in the lists then) | Clant"),
    "G008286|umbgroeve slicher|1735": (S, "17082", "20239", "Umbgrove | Slichers"),
    "G008337|rouse tamminga|1719": (S, "16210", "20149", "Rouse | Tamminga (the one in the lists then)"),
    "G008414|heynsius becker|1707": (S, "14024", "16879", "Heinsius | Becker"),
    "G008414|heynsiusbecker|1708": (S, "14024", "16879", "Heinsius | Becker"),
    "G008414|spanbroeckquint|1708": (S, "16887", "20303", "van Geel van Spanbroek | Quint"),
    "G008712|van welderen lamsweerde|1707": (S, "republic_add_08", "18736", "van Welderen | Lamsweerde"),
    "G008712|van welderen lamweerde|1707": (S, "republic_add_08", "18736", "van Welderen | Lamsweerde"),
}
# rows the outside-life check missed (birth year, no death year): current id + years -> decision
EXTRA = {
    ("21027", 1755, 1765): (M, "15966", "Jonge van Campensnieuwland, Bonifacius de",
                            "his form 'de jonge (van campens nieuwland)'; linked man Laas van Jongema born 1550"),
    ("21206", 1766, 1766): (M, "21723", "Roorda van Eysinga, Schelto Hessel",
                            "the only Eysinga in office in 1766 (GS Friesland 1758-66); linked man born 1590"),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    ws = local_path("worksheet")
    cpath, spath, npath = ws / "corrections.json", ws / "splits_reviewed.json", ws / "new_delegates.json"
    assert not list(ws.glob("~$*")), "a worksheet file is open in Excel"
    corr, splits, newd = (json.loads(p.read_text()) for p in (cpath, spath, npath))
    R = pd.read_excel(SHEET, sheet_name="rows")
    missing = sorted(set(D) - set(R.key))
    assert not missing, f"decision keys not in the sheet: {missing}"
    B = pd.read_parquet(BAKE, columns=["src_row", "j", "m", "d", "delegate_id", "lowerpattern"])
    B["id"] = [corr.get(str(int(k)), {}).get("to_id", str(v)) for k, v in zip(B.src_row, B.delegate_id)]
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d)).dt.strftime("%Y-%m-%d")
    on_day = B.groupby("date").id.agg(set)

    todo = [(x.key, str(int(x.src_row)), x.date, x.written, str(x.linked_id), D[x.key])
            for x in R[R.key.isin(D)].itertuples()]
    for (cid, y0, y1), dec in EXTRA.items():
        s = B[(B.id == cid) & B.j.between(y0, y1)]
        todo += [(f"{cid}|{y0}-{y1}", str(int(r.src_row)), r.date, r.lowerpattern, cid, dec) for r in s.itertuples()]

    log, blocked, kept = [], [], 0
    for key, k, date, written, from_id, dec in todo:
        old = corr.get(k)
        if old and old.get("source") == "manual" and old.get("updated_at") != STAMP:
            kept += 1
            continue
        day = on_day.get(date, set())
        if dec[0] == S:
            _, left, right, why = dec
            if right in day:
                blocked.append((key, date, right))
                continue
            splits[k] = {"left_id": left, "right_id": right, "source": "manual", "updated_at": STAMP,
                         "note": f"{written}|{left}|{right}; outside life ({key}): {why}; user {DATE}"}
            to_id = f"{left}+{right}"
        else:
            kind, to_id, name, why = dec
            if kind != N and to_id in day:
                blocked.append((key, date, to_id))
                continue
            corr[k] = {"to_id": to_id, "from_id": (old or {}).get("from_id", from_id), "name": name,
                       "updated_at": STAMP, "source": "manual"}
        log.append({"src_row": k, "date": date, "written": written, "from_id": from_id, "to_id": to_id,
                    "kind": dec[0], "source": "manual", "note": f"outside life ({key}): {dec[-1]}; user {DATE}"})
    lg = pd.DataFrame(log)
    print(f"rows: {len(lg)}; manual kept: {kept}; blocked (already in that day's list): {blocked}")
    print(lg.groupby(["kind", "to_id"]).size().to_string())
    have = {x["delegate_id"] for x in newd}
    add = [{"delegate_id": i, "added_by": "manual", **v, "source": f"attendance lists {v['hlife']}"}
           for i, v in NEW.items() if i not in have]
    print("new delegates:", [x["delegate_id"] for x in add])
    if a.dry_run:
        return
    for p in (cpath, spath, npath):
        bak = p.with_name(f"{p.name}.bak-before-{TAG}")
        if not bak.exists():
            shutil.copy2(p, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    spath.write_text(json.dumps(splits, ensure_ascii=False, indent=2))
    npath.write_text(json.dumps(newd + add, ensure_ascii=False, indent=2))
    out = ROOT / f"1705_1795/corrections/manual_{TAG}.csv"
    lg.to_csv(out, index=False)
    print(f"written corrections, splits, new delegates (backups *.bak-before-{TAG}); log {out}")


if __name__ == "__main__":
    main()
