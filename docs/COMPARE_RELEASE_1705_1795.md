# The rc6-based 1705–1795 release compared with final_release_20260701

2026-12-21. Script: `scripts/compare_release_1705_1795.py`. New release: `release/release_20261221_rc6/`
(built by `scripts/build_release_1705_1795_rc6.py`; why rc6: `docs/CHECK_1705_1795.md`, section 5).
Life years are counted against each release's own delegate table.

| | old (20260701) | new (rc6) |
|---|---|---|
| rows | 428,835 | 417,299 |
| sitting days | 27,406 | 25,141 |
| Sundays | 1,396 | 17 |
| same person twice on a day | 8,801 | 0 |
| under 18 or dead | 76,527 | 62,189 |
| rows whose birth year differs from the delegate table | 69,566 | 0 |
| president rows | 24,961 | 24,987 |
| days with two presidents | 0 | 0 |

## 1. The old release swaps day and month on about 2,300 days

2,305 days of the old release (38,744 rows) are not rc6 sitting days. They are mostly Sundays (1,381) and
Saturdays (617); 98.4% have a day number ≤ 12 (all rc6 days: 39.5%). For 2,260 of them the date with day and month
swapped back is an rc6 sitting day, with the same persons (median overlap 0.80; > 0.7 on 77%). On those
swapped-back days the old release has 2,227 rows; rc6 has 37,964. So the rows were moved from 1705-01-03 to
1705-03-01 and so on. Neither rc6, rc7 nor the legacy old18 file has these dates: the swap happened in the step
from rc7 to the release base (20260630), whose producer was not found. It also causes the 8,801 double person-days.

## 2. The old release's rows do not carry the delegate table's life years

69,566 rows carry a birth year other than the table's (the table has the checked life years). Counted with
the table, the old release has 76,527 rows under 18 or after death, not 48,134. The new release takes name,
life years, province and RAA number from the table for every row.

## 3. Presidents

24,929 president days are in both; 23,953 have the same person. 32 days only in the old release, 58 only in
the new. The new release replays the president patch's old18 recoveries only on days without an rc6 president,
and the identity patch's 120 reviewed assignments on top.

## What remains

The 62,189 impossible rows are mostly whole generations under one id: 50 persons hold two thirds of them
(Heeckeren 1742–1796 present from 1705; Pieterson 1614–1676 present in the 18th century). Only 4.6% are off by
two years or less. This needs a review that splits ids by generation, like the 1610–1630 RAA review.
