#!/usr/bin/env python3
"""Build the 1610–1630 JSON release from rc4 (or a later version: ``--version v1.0-rc5 [--date YYYYMMDD]``), in the layout of the old release's 1610–1630 JSON.

The 1610–1630 JSON in ``final_release_20260701`` came from the broken rc1 run (names and life years of other
persons, e.g. G02000 "Wittensz" born 1728). This replaces it with rc4: the finished RAA review, the index
corrections and the merged split persons.

Inputs (read-only): rc4 ``delegates`` and ``attendance_long``; RAA (``abbrd.parquet``) for names and life years.

- One row per (G, date), as in rc4. ``presence_value`` 2 = president (``president`` 1).
- ``delegate_name``: RAA's full name when the delegate has an RAA person, else the name as written in the
  lists (``NAAM``).
- ``birth_year`` / ``death_year``: RAA's, "?" when unknown or without an RAA person.
- ``RAA_nr``: the RAA number (int), or the ``republic_add_`` id for delegates not in RAA; null without a person.

Writes ``release/release_<DATE>_1610_1630_rc4/``: attendance and delegates JSON, ``build_stats.json``,
``RELEASE_NOTES.md``. MANIFEST, ``release/current`` and the old release are not changed.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_paths import local_path  # noqa: E402
C = ROOT / "1610_1630/consolidated"
RAA = local_path("raa_abbrd")
DATE = "20261221"
VERSION = "v1.0-rc4"
OUT = ROOT / "release" / f"release_{DATE}_1610_1630_rc4"
BUILD_TEXT = {"v1.0-rc4": """Canonical since 2026-12-21 as the 1610–1630 part of `release/final_release_20261221` (copied there under the old
file names). It replaces the JSON of `final_release_20260701`, which came from the broken rc1 run (names and life years of other persons, e.g. G02000 "Wittensz", born 1728).

Built by `scripts/build_release_1610_1630_rc4.py` from rc4: the RAA numbers corrected by the RGP indexes
(vols. 1–7) and the finished RAA review, split persons merged (`CHANGELOG.md`, `docs/INDEX_1610_1630.md`).""",
              "v1.0-rc5": """For the next version; not yet canonical (rc4 is). Built by `scripts/build_release_1610_1630_rc4.py --version
v1.0-rc5` from rc5: rc4 with seven Frisian delegates moved from their low RAA number to the 20000+ number of the
same man (two numbers for one regent from the database conversion; the 20000+ record is the right one): Aylva,
Aitzema, Dekema, Obbes, Donia, Eysinga and Lycklama, 1,231 attendances (`scripts/build_rc5_1610_1630.py`,
`1610_1630/consolidated/raa_changes_1610_1630_v1.0-rc5.csv`, `raa_aliases/raa_doubles.csv`). Persons, attendances
and G numbers are unchanged.""",
              "v1.0-rc6": """The 1610–1630 part of release 1.1.0 (2026-12-29). Built by `scripts/build_release_1610_1630_rc4.py --version
v1.0-rc6` from rc6: rc5 with the Schagen delegates reconciled (`scripts/build_rc6_1610_1630.py`,
`1610_1630/consolidated/g_changes_1610_1630_v1.0-rc6.csv`). G02019 ("C.M. Schagen") held three men by the RGP
index: its 1610–1614 rows go to Johan van Beyeren van Schagen (new G02393, RAA 20892), its row of 1624-03-19 to
Cornelis Matthijsz. Schagen, burgemeester van Alkmaar (new G02394, RAA 14580), and its 1625 rows stay with Pieter
Jansz. van Schagen (RAA 14966), whose 1626–1628 rows under G02355 merge into G02019 (split at the edition seam).
G02355 is retired; 373 delegates, attendances unchanged in number."""}


def year_or_q(v):
    n = pd.to_numeric(v, errors="coerce")
    return int(n) if pd.notna(n) else "?"


NN = "N.N."   # RAA_nr of the delegate the edition names N.N. (user, 2026-12-24)
NN_NAME = "N.N. (placeholder: not identified; may be several men)"
PROV_SPELLING = {"Overijsel": "Overijssel"}   # one delegate in rc4 (2026-12-24)


def main() -> None:
    global DATE, VERSION, OUT
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", default=VERSION, choices=sorted(BUILD_TEXT))
    ap.add_argument("--date", default=None, help="release date YYYYMMDD (default 20261221 for rc4, else today)")
    args = ap.parse_args()
    VERSION = args.version
    DATE = args.date or ("20261221" if VERSION == "v1.0-rc4" else datetime.now().strftime("%Y%m%d"))
    short = VERSION.removeprefix("v1.0-")
    OUT = ROOT / "release" / f"release_{DATE}_1610_1630_{short}"
    if VERSION != "v1.0-rc4" and OUT.exists():
        raise SystemExit(f"{OUT} exists: not overwritten")
    dl = pd.read_parquet(C / f"delegates_1610_1630_{VERSION}.parquet")
    att = pd.read_parquet(C / f"attendance_long_1610_1630_{VERSION}.parquet")
    raa = pd.read_parquet(RAA)
    raa["id"] = raa.id_latest.astype(str)
    person = raa.groupby("id").agg(name=("fullname", "first"), b=("geboortejaar", "first"),
                                   d=("overlijdensjaar", "first"))

    rows = []
    for r in dl.itertuples():
        rid = "" if pd.isna(r.matched_id) else str(r.matched_id or "").removesuffix(".0")
        if not rid and isinstance(r.NAAM, str) and r.NAAM.strip().startswith("N.N."):
            rid = NN   # a delegate the editors of the edition did not identify: an answer, not a missing link
        has = rid in person.index
        p = person.loc[rid] if has else None
        rows.append({"id": r.unified_id,
                     "delegate_name": " ".join(str(p["name"] if has else r.NAAM).split()) if (has or isinstance(r.NAAM, str)) else r.NAAM,
                     "provincie": PROV_SPELLING.get(r.PROV, r.PROV),
                     "birth_year": year_or_q(p["b"]) if has else "?",
                     "death_year": year_or_q(p["d"]) if has else "?",
                     "RAA_nr": (int(rid) if rid.isdigit() else rid) if rid else None})
    for r in rows:   # one id for every N.N.: a placeholder, not one person (user, 2026-12-24)
        if r["RAA_nr"] == NN:
            r["delegate_name"] = NN_NAME
    by_g = {r["id"]: r for r in rows}
    present = set(att.unified_id)
    in_table = len(rows)
    rows = [r for r in rows if r["id"] in present]   # only delegates with attendance (user, 2026-12-23)

    a = att.sort_values(["date", "unified_id"])
    keys = ("delegate_name", "birth_year", "death_year", "provincie")
    out = [{"id": g} | {k: by_g[g][k] for k in keys}
           | {"date": d, "delegate": 1, "president": int(pres), "RAA_nr": by_g[g]["RAA_nr"]}
           for g, d, pres in zip(a.unified_id, a.date, a.is_president)]

    j = pd.to_datetime(a.date).dt.year.to_numpy()
    b = pd.to_numeric(a.unified_id.map(lambda g: by_g[g]["birth_year"]), errors="coerce").to_numpy()
    dd = pd.to_numeric(a.unified_id.map(lambda g: by_g[g]["death_year"]), errors="coerce").to_numpy()
    imp = ((j - b) < 18) | (j > dd)
    pres_per_day = a.groupby("date").is_president.sum()
    stats = {
        "source": f"{short} (1610_1630/consolidated/*_1610_1630_{VERSION}.*)",
        "delegates": len(rows),
        "delegates_dropped_without_attendance": in_table - len(rows),
        "delegates_without_raa_person": sum(r["RAA_nr"] is None for r in rows),
        "delegates_nn": sum(r["RAA_nr"] == NN for r in rows),
        "rows_nn": int(sum(by_g[g]["RAA_nr"] == NN for g in a.unified_id)),
        "nn_id": next((r["id"] for r in rows if r["RAA_nr"] == NN), None),
        "nn_provinces": ", ".join(sorted({by_g[g]["provincie"] for g in a.unified_id if by_g[g]["RAA_nr"] == NN})),
        "nn_first": a.loc[a.unified_id.map(lambda g: by_g[g]["RAA_nr"] == NN), "date"].min(),
        "nn_last": a.loc[a.unified_id.map(lambda g: by_g[g]["RAA_nr"] == NN), "date"].max(),
        "delegates_with_republic_add_id": sum(str(r["RAA_nr"]).startswith("republic_add_") for r in rows),
        "attendance_rows": len(out),
        "rows_without_raa_person": int(sum(by_g[g]["RAA_nr"] is None for g in a.unified_id)),
        "sitting_days": int(a.date.nunique()),
        "first_date": a.date.min(), "last_date": a.date.max(),
        "president_rows": int(a.is_president.sum()),
        "days_without_president": int((pres_per_day == 0).sum()),
        "days_with_two_presidents": int((pres_per_day > 1).sum()),
        "dates_with_two_presidents": sorted(pres_per_day[pres_per_day > 1].index),
        "delegates_birth_year_known": sum(isinstance(r["birth_year"], int) for r in rows),
        "delegates_death_year_known": sum(isinstance(r["death_year"], int) for r in rows),
        "median_delegates_per_day": float(a.groupby("date").size().median()),
        "rows_under_18_or_dead": int(imp.sum()),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    who = a.loc[imp].groupby("unified_id").date.agg(["min", "max", "size"])
    impossible_who = "".join(
        f"; {g} {by_g[g]['delegate_name']} (RAA {by_g[g]['RAA_nr']}), {n} rows {lo} – {hi}"
        for g, (lo, hi, n) in who.iterrows())
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(OUT / f"attendance_1610_1630_{DATE}.json", "w"), ensure_ascii=False, allow_nan=False)
    json.dump(rows, open(OUT / f"delegates_1610_1630_{DATE}.json", "w"),
              ensure_ascii=False, allow_nan=False)
    json.dump(stats, open(OUT / "build_stats.json", "w"), ensure_ascii=False, indent=1)
    two = ", ".join(stats["dates_with_two_presidents"])
    (OUT / "RELEASE_NOTES.md").write_text(f"""# release_{DATE}_1610_1630_{short} (1610–1630)

## About this release

**What it is.** Who attended the daily sittings of the States General of the Dutch Republic from
{stats['first_date']} to {stats['last_date']}, and who presided: one record per delegate per sitting day.
{stats['sitting_days']:,} sitting days, {stats['attendance_rows']:,} attendances, {stats['delegates']} delegates; a median of
{stats['median_delegates_per_day']:.0f} delegates per day.

**Source.** The attendance lists at the head of each day's resolutions. For 1610–1625 they were transcribed
name by name from the digitised volumes of the printed edition: N. Japikse et al., *Resolutiën der
Staten-Generaal 1576–1625* (Den Haag: Nijhoff, 1915–1994; Rijks Geschiedkundige Publicatiën), digitised at https://resources.huygens.knaw.nl/retroboeken/statengeneraal. For 1626–1630 they come from the XML files of the
separate online edition of the resolutions for those years. Each name keeps the province under which it is
listed. Only the ordinary delegates are named in the lists: extraordinary delegates whose names the lists
do not give, the stadholder and the griffier are not included.

**Who is who.** Each written name was linked to a person in the Repertorium van ambtsdragers en ambtenaren
(RAA), checked against the general index of the RGP edition (volumes 1–7, 1610–1625, with the months in which
each delegate attended) and reviewed by hand. {stats['delegates_with_republic_add_id']} delegates who are not in the RAA have a
project identifier (`republic_add_…`); {stats['delegates_without_raa_person']} written names are not yet linked to a person
(`RAA_nr` null; {stats['rows_without_raa_person']} attendances). Delegates the edition names "N.N." are kept under
one placeholder (see the note below).

**Note: N.N. is a placeholder, not a person.** Where the edition names a delegate "N.N.", its editors did not
identify him. All such attendances ({stats['rows_nn']}, for {stats['nn_provinces']}, {stats['nn_first']} – {stats['nn_last']}) share one identifier,
`{stats['nn_id']}`, with `RAA_nr` "N.N." and the name "{NN_NAME}". They may belong to
several men. The placeholder keeps each day's attendance complete; to count persons, leave out `RAA_nr` "N.N.".
The {stats['delegates']} delegates in the delegates file therefore include this placeholder.

**Files.**
- `attendance_1610_1630_{DATE}.json`: one record per delegate per sitting day: `id` (persistent delegate
  identifier), `delegate_name`, `birth_year`, `death_year`, `provincie`, `date` (`YYYY-MM-DD`), `delegate` (1),
  `president` (1 if he presided that day, else 0), `RAA_nr` (RAA person number, `republic_add_…`, "N.N.",
  or null).
- `delegates_1610_1630_{DATE}.json`: each delegate once with the same personal details; only delegates who
  attended.
- `build_stats.json`: the counts below, as computed by the build.

**Names and life years.** `delegate_name` is the RAA's full name where the delegate is linked to an RAA person,
otherwise the name as written in the lists. Life years come from the RAA ("?" when unknown): birth year known for
{stats['delegates_birth_year_known']} and death year for {stats['delegates_death_year_known']} of the {stats['delegates']} delegates. No attendance falls before age 18 or after death.

**Presidents.** As a rule one delegate presides each day. {stats['days_without_president']} sitting days have no president
in the data; {stats['days_with_two_presidents']} days have two ({two}).

**Choices and known limits.**
- An afternoon sitting (post prandium) is folded into its day: one record per delegate per day.
- For about twenty identifiers the RGP index gives different first names in different years; these may still
  combine two men of one family (for instance Brederode, Teylingen, Aylva) and are not yet resolved.
- The attendance for 1705–1795 is published as a separate set; the two periods come from different sources and
  were processed separately.

**Acknowledgements.** The attendance lists for 1610–1625 were transcribed by Art-Jan de Kwant as a research assistant
at the Huygens Institute (2018), supervised by Ida Nijenhuis and Rik Hoekstra. We thank the research assistants who worked on the indexes of the edition.
The attendance lists for 1626–1630 come from the online edition *Besluiten Staten-Generaal 1626–1630* (Huygens
ING, 2007, https://resources.huygens.knaw.nl/BesluitenStaten-generaal1626-1651). As its colophon records, the research
and editing of the resolution registers were the final responsibility of I.J.A. Nijenhuis, with P.L.R. De Cauwer,
W. Gijsbers, M. Hell, C.O. van der Meij and J.E. Schooneveld as researchers and A.J. Buijs and H.J.M. van Dapperen
as research assistants; the input application was built by Infrae Rotterdam to a design by F.G. Hoekstra, and the
web application by J.-W. Kolman (Infrae/ING). The programme was funded by NWO ("Oorlog en samenleving in de
Gouden Eeuw").

**AI assistance.** Code, documentation and parts of the review were developed with the help of AI assistants
(large language models, among them Claude by Anthropic). All editorial decisions were made and checked by the
editor.

## Build

{BUILD_TEXT[VERSION]}

Layout as the old 1610–1630 JSON: attendance rows `id, delegate_name, birth_year, death_year, provincie, date,
delegate, president, RAA_nr`; delegates `id, delegate_name, provincie, birth_year, death_year, RAA_nr`.
- `delegate_name`: RAA's full name where the delegate has an RAA person, else the name as written in the lists.
- Life years from RAA; "?" when unknown. `RAA_nr` is an int (the old file had floats), a `republic_add_` id for
  {stats['delegates_with_republic_add_id']} delegates not in RAA, null for {stats['delegates_without_raa_person']} delegates without a person yet.
- `date` is an ISO date string, as before.

Figures: {stats['delegates']} delegates (only those with attendance; {stats['delegates_dropped_without_attendance']} without left out),
{stats['attendance_rows']:,} attendance rows on {stats['sitting_days']:,} sitting days
({stats['first_date']} – {stats['last_date']}); {stats['president_rows']:,} president rows.

Known:
- {stats['rows_without_raa_person']} rows have no RAA person (candidates for `republic_add_` ids).
- {stats['days_without_president']} sitting days without a president, {stats['days_with_two_presidents']} with two.
- {stats['rows_under_18_or_dead']} rows fall before age 18 or after death by RAA's life years{impossible_who}.
""")
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
