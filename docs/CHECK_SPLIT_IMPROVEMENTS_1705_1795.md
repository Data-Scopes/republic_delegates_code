# 1705–1795: check split improvements (offline)

Generated 2026-12-21 by `scripts/check_split_improvements_1705_1795.py`.
Moves: `1705_1795/corrections/delegate_qa_ingest_20261221_moves.csv` (290 blocks ≥ 10 rows).
Attendance: `1705_1795/consolidated/attendance_long_1705_1795_v1.0-rc6.parquet`.

**Use this report and the CSV to audit fixes.** Do not use `streamlit_worksheet` for batch audit.

**Human audit UI (same pattern as `republic_sittings/apps/*_review.py`):**

```bash
cd ~/develop/republic_delegates_data
uv run --with streamlit streamlit run apps/delegate_split_review.py --server.port 8505
```

Loads this CSV; your **human_verdict** (`confirm` / `revert` / `defer` / `unsure`) saves to
`1705_1795/corrections/split_improvement_review.csv`. Occurrence edits stay in `streamlit_worksheet`.

## Verdict counts

| verdict | blocks | rows |
|---|---:|---:|
| supported | 87 | 15,854 |
| plausible | 100 | 19,179 |
| weak | 23 | 1,328 |
| unrated | 20 | 2,814 |
| contradicts | 37 | 14,336 |

## Evidence tiers (per block)

- **appointments** — `commission_in_span` or `namesake_before_to_first_commission`
- **unique** — same province + surname stem in `delegates_1700_1795_unique_20241108.json`
- **RAA** — `from_impossible_pct` vs `to_impossible_pct` on the moved year span

## Supported (appointments or unique)

| from_id | to_id | rows | year_from | year_to | verdict_why | appointment_resolution_ids | unique_n_candidates |
|---|---|---|---|---|---|---|---|
| 20149 | 20440 | 893 | 1740 | 1752 | appointments (resolution ids) | session-3780-num-155-resolution-3 | 1 |
| 18579 | 17446 | 771 | 1763 | 1791 | appointments (resolution ids) | session-3814-num-306-resolution-12 | 0 |
| 17299 | 19725 | 765 | 1770 | 1784 | appointments (resolution ids) | session-3781-num-133-resolution-5;session-3817-num-327-resolution-14;session-3824-num-326-resolution-10 | 1 |
| 18501 | 17663 | 669 | 1770 | 1775 | appointments (resolution ids) | session-3804-num-47-resolution-2;session-3817-num-331-resolution-8 | 1 |
| 21042 | 21785 | 604 | 1739 | 1769 | appointments (resolution ids) | session-3801-num-117-resolution-5;session-3816-num-134-resolution-9 | 0 |
| 16307 | 20239 | 515 | 1735 | 1738 | appointments (resolution ids) | session-3793-num-146-resolution-6 | 0 |
| 15768 | 20239 | 460 | 1732 | 1735 | appointments (resolution ids) | session-3782-num-314-resolution-1;session-3793-num-146-resolution-6;session-3820-num-119-resolution-10 | 0 |
| 13556 | 13566 | 438 | 1779 | 1781 | unique single candidate |  | 1 |
| 13551 | 14229 | 433 | 1751 | 1754 | appointments (resolution ids) | session-3806-num-119-resolution-4 | 0 |
| 20021 | 15154 | 413 | 1736 | 1739 | unique single candidate |  | 1 |
| 17175 | 17544 | 406 | 1709 | 1732 | unique single candidate |  | 1 |
| 20176 | 18525 | 398 | 1741 | 1762 | appointments (resolution ids) | session-3796-num-130-resolution-16;session-3800-num-331-resolution-1;session-3802-num-263-resolution-6;session-3808-num-119-resolution-6;session-3817-num-288-resolution-6 | 0 |
| 432 | 18792 | 387 | 1705 | 1724 | appointments (resolution ids) | session-3777-num-119-resolution-14 | 1 |
| 20497 | 17429 | 386 | 1705 | 1711 | unique single candidate |  | 1 |
| 16297 | 16305 | 385 | 1747 | 1751 | appointments (resolution ids) | session-3802-num-122-resolution-4 | 1 |
| 14429 | 15690 | 380 | 1732 | 1735 | unique single candidate |  | 1 |
| 20998 | 21635 | 350 | 1705 | 1716 | appointments (resolution ids) | session-456-num-100-resolution-33 | 1 |
| 13964 | 14008 | 350 | 1760 | 1763 | appointments (resolution ids) | session-3815-num-118-resolution-2 | 0 |
| 16256 | 16221 | 349 | 1760 | 1777 | appointments (resolution ids) | session-3816-num-331-resolution-13;session-3829-num-125-resolution-6 | 1 |
| 13563 | 13995 | 349 | 1790 | 1793 | appointments (resolution ids) | session-3853-num-118-resolution-1 | 1 |
| 16320 | 16218 | 334 | 1754 | 1774 | appointments (resolution ids) | session-3809-num-121-resolution-7;session-3811-num-299-resolution-8;session-3814-num-116-resolution-8;session-3826-num-164-resolution-2 | 1 |
| 14192 | 14009 | 312 | 1765 | 1778 | unique single candidate |  | 1 |
| 17663 | 20519 | 285 | 1770 | 1778 | appointments (resolution ids) | session-3825-num-124-resolution-5 | 0 |
| 13608 | 15157 | 278 | 1740 | 1742 | appointments (resolution ids) | session-3795-num-205-resolution-5 | 0 |
| 15063 | 13609 | 272 | 1774 | 1777 | unique single candidate |  | 1 |

## Contradicts (fix or revert)

| from_id | to_id | g_id_from | g_id_to | name_from | name_to | rows | year_from | year_to | to_impossible_pct | from_impossible_pct | unique_n_candidates | unique_includes_to | appointment_resolution_ids | evidence_note | evidence_source | commission_in_span | namesake_before_to_first_commission | span_wholly_before_from_first_commission | n_commissions_in_span | verdict | verdict_why |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 19808 | 17295 | G007971 | G007969 | Heeckeren van Brantsenburg, Derk Jan van | Heeckeren tot den Brantsenburg en Barlham, Walraven Robbert van | 3487 | 1727 | 1766 | 20.0 | 82.5 | 0 | False |  | target first commission 1776 after moved span 1727–1766 (namesake split) | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 20% of moved years |
| 16883 | 17088 | G008174 | G008137 | Pieterson, Adriaan  | Nagell, Anne Willem Carel van | 2537 | 1753 | 1784 | 65.6 | 100.0 | 0 | False | session-3829-num-113-resolution-3 | first commission 1774; moved span includes pre-commission years | appointments_1705_1795 | True | False | False | 1 | contradicts | target impossible in 66% of moved years |
| 16278 | 16274 | G008510 | G008036 | Isselmuden tot Paaslo, Hendrik van | Isselmuden tot Zwollingerkamp, Hendrik van | 1397 | 1717 | 1795 | 55.7 | 51.9 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 56% of moved years |
| 16180 | 17320 |  | G008158 |  | Pallandt, Adolph Warner Carel Wilhelm van | 1385 | 1741 | 1790 | 20.0 | 100.0 | 0 | False | session-3844-num-127-resolution-4 | first commission 1785; moved span includes pre-commission years | appointments_1705_1795 | True | False | False | 1 | contradicts | target impossible in 20% of moved years |
| 18057 | 20324 | G008108 | G008680 | Lynden tot Ressen, Jasper Hendrik van | Lynden, Jacob Karel van | 1161 | 1751 | 1795 | 11.1 | 80.0 | 0 | False | session-3817-num-47-resolution-3;session-3829-num-120-resolution-4;session-3835-num-119-resolution-8;session-3840-num-35-resolution-3 | first commission 1762; moved span includes pre-commission years | appointments_1705_1795 | True | False | False | 4 | contradicts | target impossible in 11% of moved years |
| 17439 | 16094 | G008551 | G008607 | Tulleken, Oswalt  | Tulleken, Daniël  | 808 | 1705 | 1756 | 57.7 | 86.5 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 58% of moved years |
| 16231 | 16297 | G008293 | G007930 | Sloet tot Warmelo, Johan Albert Gabriel  | Greven, Albert sr.  | 431 | 1766 | 1789 | 100.0 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 100% of moved years |
| 18324 | 13468 |  | G008575 |  | Boetzelaer van Nieuwveen, Jacob Godefroi van den | 414 | 1724 | 1775 | 75.0 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 75% of moved years |
| 16180 | 16597 |  | G008621 |  | Pallandt, Adolph Warner van | 389 | 1751 | 1761 | 100.0 | 100.0 | 1 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 100% of moved years |
| 16231 | 16497 | G008293 | G008291 | Sloet tot Warmelo, Johan Albert Gabriel  | Sloet tot Lindenhorst, Coenraad Willem  | 272 | 1743 | 1754 | 100.0 | 0.0 | 1 | False | session-3832-num-113-resolution-11 | target first commission 1777 after moved span 1743–1754 (namesake split) | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 100% of moved years |
| 16120 | 16294 | G008009 | G008126 | Hoorn, Hendrik Nicolaasz. van | Mensinck, Hendrik  | 200 | 1712 | 1787 | 92.1 | 36.8 | 2 | False | session-3766-num-188-resolution-11 | first commission 1711 | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 92% of moved years |
| 20295 | 13632 |  | G008581 |  | Hemert, Johan Maurits van | 186 | 1748 | 1795 | 87.5 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 88% of moved years |
| 13959 | 13417 | G007726 | G008574 | Berckel, Johan van | Berckel, Pieter Johan van | 149 | 1738 | 1741 | 100.0 | 25.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 100% of moved years |
| 17134 | 17872 | G007906 | G007905 | Gerlacius, Anthonius  | Gerlacius, Abraham  | 144 | 1759 | 1788 | 33.3 | 0.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 33% of moved years |
| 15134 | 14225 | G007867 | G008592 | Dussen, Jacob Nicolaesz. van der | Dussen, Bruno van der | 143 | 1729 | 1757 | 55.2 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 55% of moved years |
| 15156 | 15125 | G008513 | G008415 | Jongh van Persijn, Joan de | Wassenaer, Frederik Hendrik van | 141 | 1757 | 1780 | 37.5 | 100.0 | 0 | False | session-3808-num-319-resolution-5 | first commission 1753 | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 38% of moved years |
| 460 | 13346 | G008123 | G008121 | Meerveld, Jan Hendrikse van | Meer, Jacob van der | 129 | 1747 | 1795 | 81.6 | 0.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 82% of moved years |
| 20509 | 21097 | G008107 | G008110 | Lynden tot Ressen, Adriaan van | Lynden, Reinhard van | 127 | 1747 | 1792 | 28.3 | 82.6 | 0 | False | session-3852-num-218-resolution-1 | first commission 1707 | appointments_1705_1795 | True | False | False | 1 | contradicts | target impossible in 28% of moved years |
| 17299 | 17622 | G008173 | G008636 | Pieck, Willem Hendrik  | Pieck, Karel  | 109 | 1705 | 1770 | 69.7 | 28.8 | 1 | False |  | first commission 1721; moved span includes pre-commission years | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 70% of moved years |
| 16350 | 16235 |  | G008292 |  | Sloet tot Warmelo, Arend  | 94 | 1712 | 1723 | 100.0 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 100% of moved years |
| 13891 | 13359 | G008214 | G008572 | Repelaer, Anthony Hugosz.  | Repelaer, Hugo  | 86 | 1745 | 1779 | 8.6 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 9% of moved years |
| 18664 | 18935 |  | G008247 |  | Schimmelpenninck van der Oye, Alexander  | 76 | 1717 | 1743 | 70.4 | 100.0 | 0 | False |  |  | delegate_qa_manual | False | False | False | 0 | contradicts | target impossible in 70% of moved years |
| 17308 | 19819 | G008105 | G008106 | Lynden tot Hemmen, Willem van | Lynden tot Hoevelaken, Jan Elias Nicolaas van | 74 | 1768 | 1770 | 100.0 | 0.0 | 0 | False | session-3823-num-302-resolution-10 | first commission 1760 | appointments_1705_1795 | True | False | False | 1 | contradicts | target impossible in 100% of moved years |
| 14025 | 16120 | G008011 | G008009 | Hoornbeek, Isaac van | Hoorn, Hendrik Nicolaasz. van | 61 | 1715 | 1769 | 18.2 | 76.4 | 0 | False | session-3768-num-86-resolution-8 | first commission 1713 | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 18% of moved years |
| 17446 | 16189 | G007785 | G008200 | Brakell, Jacob Derk van | Rechteren tot Gramsbergen, Reinhard Burchard Rutger van | 50 | 1778 | 1784 | 57.1 | 0.0 | 1 | False |  | first commission 1759 | appointments_1705_1795 | False | False | False | 0 | contradicts | target impossible in 57% of moved years |

## Weak (manual QA only; needs notes or extra sources)

| from_id | to_id | g_id_from | g_id_to | rows | year_from | year_to | evidence_note |
|---|---|---|---|---|---|---|---|
| 18896 | 19973 |  | G007823 | 447 | 1763 | 1781 |  |
| 20465 | 15136 | G007740 | G008480 | 200 | 1721 | 1724 |  |
| 19186 | 20025 |  | G008673 | 153 | 1753 | 1756 |  |
| 19684 | 17576 | G007718 | G008635 | 88 | 1781 | 1789 |  |
| 21756 | 16231 | G007959 | G008293 | 57 | 1711 | 1711 |  |
| 12399 | 13065 | G008352 | G007954 | 49 | 1709 | 1709 |  |
| 20155 | 17538 | G008361 | G008632 | 39 | 1708 | 1709 |  |
| 432 | 20409 | G007886 | G008681 | 39 | 1706 | 1726 |  |
| 17253 | -20 | G008524 |  | 29 | 1763 | 1792 |  |
| 15280 | 423 | G008063 | G008062 | 25 | 1783 | 1784 |  |
| 17554 | 17679 | G008540 | G008299 | 24 | 1732 | 1732 |  |
| 17977 | 489 | G008282 | G008281 | 23 | 1779 | 1779 |  |
| 2878 | 19880 | G008076 | G008665 | 19 | 1792 | 1793 |  |
| 21034 | 21044 | G008263 | G008265 | 18 | 1734 | 1734 |  |
| 20355 | 20351 | G007766 | G008318 | 17 | 1712 | 1714 |  |
| 18034 | 453 | G007790 | G008043 | 17 | 1772 | 1772 |  |
| 17186 | 17891 |  | G008638 | 14 | 1792 | 1795 |  |
| 17183 | 876 | G008270 | G008698 | 14 | 1795 | 1795 |  |
| 4 | 21773 | G007837 | G008692 | 13 | 1710 | 1710 |  |
| 398 | 18508 | G007865 | G007869 | 12 | 1729 | 1730 |  |
| 20822 | 13472 | G008146 | G007858 | 11 | 1714 | 1723 |  |
| 15139 | republic_add_15 | G008520 | G008703 | 10 | 1723 | 1723 |  |
| 17253 | 17249 | G008524 | G008504 | 10 | 1750 | 1784 |  |

Full table: `1705_1795/corrections/split_improvement_checks.csv`.
