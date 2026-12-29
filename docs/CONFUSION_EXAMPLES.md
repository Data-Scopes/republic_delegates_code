# Sources of confusion: examples for the data paper

Material for a section on why identifying delegates in the attendance lists is hard. The examples are
chosen because they are intricate, not because they are frequent. Database faults (broken ids, swapped
dates, duplicate RAA records) are left out on purpose; they are in `COMPARE_RELEASE_1705_1795.md`.

Sources:
- 1705–1795: the old release's rows (`<old_delegates>/18thc_delegates.json`, as the attendance-list code
  identified them) against `attendance_long_1705_1795_v1.0-rc6` (after the delegate-qa corrections),
  joined on day and character offsets.
- 1610–1630: the RGP general indexes, vols. 1–7 (`INDEX_1610_1630.md`).

Counts are rows, i.e. one delegate on one sitting day. They are working figures, to be rechecked before
they go into the paper.

## 1. HTR mistakes

In the HTR, a name is often damaged, and a damaged name can lead to a different person.

- **Letters misread.** Many readings of one name are a letter or two off:
  - "van heeckeren tot rooderlo" turns up as "rooderio", "rooderla", "rooderld", "robherlo", "robaro";
  - Quintus turns up as "quintux" and "quintuz";
  - Spiering turns up as "spteringh" and "snieringh";
  - Bergsma turns up as "bersgma" and "bergima";
  - Bigot turns up as "brgot".
- **Glued or split names.** "d abainggiessenburgh", "ablaing- giessenburgh" and "14 dablaing -
  giessenburgh" are all d'Ablaing van Giessenburg. The leading digits are marginal numbers or folio
  numbers that ran into the name.
- **Slips near the name.** "jordons" stands for Jordens, and "bembden" for Van den Bempden.
- **Fragments of other text.** Day headings and resolution text can end up in a name. The rc6 patterns
  for Jordens include "Martis den 17 Maart 1795 Het eerste ja…".

## 2. Name variants

The clerks did not write a name the same way each time, and the spelling drifts over 90 years.

- **Spelling.** Clerks wrote the same man as:
  - Schuylenburgh, Schuylenburch, Schaylenburch;
  - Bleiswyck, Bleyswyck, Bleyswijck;
  - Vegelin and Vegilin;
  - Aylva and Aylua.
- **Lordships instead of surnames.** A delegate is often called by his lordship, not his surname. The
  form then names a place:
  - "van sterrenburgh" (also "van sternburgh") is Willem van Wassenaer;
  - "van maasdam" is Charles Philips van Dorp;
  - "wellandt" is Tuyll van Serooskerken;
  - "van renswoude" and "harrevelt" are Van Reede;
  - "van moermont" is Pieter Kemp;
  - "van naters" is Adriaan van der Goes;
  - "van schonauwen" is Ploos van Amstel.
- **1610–1630 (from the index):**
  - Aitzema and Aysma;
  - Isbrandi and Isebrants;
  - Bruynincx and Bruynings;
  - Wittensz and Witsen;
  - Tuyll van Serooskerke written "T. van Serooskercke".

  The index itself is unsure in places: it gives "Ruitenborch (= Rijsenburch?)".

## 3. Complicated families

Several provinces sent members of the same few families for generations. One form then fits several men
who were all alive and in office in the same decades.

- **"van lynden"** fits five Gelderland delegates between 1725 and 1795: Lynden tot Ressen, tot de Parck,
  tot Hemmen, Otto Frederick van Lynden, and Lynden tot Hoevelaken. Their terms overlap.
- **"bentinck"** fits four men in two provinces: Bentinck van Rhoon (Holland, 1723–1774), and Bentinck
  tot Hagmeule, tot Nijenhuis and tot Diepenheim (Overijssel).
- **Heeckeren (Gelderland)** has about fifteen men in RAA. The list tells them apart only by the lordship
  after "tot" or "van": Barlham, Brantsenburg, Enghuysen, Rooderlo, Kell, de Cloese, Walyen. That suffix
  is exactly the part HTR damages and clerks drop.
- **"van brakel", "wichers", "rengers", "van borssele" and "du tour"** each fit three men of one family
  within the period.
- **Two of one family at one sitting.** In rc6, two persons of the same surname and province sit on the
  same day:

  | family, province | days |
  |---|---|
  | Hoorn, Zeeland | 197 |
  | Wassenaer Obdam, Friesland | 54 |
  | Aylva, Friesland | 47 |
  | Heeckeren, Gelderland | 28 |
  | Rengers, Friesland | 28 |
  | Alberda, Groningen | 19 |

  Some of these days are real: brothers or cousins did sit together. Others are one man counted
  twice. The list alone cannot tell which.
- **1610–1630:**
  - Brederode: Johan, Reinoud and Walraven;
  - Aylva: Ernst and Tjaard;
  - Oetgens: Frans and Anthony;
  - Schagen: Pieter Jansz. and Cornelis Matthijsz.

## 4. Family members swapped for one another

The automatic identification often put the right family but the wrong generation. In the old 18th-century
rows, **26,454 rows** were later corrected to another person of the same surname. Most are father and son,
or grandfather and grandson. The cause is in the code: no year was passed to the matcher, so the first
name variant in the table won (see `DATA_PAPER_FACTS.md`, "Why generations collapse").

| first assigned to | corrected to | rows | years |
|---|---|---|---|
| Everhard Rouse (1662–1728) | Lucas Gijsbert Rouse (1728–1797) | 4,256 | 1743–1795 |
| Hessel Douwe Ernst van Aylva (1700–1774) | Hans Willem van Aylva (1751–1827) | 2,363 | 1773–1795 |
| Constantijn Nicolaasz. van Hoorn (1690–1742) | Hendrik Nicolaasz. van Hoorn (1687–1759) | 1,188 | 1715–1757 |
| Arend Ludolf Wichers (1709–1760) | Hendrik Ludolf Wichers (1747–1840) | 999 | 1786–1795 |
| Arend Ludolf Wichers (1709–1760) | Wicher Wichers (1651–1715) | 899 | 1705–1713 |
| Henrick Gockinga (1624–1674) | Scato Ludolph Gockinga (1664–1737) | 837 | 1705–1789 |
| Meijndert Merens (1622–1681) | Allard Merens (1663–1716) | 787 | 1705–1712 |
| Hendrik Fagel (1617–1690) | François Fagel (1674–1718) | 517 | 1712–1715 |
| Wigbold van der Does van Noordwijk (1676–1725) | Wigbold Johan Theodoor (1726–1787) | 410 | 1751–1786 |

Some cases worth telling in full:
- **Wichers.** One person, Arend Ludolf (1709–1760), absorbed three generations. He took his grandfather's
  rows from 1705–1713 and his son's from 1786–1795. He was a child in the first stretch and dead in the
  second.
- **Rouse.** Everhard Rouse died in 1728, but 4,256 rows from 1743–1795 were his until they were moved to
  his son Lucas Gijsbert.
- **Hoorn.** Constantijn and Hendrik Nicolaasz. van Hoorn were brothers born three years apart, both in
  office for Zeeland, with overlapping terms. Life years cannot separate them; only the given name or an
  initial can, and the lists rarely give one. The 197 Zeeland days with two Hoorns are theirs; some of them may come from the "van heiden" rows that the review gave to Hendrik (section 6).
- **Gockinga.** Henrick died in 1674 but kept rows from 1705 to 1789. These were split between
  Scato Ludolph and Joseph, 50 years apart.
- **Same first names.** The two Wigbolds van der Does van Noordwijk (born 1676 and 1726) share the first
  name, so even a first name in the list would not have separated them.
- **1610–1630.** In the delegate list, Rutger Huygen of Arnhem and Ruth Huygens of Schoonhoven had been
  merged into one person. The index keeps them apart.

## 5. Identification trouble

Even with the right reading and the right family, some cases cannot be settled from the list.

- **One man, several names.** In the 1610–1630 index, Appeldoorn appears as "Appeldoom", "Swier" and
  "Assuerius". They are surname, OCR slip, given name and its Latin form of one delegate.
- **One name, two men in the index.** In 22 cases, the RGP index itself names more than one man under
  what the delegate list treated as one id.
- **The reference has two records for one man.** RAA sometimes has two records for the same person (e.g.
  12364 and 21029), so two different ids can both be "right".
- **No reference record.** For 51 delegates of 1610–1630, the index names a man who is not in RAA. In
  1705–1795, the `republic_add_` ids mark delegates the editors added themselves.
## 6. Errors made in the review

Manual review also adds errors, not only fixes. The attendance-list code gave the forms below to the man
they name. The review (rc6) moved them to someone else whose name does not fit the form. These are not
HTR errors: the reading is fine.

`scripts/check_review_reassignments_1705_1795.py` finds every such move: the form fits the code's person
and not the review's. In all, 8,140 of the 168,509 rows the review moved are of this kind, in 68 pairs of
persons; 49 of those pairs cross a province. In 2,388 of those rows, the review's man was dead or under 18
on the day, and they have been put back on the code's person. The rest (5,752 rows, 59 pairs) are in
`review/review_reassignments_1705_1795.xlsx` for a check.

| form | the code | the review | rows | note |
|---|---|---|---|---|
| "van heiden" | Van Heiden tot Ootmarsum (Overijssel) | Hendrik Nicolaasz. van Hoorn (Zeeland) | 292 | |
| "van iddekinge" | Rembt van Iddekinge (Groningen) | H.A.W. van Rouwenoort (Gelderland, b. 1741) | 1,683 | rows from 1716 |
| "slicher" | Wigbold Slicher (Holland) | L.G. Rouse, Jacob ten Brink (Overijssel) | 1,162 | Rouse a child until 1746 |
| "vermeulen", "steenis", "onderwater", "boesses" | four Holland delegates | Anthonie Heinsius (d. 1720) | 637 | rows 1766–1794 |
| "van hoorn" | C.N. van Hoorn (Zeeland) | Sibrand de Schepper (Overijssel, b. 1721) | 426 | rows 1714–1716 |
| "van de lier" | Willem van Liere van Catwijck | Anthonie Heinsius | 508 | |
| "van cleverskercke" | Van den Brande van Cleverskerke (Zeeland) | Gerhard Joan Jacobson (Overijssel) | 343 | |
| "van haarsolte" | Wolter Jan van Haersolte (Overijssel) | Rogier Sabé (Overijssel) | 313 | |

Heinsius recurs: as a target he collects forms of other Holland delegates, before and long after his
death. delegate-qa's own report already lists him among its most frequent confusions.
