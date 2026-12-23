# Pilot: generation splits (1705–1795)

2026-12-21. Release `release/release_20261221_rc6/`. Ranked list for human skim before any
year-split corrections. Sources: `docs/QUALITY_1705_1795.md`, `docs/GENERATIONS_1705_1795.md`,
`1705_1795/commissions/release_commission_checks.csv`, `review/review_reassignments_1705_1795.xlsx`.

## Streamlit workflow (primary)

**Three surfaces (do not mix them up)**

| Surface | Repo | Role |
|---------|------|------|
| **Edit** | `~/develop/streamlit_worksheet` | Reassign occurrence rows, bake parquet |
| **Check** | `republic_delegates_data` scripts | `check_split_improvements_1705_1795.py` → CSV + this doc |
| **Audit** | `republic_delegates_data/apps/delegate_split_review.py` | Trifecta table editor (like `republic_sittings/apps/head_dating_review.py`) — confirm/revert per move block |

Human fixes go through **`~/develop/streamlit_worksheet`** (Delegate QA), the same way **1610–1630**
(including **1626–1630**) is recovered from **attendance-list forms**: the list text per day is authoritative;
you change *which person id* owns which occurrences, not whether someone sat. For 1705–1795 the occurrences are
HTR-matched list forms; commissions and `GENERATIONS_1705_1795.md` are evidence for year splits, not a substitute
for the sheet.

**Start**

```bash
# republic_delegates_data — refresh pilot queue (G id → worksheet delegate_id + commission blurbs)
uv run python scripts/export_generation_pilot_streamlit.py

cd ~/develop/streamlit_worksheet
streamlit run sheet.py    # e.g. http://localhost:8502
```

**Overview (tab 0)**

1. Primary sort: **Generation pilot rank (1705–1795)**.
2. Check **Only generation pilot (1705–1795)** (15 delegates).
3. Select a row → all other tabs follow that `delegate_id`.
4. Sidebar **Generation pilot #N**: commission signal, `next_step`, sample commission lines (from formulation export).

**Per delegate (tabs 1–4)**

| Tab | Use for generation splits |
|-----|---------------------------|
| **Alive Check** | Impossible years (under 18 / after death); narrow by year when planning a cut. |
| **Pattern Anomalies** | Rows whose form does not fit this person → select → **bulk reassign** to another `delegate_id`. |
| **Name Mismatch** | Same, when surname is missing from the pattern. |
| **Timeline Gaps** | Generation boundaries often show as a gap or a block of alive flags before a plausible start year. |

Use commission + RAA **given+stem** (sidebar / `appointments_1705_1795.csv`) to pick the target id and **from which
year** onward rows should move. One family, one cut, then bake — do not batch Bergsma and Hogendorp in one go.

**Finish (edit in Streamlit, check in scripts)**

Streamlit is for **applying** row reassignments, not for structured evidence review.

1. Sidebar **Mark reviewed** when satisfied (persists to `reviewed.json`).
2. **Save baked to disk** (`delegates_18ee_w_correcties_baked.parquet`).
3. In `republic_delegates_data`:

```bash
uv run python scripts/ingest_delegate_qa_bake_1705_1795.py --write
uv run python scripts/build_release_1705_1795_rc6.py
uv run python scripts/check_split_improvements_1705_1795.py   # audit moves (primary check)
uv run python scripts/check_commissions_1705_1795.py        # release-wide commission flags
```

**Check split improvements** (`check_split_improvements_1705_1795.py`) scores each ingest move block
against appointments, the unique-delegates JSON, and RAA life years →
`1705_1795/corrections/split_improvement_checks.csv` + `docs/CHECK_SPLIT_IMPROVEMENTS_1705_1795.md`
(verdicts: supported / plausible / weak / contradicts). Human decision from those files, not from Streamlit tabs.

**Not in Streamlit**

- `review/review_reassignments_1705_1795.xlsx` — pairwise code vs review moves (especially **slicher** verdicts);
  use when the pilot row points there. Empty verdict → defaults; do not reopen the full 6,727-row audit in Excel
  unless needed.
- `1610_1630` RAA review (`review/raa_review_1610_1630.xlsx`) is parallel; no pilot filter — filter occurrences by
  year **1626+** in Alive Check if you are checking the post-merge ids.

**Evidence rules (not auto-fix)**

1. Commission + RAA **given+stem** → strong identity check; then propose year cuts only.
2. `commission_names_other` → another relative commissioned that year; compare to attendance spans on the sheet.
3. `before_first_commission` → rows may belong to an earlier namesake (`GENERATIONS_1705_1795.md` candidates).

| rank | G id | person (release) | impossible rows (rc6, life-year check) | commission signal | suggested next step |
|---:|---|---|---:|---|---|
| 1 | G007971 | Heeckeren van Brantsenburg, Derk Jan van | 4,164 | first commission 1776; 4,177 rows before | RAA/Gelderland list in GENERATIONS; no single candidate in unique file |
| 2 | G007886 | Essenius, Samuel | 3,936 | little in appointment set; Leonard fits 1705–1730 in unique file | Split early years to Leonard (RAA 16932); gap 1731–1752 needs other source |
| 3 | G007734 | Bergsma, Petrus Adrianus | 1,666 | Friesland **Adrianus** from 1743; 2,455 rows before first commission on this id | **High confidence:** reassign 1743+ to Adrianus / Wilhelmus per commissions; Petrus Adrianus b. 1743 is wrong generation |
| 4 | G007998 | Hogendorp, Diederik Johan François | 840 | Gelderland **Gysbert Carel** 1745–1755 (given+stem → RAA 17443) | Split at 1745; younger id holds post-commission rows only |
| 5 | G008108 | Lynden tot Ressen, Jasper Hendrik | 2,600 | many `commission_names_other` rows (other Lynden commissioned) | Judgement among five Lynden candidates (GENERATIONS); use commissions by year |
| 6 | G008174 | Pieterson, Adriaan | 2,516 | 17th-c. death 1676 on id | `republic_add_` / RAA gap; not a commission-only fix |
| 7 | G008054 | Kempenaer, Ludovicus Timon de | 1,953 | before first commission; Dancker / Daniël Livius in unique file | Year split using table candidates (GENERATIONS examples) |
| 8 | G008468 | Wassenaer, Carel Lodewijk | 1,939 | before first 1785; other Wassenaer years flagged | Three RAA Wassenaer; commission years vs attendance |
| 9 | G008226 | Rouwenoort, Hendrik Adriaan Willem | 1,803 | Hendrick / Willem Hendrik in unique file | Two-way split by year |
| 10 | G008771 | Pallandt tot Oosterveen, Elbert Anthony | 1,771 | August Leopold / Gijsbert Jan in unique file | Two-way split |
| 11 | G008510 | Isselmuden tot Paaslo, Hendrik | 1,397 | Hendrik tot Zwollingerkamp in unique file | Redirect early blocks |
| 12 | G008173 | Pieck, Willem Hendrik | 874 | Pieck line in GENERATIONS (RAA offices) | Multi-generation Gelderland Piecks |
| 13 | G008287 | Slicher, Wigbold (Holland) | (see review) | Gelderland Wichbolt 1727/1738; Holland Anthonius 1757 | **Review only:** 975 `slicher` forms stay off auto-reversal; pair with G008677 / review assignees |
| 14 | G007948 | Ham, Jan | many before 1723 | first commission 1723 | Namesake before first commission |
| 15 | G008105 | Lynden tot Hemmen, Willem van | thin before_commission | heavy `commission_names_other` | Commission-years drive split though life-year count is low |

## Review sheet (reassignments)

After dropping automatic **slicher** reversals: **6,727** rows in **60** pairs in
`review/review_reassignments_1705_1795.xlsx`. Triage pairs that overlap pilot G ids first (especially
Slicher ↔ Rouse / Ten Brink).

## Matcher improvements still wanted

- Province from missive when `rough_names` lacks it (reduces false `commission_names_other`).
- Holland long-serving delegates appear less often in the selected resolutions (under-count commissions).

Re-run commissions after script changes:

```bash
uv run python scripts/check_commissions_1705_1795.py
```