"""Apply the evident decisions on the attendance rows outside life in release 1.1.0 (2026-12-29, source ``manual``).

User 2026-12-29: fix the rows outside life before 1.1.0 is published; "no sheet unless absolutely necessary":
evident cases are decided by the usual rules, doubtful ones go to the user in the chat. Groups come from
``review/outside_life_groups_1705_1795_20261229.xlsx`` (analysis by ``outside_life_groups_1705_1795.py``; key =
G|form|first year). Evident means: the form fits the man and he holds an SG term or a GR Holland term on those
days, or the form (or a close variant) is his in the same years by pattern; or the written form is no name
(mark ``not_a_name``). A row is not moved if the target already stands elsewhere in that day's list (reported).

Writes ``corrections.json`` after a backup ``corrections.json.bak-before-outside_life_20261229`` and the log
``1705_1795/corrections/manual_outside_life_20261229.csv``. ``--dry-run`` only reports.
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
TAG, DATE = "outside_life_20261229", "2026-12-29"

GR, SG, PAT, NAN = "GR Holland term on the days", "SG term on the days", "his form in these years", "no name"
BLEYS = ("13567", "Bleyswijk, Ewout Evertsz. van", GR)
D: dict[str, tuple[str, str, str]] = {
    **{f"G007748|{f}|{y}": BLEYS for f, y in [("bleswyck", 1706), ("bleys-wijck", 1705), ("bleys-wyck", 1708),
                                              ("bleyswijck", 1705), ("bleyswijuk", 1705), ("bleyswyck", 1706),
                                              ("blijswijck", 1705), ("blyswyck", 1707), ("blyswyk", 1708),
                                              ("van bleyswijck", 1705), ("van blijswijck", 1705)]},
    "G007728|vanden berh|1720": ("14193", "Bergh, Johan van den", GR),
    "G007870|van eck|1765": ("18523", "Eck, Johan Theodorus van", SG),
    "G007877|van kyck|1733": ("13666", "Eijck, Cornelis van", SG),
    "G007886|essemus|1730": ("16932", "Essenius, Leonard", SG),
    "G007919|der goes|1793": ("20039", "Goes, Franc van der", GR),
    "G007935|massis|1766": ("republic_add_02", "Massis, Anthony Imans", PAT + " (admitted 1766)"),
    "G007969|van beecheron tot roderlo|1766": ("18507", "Heeckeren tot Ruurlo, Assuerus van", "lordship Roderlo; " + SG),
    "G007988|de harloghe|1750": ("17178", "Hertoghe, Daniël Onno de", SG),
    "G007998|van hogemlorp|1743": ("13963", "Hogendorp, Diederik Johan van", GR),
    "G008029|van id|1748": ("17174", "Iddekinge, Antonius Adriaan van", PAT),
    "G008226|van idd|1747": ("17174", "Iddekinge, Antonius Adriaan van", PAT),
    "G008054|de kem penaer|1760": ("21786", "Kempenaer, Daniël Livius de", SG),
    "G008054|de kimgenaar|1758": ("21786", "Kempenaer, Daniël Livius de", SG),
    "G008076|van leeuweu|1737": ("14343", "Leeuwen, Cornelis Hendrik van", GR),
    "G008076|van leuwen|1736": ("14343", "Leeuwen, Cornelis Hendrik van", GR),
    "G008137|nael|1763": ("18579", "Nagell, Jan Herman Sigismund van", PAT),
    "G008137|ragel|1772": ("18579", "Nagell, Jan Herman Sigismund van", SG),
    "G008149|oceryssel|1789": ("not_a_name", "no person: 'Overijssel'", NAN),
    "G008149|oteryssel|1789": ("not_a_name", "no person: 'Overijssel'", NAN),
    "G008159|stad en lande|1755": ("not_a_name", "no person: 'Stad en Lande'", NAN),
    "G008174|p resoluien gstéeen genonen|1705": ("not_a_name", "no person: resolution text", NAN),
    "G008563|drie|1716": ("not_a_name", "no person: 'drie'", NAN),
    "G008563|drie|1795": ("not_a_name", "no person: 'drie'", NAN),
    "G008177|vande poel|1728": ("20019", "Poll, Harman Henrik van de", GR),
    "G008189|deysen|1762": ("16309", "Queysen", PAT),
    "G008189|peysen|1762": ("16309", "Queysen", PAT),
    "G008197|& van rmdwyck|1793": ("20519", "Randwijck, George van", SG),
    "G008197|van ramlwyck|1771": ("20519", "Randwijck, George van", SG),
    "G008197|van runtwyck|1747": ("18505", "Randwijck, Steven van", SG),
    "G008244|vanderburgh|1709": ("14222", "Burch, Arent van der", GR),
    "G008286|slicber|1733": ("20239", "Slichers, Wichbolt Anthonisz.", SG),
    "G008286|slieber|1737": ("20239", "Slichers, Wichbolt Anthonisz.", SG),
    "G008286|slicber|1766": ("13372", "Slicher, Anthony", GR),
    "G008302|van sonsbeek|1769": ("16512", "Sonsbeeck, Rudolf van", "the only van Sonsbeeck alive and of age"),
    "G008422|van welde-ren|1710": ("republic_add_155", "Welderen, Johan van", PAT + " ('van welderen')"),
    "G008423|vanwelderen|1719": ("republic_add_155", "Welderen, Johan van", PAT + " ('van welderen')"),
    "G008466|van alterda van rensema|1793": ("20319", "Alberda, Onno Tamminga", PAT + " ('van alberda van rensema')"),
    "G008470|van bemhem|1750": ("17495", "Benthem, Christiaen Willem van", SG),
    "G008475|badker|1723": ("20023", "Backer, Willem Dircksz.", GR),
    "G008475|batker|1725": ("20023", "Backer, Willem Dircksz.", GR),
    "G008568|buert|1777": ("14015", "Baert, Jacob", SG),
    "G008572|repeluer|1745": ("13892", "Repelaer, Anthony Hugosz.", GR),
    "G008574|van heecke|1738": ("18507", "Heeckeren tot Ruurlo, Assuerus van", SG),
    "G008621|van pall and tot eerde|1757": ("16191", "Pallandt tot Oosterveen (Eerde), August Leopold van", PAT),
    "G008621|van pulland tot eerde|1753": ("16191", "Pallandt tot Oosterveen (Eerde), August Leopold van", PAT),
    "G008621|van pulland tot eerde|1757": ("16191", "Pallandt tot Oosterveen (Eerde), August Leopold van", PAT),
    "G008636|pick|1769": ("19725", "Pieck, Hendrik", SG),
    "G008636|piok|1769": ("19725", "Pieck, Hendrik", SG),
    "G008636|sick|1769": ("19725", "Pieck, Hendrik", SG),
    "G008641|lambreehtsen|1755": ("republic_add_044", "Lambrechtsen, Willem Barend van", PAT),
    "G008641|lambreghsen|1749": ("republic_add_044", "Lambrechtsen, Willem Barend van", PAT),
    "G008641|lanbrechtsen|1749": ("republic_add_044", "Lambrechtsen, Willem Barend van", PAT),
    "G008762|lambrechtsen|1747": ("republic_add_044", "Lambrechtsen, Willem Barend van", PAT + " (admitted 1747)"),
    "G008762|lambrechtsen|1755": ("republic_add_044", "Lambrechtsen, Willem Barend van", PAT),
    "G008762|lambrechtsen|1759": ("republic_add_044", "Lambrechtsen, Willem Barend van", PAT),
    "G008712|van harer|1713": ("21749", "Haren, Adam Ernst van", SG),
    "G008712|van harre|1713": ("21749", "Haren, Adam Ernst van", SG),
    "G008712|van heeren|1714": ("21749", "Haren, Adam Ernst van", SG),
    "G008712|van heeren|1718": ("18449", "Heteren, Leonard van", SG + " (van Haren d. 1717)"),
    "G008712|van eeteren|1716": ("18449", "Heteren, Leonard van", SG),
    "G008841|van brakel|1776": ("17446", "Brakell, Jacob Derk van", PAT + " ('van brakel' 1762-1790)"),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cpath = local_path("worksheet") / "corrections.json"
    corr = json.loads(cpath.read_text())
    R = pd.read_excel(SHEET, sheet_name="rows")
    missing = sorted(set(D) - set(R.key))
    assert not missing, f"decision keys not in the sheet: {missing}"
    B = pd.read_parquet(BAKE, columns=["src_row", "j", "m", "d", "delegate_id"])
    B["id"] = [corr.get(str(int(k)), {}).get("to_id", str(v)) for k, v in zip(B.src_row, B.delegate_id)]
    B["date"] = pd.to_datetime(dict(year=B.j, month=B.m, day=B.d)).dt.strftime("%Y-%m-%d")
    on_day = B.groupby("date").id.agg(set)
    log, blocked, kept = [], [], 0
    for x in R[R.key.isin(D)].itertuples():
        to_id, name, why = D[x.key]
        k = str(int(x.src_row))
        old = corr.get(k)
        if old and old.get("source") == "manual" and old.get("updated_at") != f"{DATE}T00:00:00":
            kept += 1
            continue
        if to_id != "not_a_name" and to_id in on_day.get(x.date, set()):
            blocked.append((x.key, x.date, to_id))
            continue
        corr[k] = {"to_id": to_id, "from_id": (old or {}).get("from_id", str(x.linked_id)), "name": name,
                   "updated_at": f"{DATE}T00:00:00", "source": "manual"}
        log.append({"src_row": k, "date": x.date, "written": x.written, "from_id": str(x.linked_id),
                    "to_id": to_id, "source": "manual", "note": f"outside life ({x.key}): {why}; user {DATE}"})
    lg = pd.DataFrame(log)
    print(f"rows: {len(lg)} in {lg.note.str.extract(r'\(([^)]*)\)')[0].nunique()} groups; manual kept: {kept}; "
          f"blocked (target already in the list that day): {blocked}")
    print(lg.to_id.value_counts().to_dict())
    if a.dry_run:
        return
    bak = cpath.with_name(f"corrections.json.bak-before-{TAG}")
    if not bak.exists():
        shutil.copy2(cpath, bak)
    cpath.write_text(json.dumps(corr, ensure_ascii=False, indent=2))
    out = ROOT / f"1705_1795/corrections/manual_{TAG}.csv"
    lg.to_csv(out, index=False)
    print(f"written {cpath} (backup {bak.name}); log {out}")


if __name__ == "__main__":
    main()
