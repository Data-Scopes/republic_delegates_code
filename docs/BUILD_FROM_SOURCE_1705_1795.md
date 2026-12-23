# 1705–1795: from source to release, checked

Status 2026-12-22. This describes how the 1705–1795 attendance release is built from the Delegate QA
source and corrections, what was wrong in the path that produced rc6, and how each step is checked.

## The path

| step | what | code |
|---|---|---|
| source | occurrences `delegates_18ee_w_correcties_20260123_marked.parquet` (430,026 rows) | `streamlit_worksheet` |
| load | ids as strings; `republic_add_*` (non-RAA delegates) kept | `utils.normalise_delegate_ids` |
| remap | `remappings.json` (13050 → 21734) | `utils.build_merged` |
| filter | drop -1 / -20 placeholders (2,161) and null ids (5); rows keep their source-row label | `utils.build_merged` |
| corrections | staged < approved < active (`corrections.json`); later wins; keys are source rows | `utils.bake_occurrences` |
| bake | the app's code without the UI | `streamlit_worksheet/bake_headless.py` |
| rebuild | the same steps written independently, with a per-row trace | `scripts/rebuild_bake_1705_1795.py` |
| compare | bake and rebuild must agree on every source row | `scripts/build_1705_1795_from_source.py` |
| release | G numbers, one row per person-day, presidents, person fields → JSON as earlier releases | `scripts/build_release_1705_1795_rc6.py` |

One command runs everything and records checksums of inputs, code and outputs
(`build_provenance.json` in the release folder):

    uv run scripts/build_1705_1795_from_source.py --ws ~/develop/streamlit_worksheet --date YYYYMMDD

## What was wrong in the path to rc6

Found by reproducing rc6's bake (`rebuild_bake_1705_1795.py --mode reproduce`: PASS, the reproduction
matches the bake on every row except the 305 below).

1. **7,113 rows lost at load.** The loader ran `pd.to_numeric(delegate_id, errors="coerce")`, a leftover
   from before ids became strings. Every `republic_add_*` id became null and the row was dropped
   (republic_add_155 2,944 rows, republic_add_167 2,904, …). Present since the app's first commit.
2. **Keys in two numberings.** Corrections were keyed by the row's position after the drops (app row);
   the suggestion tab and `_bulk_reassign_heinsius.py` used the source row. The same file mixed both.
3. **Heinsius bulk reassignment on the wrong rows.** Its 1,228 keys were source rows, read as app rows:
   van de Lier 525, Vermeulen 231, Steenis 171, Onderwater 121, Boesses 98, … became Heinsius (14024). The
   real Heinsius rows were not touched by it; the reviewers had already set them (1,224 to 14024, 4 to 16887).
4. **Active corrections overwrite approved ones.** `corrections.json` is applied last; 527 approved
   corrections are overwritten by it (515 Rouse 16307 → Slichers 20239; 12 18507 → 16892).
5. **Splits never applied.** `staged_splits.json` (423 entries) is never read by the bake.
6. **305 rows changed without a record.** The bake has ids for rows of 12399, 17446, 17494, … that no
   correction file holds; probably session state that was never saved.
7. **Cluster bulk scope.** `_apply_cluster_corrections.py` matched the person's whole form list
   (`pattern`) instead of the row's own form (`lowerpattern`): 5,578 of 6,724 `cluster_bulk` rows do not
   carry the offending form. (Tool fixed; the existing entries are not yet reviewed, see below.)
8. **A fresh app start would misapply corrections.** The load pass applied `corrections.json` in the
   source numbering while its keys were app rows (2,750 rows would have moved). The bake of
   2026-12-21 escaped this only because the session had started before those corrections existed.

## Fixes

- Loader keeps string ids (1).
- One numbering: correction keys are source rows. `migrate_correction_keys_1705_1795.py` rewrote the four
  files once, with backups (`*.bak_app_row_<date>.json`) and `correction_keys.json` recording it. The
  Heinsius keys stay source rows; where a Heinsius entry and a reviewer's entry fall on one row, the
  reviewer's stays (1,228, all dropped Heinsius entries are listed in the marker) (2, 3, 8).
- The app refuses to start without `correction_keys.json` saying `source_row`; the headless bake refuses
  when the active corrections' recorded `from_id`s do not fit their rows (keys and numbering disagree).
- The bake carries `src_row`; `_apply_cluster_corrections.py` keys by it and matches `lowerpattern` (7).

## Checks (how it is proven)

| check | result |
|---|---|
| rebuild reproduces rc6's bake (old loader, old key reading) | PASS: equal except the 305 unrecorded rows; rc6 = bake |
| migration: old keys and new keys give the same trace | equal digests, reproduce and fixed mode |
| fixed app bake = independent rebuild | 427,860 rows, 0 differ |
| determinism | two runs (different hash seeds) give byte-equal bakes and release JSON |
| guard | unmigrated files beside a marker: the bake refuses (3,188 mismatched from_ids) |
| release builder unchanged | from rc6 it reproduces `release_20261221_rc6` byte for byte |
| unit tests | `tests/test_rebuild_bake_1705_1795.py`, `tests/test_migrate_correction_keys_1705_1795.py` (46); `streamlit_worksheet/tests/test_source_row_keys.py` (20) |

Tests: `uv run --with pytest --with pandas --with pyarrow --with tabulate pytest tests/` here, and
`uv run --with pytest pytest tests/test_source_row_keys.py` in `streamlit_worksheet`.

## Open (decisions for the user)

- Layer order: should approved corrections win over `corrections.json` (4)? `--approved-wins` in the rebuild.
- The 305 unrecorded rows: back to the source id (current default) or keep rc6's id (`--carry-unrecorded`)?
- Splits (5): apply? The app has no step for the added right-hand rows yet.
- The 5,578 out-of-scope `cluster_bulk` entries (7): review and withdraw.
- `~/gedelegeerden/` holds older material: may explain the source file's history (datasheet).

## rc7 (release_20260615, `attendance_1705_1795_v1.0-extended_rc7.parquet`)

Checked 2026-12-22 against the source occurrences by KEY: rc7's `cons_id_str` equals the **uncorrected
source id** on 100% of its 420,747 rows (class 100%, lowerpattern 99.96% equal). So rc7 was built from the
source, not from the Delegate QA bake: every QA correction is missing (89,156 rows differ from rc6 as it
was before the 2026-12-21 ingest). That explains `CHECK_1705_1795.md`'s findings (namesakes from another
generation, 21% alive). rc7's only addition is a G number per id (one to one), i.e.
`g_number_assignment.json`. The later improvements of `final_release_20260701` (president realignment,
identity patch) are applied by `build_release_1705_1795_rc6.py`, so the release built from source keeps them.

## Later on 2026-12-22

- **rc6's unrecorded ids kept** (user's decision): the 305 rows are approved corrections with source
  `rc6_bake_unrecorded` (`scripts/record_unrecorded_rc6_1705_1795.py`), so app bake and rebuild carry them.
- **Person columns of the bake** (9): `build_merged` joined the persons for the id a row had then (as `*_p`);
  the bake renamed those back after the corrections, so names and life years belonged to the person before
  the correction (16307 rows named "Slicher, Wigbold", born 1714). rc6's bake has the same fault; the JSON
  release takes person fields per G from the delegate table, except new G persons. Now `bake_occurrences`
  joins the persons (`build_persons`) once more by the final id and recomputes `age_at_event` and
  `pattern_is_valid`. Checked: ids unchanged, one name and one birth year per id (before: 258 and 180 ids
  with several). Names differ from uq only where `delegate_edits.json` or `new_delegates.json` say so.
- **Invalid ids** (-20, -1) are kept in the data for rebuilds (user): they mark invalid
  patterns. -20 is mostly "prince van orange en nassau" (ZEx). Decision 2026-12-22 (user): -20 gets no G;
  the release builder drops its rows (`NO_PERSON_IDS`, 38 rows; `rows_dropped_no_person_id` in
  `build_stats.json`). -1 (mostly "drie") still has its old G008563 from release 20260701: open.
- **`Selected: 19948`** was a UI label saved as the id in 323 staged entries (manual, 2026-03-25,
  "van castricum"). Fixed 2026-12-22 (user: "fix Selected: 19948 to 19948") with
  `scripts/fix_selected_label_ids_1705_1795.py`, which strips the label and adds 19948 (Geelvinck, Lieve,
  1676–1743, Holland, from abbrd) to `delegate_edits.json`, because uq lacks him. Log
  `1705_1795/corrections/label_id_fix_20261222.json`; backups `*.bak_before_label_fix_20261222.json`.
  In the release he is G008754.

## Remaining problems and what is recoverable

`scripts/remaining_problems_1705_1795.py --date <DATE>` → `1705_1795/audit/<DATE>/remaining_problems.md`.
Build 20261222: 30,729 rows (218 persons, 921 person+form) where the person is dead, under 18 or outside
the hypothetical life at the sitting; 9,136 rows cannot be checked (no dates, no offices). 10,337 rows are
recoverable automatically: vote by written form 9,960, withdrawing out-of-scope cluster_bulk entries 452
(75 both).

`scripts/review_recoverable_1705_1795.py build` → `review/review_recoverable_1705_1795.xlsx` (130 proposals;
tabs proposals, rows, invalid_ids; Goetgevonden and RAA links). After review,
`review_recoverable_1705_1795.py apply --write` writes the accepted ones into `corrections.json`
(source `review_recoverable`, logged in `1705_1795/corrections/review_recoverable_<date>.csv`); then rebuild.

## Recovered release (2026-12-22)

User: "fix the 10000+ to a new release". `review_recoverable_1705_1795.py apply --all --write` put all 130
proposals (10,337 rows; none had a verdict yet) into `corrections.json` with source
`review_recoverable_auto`, so they stay distinguishable from reviewed entries and can be withdrawn by source.
Backup `corrections.bak_before_review_recoverable_20261222_133344.json`; log
`1705_1795/corrections/review_recoverable_20261222.csv`. Four rows already had an active entry; it was
replaced and its from_id kept. Built with
`build_1705_1795_from_source.py --date 20261222 --release-dir …/release_20261222_1705_1795_recovered
--bake-out …_20261222_recovered.parquet --audit-dir …/20261222_recovered`, using absolute paths because
the bake runs in the worksheet. Result: the bake and the rebuild agree (427,860 rows, 0 differ); 425,223
release rows. Problem rows went from 30,729 to 20,392 (191 persons, 820 person+form); 997 rows are now
recoverable by vote in a second round.

## Reviewing the rest (2026-12-22)

`remaining_problems_1705_1795.py` now:
- cleans written forms before grouping and voting (`clean_form`: the day heading before "praeside", the 1795
  address "(den) burger" — the Batavian style, "no more heren"; those rows are correctly identified (user) —
  a glued "praesentibus", bare years); the source text stays in `form_raw`;
- takes life years from the person table the app uses (uq + `delegate_edits.json`; before, the edits were
  ignored, so Geelvinck's 323 rows showed as "no life"), then the build's own person columns, with gaps
  filled from uq + edits only where both name the same person;
- uses −44 instead of −34 for the hypothetical birth of an SG member (abbrd `sg` or `gedeputeerde`).

Id collisions found: `republic_add_13` is Quint in uq but Lambrechtsen in the build (196 rows),
`republic_add_15` van der Marck vs Westerwijck (10), `republic_add_08` unnamed in uq vs van Welderen (49):
the build's names come from `new_delegates.json`. Open, for the user.

`scripts/review_rest_1705_1795.py --date 20261222_recovered` → `review/review_rest_1705_1795.xlsx`: one
decision per person + cleaned form + period (a group is split into periods by who the form means day by
day: the day's vote, else the only fitting RAA candidate alive and in the SG that day, else the only one
alive). RAA candidates come from `add_raa_evidence.Raa` (name fit, SG terms, hypothetical life). Flags:
"short surname, check extra" (3-letter names: exact surname match, or a one-edit HTR variant that the data
already link to that person on fine rows; never fuzzy, never on heerlijkheden) and "confusable names a / b,
check extra" (the form fits several surnames: van Essen / van Lynden tot Ressen, van Lynden / van Leyden).
Other tabs: rows, stray_forms, short_names (every variant of each 3-letter surname with whom it is linked
to), pattern_lists (persons whose pattern lists hold day headings and the like: these lists do not drive
the bake; `1705_1795/audit/<DATE>/person_patterns_stray.csv`), id_collisions, added_delegates (rows,
forms, SG appointments in the resolutions for the surname), merge_added (pairs of added delegates sharing a
form or surname; "evident: same surname" or "blind: only the pattern"; merges would go to
`remappings.json`).

Office step (user, 2026-12-22, after van Riemsdijk): when no fitting candidate sits in the SG that day, the
only one alive who holds any RAA office that day is chosen ("office then (no SG term in the RAA)"). First
decision applied with `review_rest_1705_1795.py --mark … --apply --write`: the 154 rows of Jacobus van
Riemsdijk (1288, born 1778, under 18 in 1789–1793) go to Isebrandus Johannes Faber van Riemsdijk (13586,
Gecommitteerde Raden 1789–1795); `corrections.json` source `review_rest`, log
`1705_1795/corrections/review_rest_20261222.csv`. Not rebuilt yet.

## Measures for the data sheet (2026-12-22, build 20261222_recovered)

- `scripts/raa_coverage_1705_1795.py`: how well the RAA covers the delegates, per province, persons and
  person-years; RAA side = SG deputies only (not the staff), with and without the extraordinaris terms.
  Persons, ordinary terms: 96.8% of the 965 attending delegates are in the RAA; the RAA has 66% of them as
  SG deputies (recall), 70% of its deputies are seen attending (precision), F1 0.68. Holland (recall 0.52)
  and Zeeland (0.42) lack the most RAA SG terms. `1705_1795/audit/<DATE>/raa_coverage.md`.
- `scripts/link_probability_1705_1795.py`: a probability per link from the rows humans decided. Outcome:
  degenerate (the reviewed rows are a selection); the SG credentials separate chosen from replaced ids
  (34.1% vs 5.7%). Upper bound only: about 20,000 rows (4.7%) have a life problem, so link precision is at
  most about 95%. A base rate needs a random, hand-checked sample.
- `scripts/precision_sample_1705_1795.py build|estimate --date 20261222_recovered`: the hand-checked
  precision sample: `review/precision_sample_1705_1795.xlsx`, 170 rows (10 per check pattern, 60 from the
  largest), seed 20261222; `estimate` gives the weighted precision with a 95% interval
  (`1705_1795/audit/<DATE>/precision_estimate.md`).
- `scripts/raa_unseen_1705_1795.py --date 20261222_recovered`: the RAA deputies never seen attending
  (433 of 1,097), by class (name linked to others 191, name absent 231, only on problem rows 11; 164 were
  extraordinaris only, 123 of them Gelderland) → `1705_1795/audit/<DATE>/raa_unseen.md`, check sheet
  `review/raa_unseen_1705_1795.xlsx`. An unseen deputy fits 3,014 of the 13,931 under-18 rows (exactly one
  deputy for 2,815) and 1,892 of the 5,884 dead rows: mostly the father or another family member of the man
  linked now.
- `scripts/decide_view_1705_1795.py build|accept-a|apply`: the decide view on the review-the-rest sheet
  (`review/decide_1705_1795.xlsx`): blocks per group, grouped by family, a timeline per person (child /
  dead / adult / SG / office, dots for the years of the rows), words instead of numbers, choices 1/2/3/keep/
  reject/unsure. Part A (evidence agrees, no warning: 257 groups, 8,007 rows) is accepted as a whole after a
  20-row spot check with at most 1 wrong (`accept-a`); B (181 groups) and C (428 groups) are chosen per block.
  `apply` passes the choices to the review-the-rest sheet and its apply step (corrections.json + provenance
  log). The precision sample's spot checks are separate.

## Splits: two delegates run together in one row (2026-12-22/23)

Some rows hold two names run together ("van Slingelandt Bout", "Burmania Rengers"). The user chose two
assignments to one row. `scripts/split_view_1705_1795.py build` lists candidates in
`review/split_1705_1795.xlsx`: pairs from the user's old review list (`supicious_patterns_corrected.csv`, matched
again by the row's text, only where both halves hold a name and no one man's name, lordships or tussenvoegsel
cover the form) and a detector (two halves naming two men with an SG term that year). Evidence per block: the
right man missing from the day's list. Marks: split / one man / unsure; `apply --write` writes the split rows to
the worksheet's `splits_reviewed.json` (src_row → left_id, right_id, source, note).

The old `staged_splits.json` (423) is not used: the notebook that made it keyed the rows by its own table's
row numbers, which the key migration read as the app's; the second man's name fits the row in 1% of them.

The release builder (`--splits`, passed by the driver when `splits_reviewed.json` exists) gives the row the left
man and adds a copy for the right man; column `split` = 1 marks a person-day that exists only through such a
copy. Without splits the release is unchanged apart from the column (checked on the recovered release: equal).
