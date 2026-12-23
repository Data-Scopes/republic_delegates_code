# Proposed edits: Rutger van Haersolte (G02334 / G02448)

Status: **applied locally** 2026-12-17 via `scripts/apply_proposed_g02334_rutger.py` + `inventory_keep.py`.
Re-validate in `streamlit_worksheet` on the next rc export so the fix is reproducible, not one-off parquet surgery.

## Problem

Edition person **189678** (*van Haersolte tot Kranenburg, Rutger*, **Friesland**) is split across two attendance `unified_id` values and crossed with **208430** (*Akersloot, Auwel Arisz.*, Holland).

| Artefact | Current state |
|----------|----------------|
| Master | Single row **G02334** — `Id_persoon` 189678, `PROV` Friesland |
| Master | **G02448** — *not present* (orphan key in attendance) |
| Attendance **G02334** | 94 days (1628-06-05 … 1630-04-28); `NAAM` always `ID_208430`; `PROV` always Unknown |
| Attendance **G02448** | 45 days (1628-07-01 … 1628-10-14); `NAAM` always `ID_189678`; `PROV` always Unknown |
| Same calendar day | **3** days list *both* G02334 and G02448 (double Rutger): 1628-07-27, 1628-09-30, 1628-10-03 |
| `delegate_id_lookups` `id_persoon_to_unified` | `"208430.0"` → **G02334** (wrong person) |
| | `"189678.0"` → **G02448** (orphan, not master row) |

**Haersolte vs Harsolte:** 1626–30 parquet uses `Haersolte` only. GNB president strings use `Harsolte` for the **Overijssel** branch (separate persons). This ticket is **not** a spelling merge; it is **id ↔ unified_id** consolidation for Rutger (Friesland).

**Display mitigation (already in `republic_sittings`):** `delegate_attendance._attendee_province` falls back to master `PROV` via resolved edition `person_id`, so the edition POC shows Friesland when `NAAM` is `ID_189678` even on G02448. That does not fix double attendance rows or wrong `ID_208430` on G02334 days.

## Intended end state

One delegate key **G02334** for Rutger; edition id **189678**; province **Friesland** on every attendance row; **no** G02448 rows; lookups map **189678 → G02334** only; **208430 → G02307** only (Akersloot).

## File 1: `1610_1630/consolidated/delegate_id_lookups_1610_1630_v1.0-rc1.json`

In `id_persoon_to_unified` (or equivalent top-level map):

```diff
-    "208430.0": "G02334",
+    "208430.0": "G02307",

-    "189678.0": "G02448",
+    "189678.0": "G02334",
```

After edit, scan for any other references to **G02448** in this JSON (unified aliases, reverse maps). Remove or redirect **G02448 → G02334** if present.

Regenerate checksums: `python scripts/inventory_keep.py` (post-release).

## File 2: `1610_1630/consolidated/attendance_long_1610_1630_v1.0-rc1.parquet`

Pseudocode (apply in QA export notebook or one-off script, then re-validate wide table):

1. **Reassign G02448 → G02334**  
   - `unified_id`: G02448 → G02334  
   - `NAAM`: → `ID_189678`  
   - `PROV`: → `Friesland`

2. **Fix existing G02334 rows**  
   - Where `NAAM == 'ID_208430'`: set `NAAM` → `ID_189678`, `PROV` → `Friesland`

3. **Deduplicate** (date, unified_id) after step 1–2  
   - Expect **3** duplicate dates from the overlap window; keep **one** row per day (prefer the row that already had `ID_189678`).

4. **Drop orphan key**  
   - No rows with `unified_id == 'G02448'` remain.

5. **Recompute / sync** `attendance_wide_1610_1630_v1.0-rc1.parquet` from long (existing wide builder in streamlit export).

**Spot-check days after patch:**

| Day | Expect one Rutger row |
|-----|------------------------|
| 1628-07-01 | G02334, ID_189678, Friesland |
| 1628-07-27 | single row (was double) |
| 1629-12-09 | G02334, Friesland |

## File 3: `release/final_release_20260701/attendance_1610_1630.json` (optional same release)

If JSON attendance is derived from parquet, re-emit JSON after parquet fix so RPP / viz consumers see the same roll. If JSON is authoritative for some paths, apply the same logical edits in the JSON structure used by that release (mirror unified_id / id fields per schema).

Do **not** change master row G02334 name or `Id_persoon` unless a separate identity claim says so.

## File 4: `1610_1630/consolidated/delegates_1610_1630_v1.0-rc1.parquet`

**No row add required** if G02448 was attendance-only orphan. Optional: add `anomaly_report_1610_1630_v1.0-rc1.json` note documenting merge G02448→G02334 for audit trail.

## Verification

```bash
# In republic_delegates_data
python scripts/inventory_keep.py
shasum -a 256 -c CHECKSUMS.txt

# In republic_sittings
uv run python -m data_io.check
uv run pytest tests/test_delegate_attendance.py -q
uv run python -c "
from sittings.delegate_attendance import sitting_attendance
for day in ('1628-07-01','1628-07-27','1629-12-09'):
    s = sitting_attendance(day)
    rut = [a for a in s.attendees if a.person_id=='189678']
    print(day, len(rut), rut[0].province if rut else None, rut[0].unified_id if rut else None)
"
```

Expect: **one** Rutger per day, `unified_id` G02334, province Friesland (from row or fallback).

## Root cause (for consolidation QA)

Likely a **secondary unified_id** minted when attendance was linked with correct `ID_189678` while the primary G02334 row kept a wrong `ID_208430` placeholder—possibly from fuzzy/name confusion (Haersolte family vs Akersloot) or copy-paste in id assignment. Fix in **streamlit_worksheet** export / id reconciliation, not only parquet surgery, so the next rc release does not regress.

## Related

- Edition POC attendance panel: `sittings/delegate_attendance.py`, `sittings/edition_online_poc.py`
- Evidence: `republic_sittings/docs/evidence/edition-online-poc/DELEGATE_DATA_PROPOSED_FIX.md` (pointer)