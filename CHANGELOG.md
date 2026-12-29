# Changelog

All notable changes to the consolidated data files are recorded here.
Versioning follows `v<major>.<minor>-rc<n>` (release candidates) or
`v<major>.<minor>-qa<n>` (quality-assurance snapshots).

---

## 1.2.0 — 2026-12-29 (not yet published)

Presidents from the text: `scripts/v14_presidents_1705_1795.py` reads the name after PRAESIDE in the presence
block of each sitting from the REPUBLIC segmentation v14 (local path `v14_1705_1795`); step 3e of
`build_release_1705_1795_rc6.py` links it to the man whose ordinary rows of the period carry that name, with
steps 3b–3d as fallback and a guard against a man of another province in the week's chair. Tests in
`tests/test_release_presidents_1705_1795.py`.

---

## 1.1.0 — 2026-12-29

**Zenodo:** DOI [10.5281/zenodo.25761002](https://doi.org/10.5281/zenodo.25761002) (new version of the 1.0 record, 10.5281/zenodo.25599630). Code at tag `v1.1.0` (8dc3c4a).

**Folder:** `release/v1.1.0/`. **Canonical** since 2026-12-29 (MANIFEST `canonical_final_release`, `canonical_version`, section `["v1.1.0"]`; `release/current`; user). 1630–1704 is not part of it: `[1630_1704]` keeps pointing at `final_release_20261229b`. Other projects name `final_release_20260701` paths in their own manifests and are not switched. First release under the version scheme:
one MAJOR.MINOR.PATCH for the dataset, the step set by what happens to identifiers (user 2026-12-29; release
1.0 = 1.0.0). Parts: `1610_1630/` from `release_20261229_1610_1630_rc6`, `1705_1795/` from the full build of
2026-12-29 (`release/release_20261229_1705_1795/`; bake and independent rebuild agree on all 427,860 rows).
1705–1795: 1,071 delegates, 425,021 rows, 34 new G numbers, 88 retired (`retired_g_numbers.json`, now also with
successors for merged ids, reason `merged_id`); per-row correction logs in `corrections_1705_1795_v1.1.0.zip`.
Rebuilt the same day before publication: all 483 rows the editor had left "unsure" decided
(`scripts/unsure_groups_1705_1795.py`, `scripts/apply_unsure_groups_20261229.py`); clashing added ids separated
(Brakel rows: `scripts/brakel_rows_sheet_20261229.py`; Verelst father and son on their own numbers, `scripts/verelst_rows_sheet_20261229.py`); the release builder reads name fixes per id
(`1705_1795/corrections/person_names.json`) and drops the no-person marks -20 and `not_a_name`; the rebuild
follows the app in dropping rows an active correction marks as placeholder. Rows outside the delegate's life
decided (`scripts/outside_life_groups_1705_1795.py`, `scripts/apply_outside_life_20261229.py`,
`scripts/apply_outside_life_doubtful_20261229.py`; 48 left, 0.01 %). New president rule, step 3b of
`build_release_1705_1795_rc6.py` (`president_to_ordinary`, tests `tests/test_release_presidents_1705_1795.py`):
a president must be an ordinary delegate of the same period (365 days, alive) and of the province whose week it
is; else the man of his family chosen by the written form; the list of changes goes to
`president_remap_<DATE>.csv` (`--report-dir`). 2,816 president days change man, 740 lose the mark; one president a week unless the forms clearly differ (step 3c, 204 days); a day whose list opens with the week's man gets him as president (step 3d, 98 days).
Details in `release/v1.1.0/RELEASE_NOTES.md`.

---

## final_release_20261229b — 2026-12-29

**Canonical on 2026-12-29** until 1.1.0 (MANIFEST `canonical_final_release`, `release/current`; user 2026-12-29). `final_release_20261229`
with the 1610–1630 JSON replaced by `release/release_20261229_1610_1630_rc6/` (Schagen reconciled: new G02393 and
G02394, G02355 merged into G02019; 369 delegates, 89,935 rows). All other files unchanged. MANIFEST `[1610_1630]`
points at the v1.0-rc6 parquet files. `final_release_20261229` stays as it was.

---

## final_release_20261229 — 2026-12-29

**Canonical earlier on 2026-12-29** (then replaced by `final_release_20261229b`; user 2026-12-29). `final_release_20261221`
with the 1610–1630 JSON replaced by `release/release_20261229_1610_1630_rc5/` (same file names and layout; seven
Frisian delegates on their 20000+ RAA number, 1,231 attendances; 368 delegates, 89,935 rows). All other files
unchanged. MANIFEST `[1610_1630]` points at the v1.0-rc5 parquet files. `final_release_20261221` stays as it was.

---

## final_release_20261221 — 2026-12-21

**Canonical 2026-12-21 – 2026-12-29** (then replaced by `final_release_20261229`). `final_release_20260701` with the
1610–1630 JSON replaced by `release/release_20261221_1610_1630_rc4/` (same file names and layout; 372 delegates,
89,935 rows, names and life years from RAA, `RAA_nr` int / `republic_add_` / null). All other files unchanged.
`final_release_20260701` stays as it was. Consumers that name `final_release_20260701` paths in their own
manifests keep reading the old files until they switch.

---

## 1705_1795

### release_20261221_rc6 — 2026-12-21

**Folder:** `release/release_20261221_rc6/` (not canonical yet; MANIFEST unchanged).

Built from rc6 instead of rc7 (rc7 re-assigned 35,670 rows to wrong persons, `docs/CHECK_1705_1795.md`) with
`scripts/build_release_1705_1795_rc6.py`: 76 new G numbers for rc6 persons rc7 had replaced (rebuilt the same day:
2,965 rc6 rows had a correction record's text as person id, a delegate-qa bake fault; its to_id is used now); one row per
(G, date); the president and identity patches replayed; person fields from the delegate table.
Compared with final_release_20260701 in `docs/COMPARE_RELEASE_1705_1795.md`: the old release swaps day and
month on ~2,300 days (38,744 rows) and its rows carry other life years than the table (69,566 rows).

### v1.0-rc3 — 2026-06-08

**Files:**
- `1705_1795/consolidated/delegates_with_patterns_1705_1795_v1.0_rc3.parquet`
- `1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc3.parquet`

**Source:** rc2 delegates + enriched attendance_long produced by the `streamlit_worksheet` pipeline.

#### What changed

| Artifact | rc2 | rc3 |
|---|---|---|
| delegates rows | 1,027 | 1,027 |
| delegates cols | 16 | 17 (+`lowerpattern`) |
| attendance_long rows | — | 420,349 |
| attendance_long cols | — | 8 |

- Added `lowerpattern` column to both delegates and attendance_long: lowercased form of `pattern`, used for case-insensitive matching in the NER pipeline.
- `delegates` filename now carries `_with_patterns_` to reflect enriched content.
- No row-level changes vs rc2; `cons_id_str` identity is stable.

---

### v1.0-rc2 — 2026-05-26

**File:** `1705_1795/consolidated/delegates_1705_1795_v1.0-rc2.parquet`
**Source:** `streamlit_worksheet/uq_delegates_baked_20260428.parquet`
**Generated by:** `streamlit_worksheet/export_reference.py` (updated 2026-05-26)

#### What changed

| Metric | rc1 | rc2 |
|---|---|---|
| Rows | 1030 | 1027 |
| `pattern` blanks | 37 | 0 |
| Delegates sharing a pattern string | 172 | 417 |

**`pattern` column rebuilt from canonical name fields.**
In rc1 the `pattern` column was taken directly from the baked occurrences
parquet, where it was populated by aggregating every distinct pattern string
that appeared on the occurrence rows of a given delegate *after corrections
were applied*.  The correction pipeline (`approved_corrections.json` +
`staged_corrections.json`, ~79 400 combined entries) reassigns `delegate_id`
on occurrence rows but does not update the per-row `pattern` string.
As a result, when occurrence rows were moved from delegate A to delegate B,
delegate B accumulated delegate A's pattern strings — producing cross-delegate
contamination.

In rc2 the `pattern` column is built deterministically from two canonical
name fields already present in the persons table:

```
pattern = geslachtsnaam.lower()
          [ + ";" + tussenvoegsel + " " + geslachtsnaam (lower) ]
```

This is a strict subset of the historical variants (it contains only the
forms that can be reconstructed from the structured name fields), but it is
always correct and reproducible.

#### Three delegates dropped

The following three delegates had neither `geslachtsnaam` nor `tussenvoegsel`
and therefore produced an empty pattern.  They cannot be used for name
matching and were removed:

| cons_id_str | fullname | reason |
|---|---|---|
| `None` | (empty) | Null cons_id_str — phantom row |
| `18451` | (empty) | No name data in source parquet |
| `republic_add_08` | (empty) | Manually added delegate, name data never filled in |

These rows remain in rc1 for reference.

#### Shared-pattern increase (417 vs 172)

rc2 has *more* delegates sharing the same pattern string than rc1 (417 vs
172).  This is expected and not a regression:

- In rc1 the contaminated strings were long compound strings unique to each
  delegate, so they appeared less often as duplicates.  The 172 duplicates in
  rc1 included the contamination bugs (e.g. Huyssen carrying Slingelandt's
  pattern).
- In rc2 every delegate's pattern is derived only from their surname (and
  optional preposition), so large noble families (Alberda ×10, Heeckeren ×8,
  van Haren ×7, …) share the same pattern string.  These are **legitimate**
  duplicates, not data errors — the NER matcher's temporal gate (year_tolerance
  window on minjaar/maxjaar) is the correct mechanism to disambiguate them.

#### Known residual ambiguity

Of the 417 rc2 delegates sharing a pattern, **98 pairs** also have overlapping
`minjaar`/`maxjaar` year ranges.  For these pairs the matcher will return
both as top-k candidates with equal scores; downstream resolution requires
additional context (document year precision, province, co-occurrence).

These are listed per shared pattern in the table below.  Use this as a
remediation checklist: if additional name-variant data becomes available for
a family member (e.g. from heerlijkheid or voornaam initials), the pattern
for that delegate can be extended in rc3.

#### How to reproduce rc2

```bash
cd <worksheet>
# Ensure uq_delegates_baked_20260428.parquet (or later) is present
uv run python export_reference.py ../republic_delegates_data/1705_1795/consolidated/
# This writes delegates_reference.parquet — rename / copy to rc2 manually
```

`export_reference.py` now calls `_build_pattern()` (defined in the same file)
instead of passing through the `pattern` column from the source parquet.
To regenerate rc3 from a later UQ snapshot, increment the filename and run
the same command.

---

### v1.0-rc1 — 2026-04-28

**File:** `1705_1795/consolidated/delegates_1705_1795_v1.0-rc1.parquet`
**Source:** `streamlit_worksheet/uq_delegates_baked_20260428.parquet`

Initial release candidate.  The `pattern` column contains occurrence-aggregated
name variant strings (all distinct `pattern` values observed on occurrence rows
per delegate after all corrections were applied).  Contains 37 delegates with
blank patterns and cross-delegate contamination in a subset of cases (see rc2
notes above for details).

---

## 1610_1630

### release_20261229_1610_1630_rc6 — 2026-12-29

**Folder:** `release/release_20261229_1610_1630_rc6/` (canonical since 2026-12-29 as the 1610–1630 part of `final_release_20261229b`).
From `v1.0-rc6` (`scripts/build_rc6_1610_1630.py`; user 2026-12-29 "reconcile schagen"): G02019 ("C.M. Schagen",
RAA 14966) held three men by the RGP index. 1610-03-17..1614-02-01 (8 rows, once president): Johan van Beyeren
van Schagen, new G02393 (RAA 20892; index vol. 1–2). 1624-03-19 (1 row): Cornelis Matthijsz. Schagen, burgemeester
van Alkmaar, new G02394 (RAA 14580; index vol. 6). 1625-05..12 (138 rows): Pieter Jansz. van Schagen (RAA 14966; SG
term from 1625-05-01), the same man as G02355 (1626–1628, 427 rows), which merges into G02019 (lower G kept, as in
rc4; G02019 keeps the man it had in release 1.0). G02355 retired. 369 delegates in the JSON (373 in the parquet),
89,935 rows; only these four ids change (`1610_1630/consolidated/g_changes_1610_1630_v1.0-rc6.csv`). Left:
G02354 Cornelis Mathijsz. (1627, RAA 14518 of Medemblik) — whether he is the Alkmaar man is not settled.

### release_20261229_1610_1630_rc5 — 2026-12-29

**Folder:** `release/release_20261229_1610_1630_rc5/` (canonical on 2026-12-29 as the 1610–1630 part of `final_release_20261229`, then replaced by rc6).
From `v1.0-rc5` (`scripts/build_rc5_1610_1630.py`): rc4 with seven Frisian delegates moved from their low RAA
number to the 20000+ number of the same man (two numbers for one regent from the database conversion; the
20000+ record is the right one; user 2026-12-27 and 2026-12-29): Aylva 12439 → 21121, Aitzema 13015 → 21698,
Dekema 13032 → 21716, Obbes 13123 → 21807, Donia 12904 → 21586 (pairs in abbrd), Eysinga 12524 → 21206 and
Lycklama 12502 → 21184 (`raa_aliases/raa_doubles.csv`); 1,231 attendances. Only `RAA_nr` changes: 368
delegates, 89,935 rows, names, life years and G numbers as in rc4. Built by
`scripts/build_release_1610_1630_rc4.py --version v1.0-rc5`, which rebuilds rc4 byte for byte.

### release_20261221_1610_1630_rc4 — 2026-12-21

**Folder:** `release/release_20261221_1610_1630_rc4/` (canonical 2026-12-21 – 2026-12-29 as the 1610–1630 part of
`final_release_20261221`). JSON from rc4 in the old 1610–1630 layout, built by
`scripts/build_release_1610_1630_rc4.py`; replaces the JSON from the broken rc1 run. Names and life years from
RAA, `RAA_nr` as int or `republic_add_` id. 372 delegates, 89,935 rows on 5,830 days; 821 rows without a person. No rows under 18 or after death.

### v1.0-rc4 — 2026-12-21

**Current** (MANIFEST points here since 2026-12-21). Rebuilt the same day with the finished RAA review
(`review/raa_review_1610_1630.xlsx`, commit 94002c6): rc3 now changes 107 delegates (22,998 rows), 59 by index,
47 by review verdict (18 "no RAA person": 821 rows without an RAA person, candidates for `republic_add_` ids) and 1
by decision (`1610_1630/corrections/raa_decisions.csv`: G02256 "A. Clant" 21973 Johannes van Clant → 17507 Allard
Clant, by the RGP index; G02293 is Oosbrant Clant, who sat beside him in June 1617). rc4 merges 21 split ids; 372
delegates, 3,356 rows re-keyed. No impossible RAA persons left. The figures below are from the first build.

**Files:** `1610_1630/consolidated/*_1610_1630_v1.0-rc4.*`, `g_merges_1610_1630_v1.0-rc4.csv`.

rc3 with 17 persons that were split over two G ids merged (the lower G kept): 15 split at 1626 and two inside
1610–1625 (Aerssen/Sommelsdijck, Sickinga/Sickinge); found as one RAA number on two ids in rc3; no pair shares an
attendance day. 376 delegates; 3,238 attendance rows re-keyed. Left out: C.M. Schagen (G02019) / Pieter Jansz.
Schagen (G02355), G02019 may hold two men. Also fixed: the wide table's `matched_id` now follows the delegate
table (rc3 kept rc2's). Script: `scripts/build_rc4_1610_1630.py`.

### v1.0-rc3 — 2026-12-21

**Files:** `1610_1630/consolidated/*_1610_1630_v1.0-rc3.*`, `raa_changes_1610_1630_v1.0-rc3.csv`;
`1610_1630/index/rgp_index_delegates_vol1_7*.csv`.

rc2 with corrected RAA numbers (`matched_id`) for 74 delegates (19,418 attendance rows): 65 from the delegate
entries of the RGP vol. 1–7 indexes (`rsg_share/registers`, vols. 1–6; vol. 7 apparaat), 9 from the review
verdicts saved so far. Persons, G numbers and attendance rows unchanged. Impossible RAA persons 76 → 32
(attendance rows 15,317 → 2,476). Details: `docs/INDEX_1610_1630.md`.

### v1.0-rc2 — 2026-12-21

**Files:** `1610_1630/consolidated/{delegates,attendance_long,attendance_wide,delegate_id_lookups}_1610_1630_v1.0-rc2.*`
(the anomaly report stays rc1). Built by `scripts/build_rc2_1610_1630.py`; checked by
`scripts/check_join_1610_1630.py` → `docs/CHECK_JOIN_1610_1630.md`.

**What was wrong in rc1.** rc1 was packaged from two notebook runs: the delegate table from
`06_consolidation_1610_1630.ipynb`, the attendance and id lookups from an earlier run of
`06_consolidate_obsolete.ipynb`, which numbered the G ids differently. Joined on `unified_id`, 3 of 386
delegate rows met attendance that names them (G02000 is J.W. Goes in the table, Witsen in the attendance).
The earlier run also put the same 31 days of 1610 under 37 ids, split persons at 1626, and has about 1,000
fewer presences a year in 1611–1625.

**What rc2 is.** All files from the one run of `06_consolidation_1610_1630.ipynb` (cell 90), in
notebook-archive `notebooks/republic/from_republic_clean/1626_1630/data/consolidated/` (not under git; sha256):
- `deputies_unified_registry_1610_1630_v1.0_rc1.csv` e96fd7ff4d24f4e7965d1dfa4b9953005a2e193546435b29d9ad8f4552109c8c
- `attendance_long_1610_1630_unified_v1.0_rc1.csv` 08e504a510a1410dba5702a2324386748ec18d93b3934743f3c50807f2770e3d
- `attendance_wide_1610_1630_unified_v1.0_rc1.csv` 73d1b02dc2fb009788175bc3aa9cc77cbc913aed452717afd880b6e0b6445f4c

In rc1's layout; attendance_long also carries `matched_id` and `Id_persoon` per row. One repair: the 82 rows of
"N.N., ?" (Holland) had no id and get the id of the single N.N. Holland delegate row (G02376).
Result: 385 of 389 delegate rows with attendance meet attendance that names them; no attendance id without a
delegate row; no 1610 block; 89,935 presence rows (rc1: 76,637).

**Not changed (open).**
- RAA numbers: 76 of 341 point at a person who cannot be the delegate (a namesake from another century, e.g.
  13369 Philip Jacob van der Goes 1752–1831 for J.W. Goes, present 1614–1616). Cause: the RAA matching in
  `03_matching_id_resolution_updated.ipynb` has no time check. Review sheet: `scripts/raa_review_1610_1630.py`
  → `review/raa_review_1610_1630.xlsx` (candidates fit in time; vol. 7 index as identity evidence).
- Post prandium sittings are folded into their day.
- The release JSON (`release/final_release_20260701`) carries the old run; a new release follows the RAA review.

### v1.0-rc1 — 2026-04-04

Initial release candidate.  No pattern issues known for this period.

---

## 1630_1704

Not yet started.
